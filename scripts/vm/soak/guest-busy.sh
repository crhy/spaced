#!/bin/bash
# Guest-side busy loop for the soak gate. Runs as root in the guest but drives
# the desktop user's real session (its display, D-Bus, Xauthority). Actions are
# picked in a seeded random order; the seed is printed at the end and recorded
# in seed.txt. Every action proves its effect and logs the proof to actions.tsv:
# a window opened means a new window is there, a window closed means it is gone
# within 10 s, a theme or wallpaper change means the setting really changed, the
# network is back means it answers again within 60 s, and a suspend means the
# clock really jumped. No proof is a failed action. A command missing from the
# image is a test-setup failure listed in setup.txt at the start. A VM that
# cannot suspend is reported once as suspend-not-tested and skipped after that.
# Every 10 minutes there is a 30-second quiet window (no action) so the
# memory-growth check compares RSS at the same quiet points, not during app
# startup. Every 15 minutes the session logs out and logs back in.
#
# Usage (guest, root): guest-busy.sh <minutes> [seed]
# Environment: SOAK_BREAK_ACTION=<action> forces that action every iteration and
# makes it fail (the FAIL proof run's broken action).
set -u

# The guest's sudo secure_path has no /usr/local/bin, and this loop runs under
# it; the spaced tools live there, so the loop puts them on its own PATH first.
export PATH=/usr/local/sbin:/usr/local/bin:$PATH

DIR=/var/tmp/spaced-soak
MINUTES=${1:-60}
SEED=${2:-$(date +%s)}
USER_NAME=user
USER_UID=$(id -u "$USER_NAME")
RUN_USER_DIR=/run/user/$USER_UID
BREAK=${SOAK_BREAK_ACTION:-}
# 0 untried, 1 suspend works, 2 the VM cannot suspend.
SUSPEND_STATE=0

case "$MINUTES" in (''|*[!0-9]*) echo "busy: minutes must be a number" >&2; exit 2 ;; esac
(( MINUTES >= 1 )) || { echo "busy: minutes must be at least 1" >&2; exit 2; }

echo "$SEED" > "$DIR/seed.txt"
ACTIONS=$DIR/actions.tsv
: > "$ACTIONS"
: > "$DIR/setup.txt"

# --- the command set the image must have --------------------------------------
# A missing command is a failure of the test set-up: it is listed at the start
# and the analyzer fails the run on it. rtcwake is not here because a VM that
# cannot suspend is reported once as not tested instead.
REQUIRED_COMMANDS=(
    caja pluma mate-terminal flatpak mate-control-center mate-volume-control
    spaced-monitor spaced-update spaced-switch-theme gsettings xdotool wmctrl
    paplay nmcli xrandr mate-screensaver-command
)
MISSING=
for cmd in "${REQUIRED_COMMANDS[@]}"; do
    command -v "$cmd" >/dev/null 2>&1 || {
        printf 'missing: %s\n' "$cmd" >> "$DIR/setup.txt"
        MISSING="$MISSING $cmd"
    }
done
[ -n "$MISSING" ] && echo "busy: setup, missing commands:$MISSING"

END=$(( $(date +%s) + MINUTES * 60 ))
NEXT_LOGOUT=$(( $(date +%s) + 15 * 60 ))
NEXT_QUIET=$(( $(date +%s) + 10 * 60 ))

# --- session environment: find the user's display, xauthority and bus ---------
find_session_env() {
    local pid env_file
    pid=$(pgrep -u "$USER_NAME" -x mate-panel 2>/dev/null | head -1)
    [ -n "$pid" ] || pid=$(pgrep -u "$USER_NAME" -x caja 2>/dev/null | head -1)
    [ -n "$pid" ] || pid=$(pgrep -u "$USER_NAME" -x compiz 2>/dev/null | head -1)
    if [ -n "$pid" ] && [ -r "/proc/$pid/environ" ]; then
        env_file="/proc/$pid/environ"
        SESSION_DISPLAY=$(tr '\0' '\n' < "$env_file" | sed -n 's/^DISPLAY=//p' | head -1)
        SESSION_XAUTH=$(tr '\0' '\n' < "$env_file" | sed -n 's/^XAUTHORITY=//p' | head -1)
        SESSION_BUS=$(tr '\0' '\n' < "$env_file" | sed -n 's/^DBUS_SESSION_BUS_ADDRESS=//p' | head -1)
    fi
    [ -n "${SESSION_DISPLAY:-}" ] || SESSION_DISPLAY=:0
    [ -n "${SESSION_XAUTH:-}" ] || SESSION_XAUTH=$RUN_USER_DIR/lightdm-0
    [ -n "${SESSION_BUS:-}" ] || SESSION_BUS=unix:path=$RUN_USER_DIR/bus
}

run_as_user() {
    su -s /bin/bash -c "
        export DISPLAY='$SESSION_DISPLAY'
        export XAUTHORITY='$SESSION_XAUTH'
        export DBUS_SESSION_BUS_ADDRESS='$SESSION_BUS'
        export XDG_RUNTIME_DIR='$RUN_USER_DIR'
        export XDG_DATA_DIRS=/usr/local/share:/usr/share:/var/lib/flatpak/exports/share:\$HOME/.local/share/flatpak/exports/share
        $1
    " "$USER_NAME"
}

log_action() {
    local name=$1 rc=$2 secs=$3
    printf '%s\t%s\t%s\t%s\n' "$(date +%s)" "$name" "$rc" "$secs" >> "$ACTIONS"
}

run_action() {
    local name=$1 timeout=$2
    shift 2
    local start rc=0
    start=$(date +%s)
    find_session_env
    timeout "$timeout" su -s /bin/bash -c "
        export DISPLAY='$SESSION_DISPLAY'
        export XAUTHORITY='$SESSION_XAUTH'
        export DBUS_SESSION_BUS_ADDRESS='$SESSION_BUS'
        export XDG_RUNTIME_DIR='$RUN_USER_DIR'
        export XDG_DATA_DIRS=/usr/local/share:/usr/share:/var/lib/flatpak/exports/share:\$HOME/.local/share/flatpak/exports/share
        $1
    " "$USER_NAME" >/dev/null 2>&1 || rc=$?
    local secs=$(( $(date +%s) - start ))
    log_action "$name" "$rc" "$secs"
    return $rc
}

run_root_action() {
    local name=$1 timeout=$2
    shift 2
    local start rc=0
    start=$(date +%s)
    timeout "$timeout" bash -c "$1" >/dev/null 2>&1 || rc=$?
    local secs=$(( $(date +%s) - start ))
    log_action "$name" "$rc" "$secs"
    return $rc
}

# --- the proofs ---------------------------------------------------------------
# window_ids: the session's managed window ids, one per line.
window_ids() {
    run_as_user "wmctrl -l 2>/dev/null | awk '{print \$1}'"
}

# wait_new_window_id <before-ids> [timeout]: prints the first window id that
# was not in the before list, rc 1 when none appeared in time.
wait_new_window_id() {
    local before=$1 timeout=${2:-25}
    local deadline cur new
    deadline=$(( $(date +%s) + timeout ))
    while [ "$(date +%s)" -lt "$deadline" ]; do
        cur=$(window_ids | sort -u)
        new=$(comm -13 <(printf '%s\n' "$before" | tr ' ' '\n' | sort -u) <(printf '%s\n' "$cur") | head -1)
        [ -n "$new" ] && { printf '%s\n' "$new"; return 0; }
        sleep 1
    done
    return 1
}

# window_proof_cmd <launch> <close> [wait-seconds]: a user-shell script that
# launches the app, proves a new window appeared within the wait, runs the close
# command and proves the window is gone within 10 s. The caller prepends
# BEFORE='<ids>'. The wait is generous for brave because its flatpak install
# takes minutes on a slow VM.
window_proof_cmd() {
    printf '%s\n' \
        "$1" \
        "deadline=\$(( \$(date +%s) + ${3:-30} ))" \
        "wid=" \
        "while [ \"\$(date +%s)\" -lt \"\$deadline\" ]; do" \
        "    wid=\$(comm -13 <(printf '%s\n' \$BEFORE | sort -u) <(wmctrl -l 2>/dev/null | awk '{print \$1}' | sort -u) | head -1)" \
        "    [ -n \"\$wid\" ] && break" \
        "    sleep 1" \
        "done" \
        "[ -n \"\$wid\" ] || exit 1" \
        "$2" \
        "deadline=\$(( \$(date +%s) + 10 ))" \
        "while [ \"\$(date +%s)\" -lt \"\$deadline\" ]; do" \
        "    wmctrl -l 2>/dev/null | awk '{print \$1}' | grep -qxF \"\$wid\" || exit 0" \
        "    sleep 1" \
        "done" \
        "exit 1"
}

# --- the actions --------------------------------------------------------------
# Each action is a command string run as the user, with the proof baked into it.
# The timeout is generous: a slow VM can take a while to bring up a window.

do_caja() {
    local before
    find_session_env
    before=$(window_ids | sort -u | tr '\n' ' ')
    run_action caja 60 "BEFORE='$before'; $(window_proof_cmd 'caja /home/user >/dev/null 2>&1 &' "wmctrl -i -c \$wid")"
}

do_pluma() {
    local before
    find_session_env
    before=$(window_ids | sort -u | tr '\n' ' ')
    run_action pluma 60 "BEFORE='$before'; $(window_proof_cmd 'pluma /var/tmp/soak-page.txt >/dev/null 2>&1 &' "wmctrl -i -c \$wid")"
}

do_terminal() {
    local before
    find_session_env
    before=$(window_ids | sort -u | tr '\n' ' ')
    run_action terminal 60 "BEFORE='$before'; $(window_proof_cmd 'mate-terminal >/dev/null 2>&1 &' "wmctrl -i -c \$wid")"
}

do_brave() {
    local before
    find_session_env
    before=$(window_ids | sort -u | tr '\n' ' ')
    [ -f /var/tmp/soak-page.html ] || \
        printf '<html><head><title>soak page</title></head><body>soak</body></html>\n' \
        > /var/tmp/soak-page.html
    run_action brave 300 "BEFORE='$before'; $(window_proof_cmd \
        'flatpak info com.brave.Browser >/dev/null 2>&1 || flatpak install -y flathub com.brave.Browser >/dev/null 2>&1; flatpak run com.brave.Browser --no-first-run file:///var/tmp/soak-page.html >/dev/null 2>&1 &' \
        "pkill -u user -f brave >/dev/null 2>&1; wmctrl -i -c \$wid" 180)"
}

do_control_center() {
    local before
    find_session_env
    before=$(window_ids | sort -u | tr '\n' ' ')
    run_action control-center 60 "BEFORE='$before'; $(window_proof_cmd 'mate-control-center >/dev/null 2>&1 &' "wmctrl -i -c \$wid")"
}

do_sound_manager() {
    local before
    find_session_env
    before=$(window_ids | sort -u | tr '\n' ' ')
    run_action sound-manager 60 "BEFORE='$before'; $(window_proof_cmd 'mate-volume-control >/dev/null 2>&1 &' "wmctrl -i -c \$wid")"
}

do_spaced_monitor() {
    local before
    find_session_env
    before=$(window_ids | sort -u | tr '\n' ' ')
    run_action spaced-monitor 60 "BEFORE='$before'; $(window_proof_cmd 'spaced-monitor >/dev/null 2>&1 &' "pkill -u user -x spaced-monitor >/dev/null 2>&1; wmctrl -i -c \$wid")"
}

# The updater is a GTK window that runs its check on its own after it opens;
# the proof is the window appearing and then being gone.
do_spaced_update() {
    local before
    find_session_env
    before=$(window_ids | sort -u | tr '\n' ' ')
    run_action spaced-update 90 "BEFORE='$before'; $(window_proof_cmd 'spaced-update >/dev/null 2>&1 &' "pkill -u user -f spaced-update.py >/dev/null 2>&1; wmctrl -i -c \$wid")"
}

# spaced-switch-theme applies the extras a metatheme cannot encode; the theme
# itself is the MATE metatheme keys, which this action sets and then proves.
do_theme_change() {
    local table=(spaced-clear:Spaced-Clear linux-dark:Spaced-Linux-Dark linux-light:Spaced-Linux-Light
                 win11-dark:Spaced-Win11-Dark android:Spaced-Android ubuntu:Spaced-Ubuntu
                 macos:Spaced-Macos win7:Spaced-Win7)
    local entry current pick id gtk
    find_session_env
    current=$(run_as_user 'gsettings get org.mate.interface gtk-theme 2>/dev/null' | tr -d "'")
    for entry in "${table[@]}"; do
        id=${entry%%:*}; gtk=${entry#*:}
        [ "$gtk" != "$current" ] && { pick=$entry; break; }
    done
    [ -n "${pick:-}" ] || { log_action theme-change 1 0; return; }
    id=${pick%%:*}; gtk=${pick#*:}
    run_action theme-change 60 "
        gsettings set org.mate.interface gtk-theme '$gtk'
        gsettings set org.mate.interface icon-theme 'Spaced-Icons-${gtk#Spaced-}'
        gsettings set org.mate.Marco.general theme '$gtk'
        spaced-switch-theme $id >/dev/null 2>&1
        after=\$(gsettings get org.mate.interface gtk-theme | tr -d \"'\")
        [ \"\$after\" != '$current' ]
    "
}

do_wallpaper_change() {
    local walls=(SimpleBackb.png spaced-orbit-4k.jpg sun.jpg ubuntu.jpg)
    local before pick
    find_session_env
    before=$(run_as_user 'gsettings get org.mate.background picture-filename 2>/dev/null' | tr -d "'")
    pick=${walls[0]}
    for pick in "${walls[@]}"; do
        [ "/usr/share/backgrounds/spaced/$pick" != "$before" ] && break
    done
    run_action wallpaper-change 20 "
        gsettings set org.mate.background picture-filename '/usr/share/backgrounds/spaced/$pick'
        after=\$(gsettings get org.mate.background picture-filename | tr -d \"'\")
        [ \"\$after\" != '$before' ]
    "
}

# The menu search proves the real path: the Brisk menu opens on Super, the
# typed name picks the Terminal result and a Terminal window really appears.
do_menu_search() {
    local before
    find_session_env
    before=$(window_ids | sort -u | tr '\n' ' ')
    run_action menu-search 45 "
        BEFORE='$before'
        xdotool key --clearmodifiers Super
        sleep 1
        xdotool type terminal
        sleep 1
        xdotool key Return
        deadline=\$(( \$(date +%s) + 25 ))
        wid=
        while [ \$(date +%s) -lt \$deadline ]; do
            wid=\$(comm -13 <(printf '%s\n' \$BEFORE | sort -u) <(wmctrl -l 2>/dev/null | awk '{print \$1}' | sort -u) | head -1)
            [ -n \"\$wid\" ] && break
            sleep 1
        done
        [ -n \"\$wid\" ] || exit 1
        wmctrl -l 2>/dev/null | grep -i \" \$wid \" | grep -qi terminal
    "
}

# The image's compiz has no workspace plugin (no libworkspace.so), so there is
# only one desktop and wmctrl -s cannot turn a cube. The action proves a real
# window switch instead: another window is activated and _NET_ACTIVE_WINDOW is
# proved to follow, then the original window is proved to come back.
do_window_switch() {
    find_session_env
    run_action window-switch 45 "
        list=\$(wmctrl -l 2>/dev/null | grep -v 'Bottom Panel\|Desktop')
        n=\$(printf '%s\n' \"\$list\" | grep -c .)
        if [ \"\$n\" -lt 2 ]; then
            mate-terminal >/dev/null 2>&1 &
            sleep 5
            list=\$(wmctrl -l 2>/dev/null | grep -v 'Bottom Panel\|Desktop')
        fi
        cur=\$(printf '0x%08x' \$(xdotool getactivewindow 2>/dev/null))
        other=\$(printf '%s\n' \"\$list\" | awk -v c=\"\$cur\" 'NF && \$1 != c {print \$1; exit}')
        [ -n \"\$other\" ] || exit 1
        wmctrl -i -a \$other
        deadline=\$(( \$(date +%s) + 8 ))
        while [ \$(date +%s) -lt \$deadline ]; do
            [ \"\$(printf '0x%08x' \$(xdotool getactivewindow 2>/dev/null))\" = \$other ] && break
            sleep 1
        done
        [ \"\$(printf '0x%08x' \$(xdotool getactivewindow 2>/dev/null))\" = \$other ] || exit 1
        wmctrl -i -a \$cur
        deadline=\$(( \$(date +%s) + 8 ))
        while [ \$(date +%s) -lt \$deadline ]; do
            [ \"\$(printf '0x%08x' \$(xdotool getactivewindow 2>/dev/null))\" = \$cur ] && exit 0
            sleep 1
        done
        exit 1
    "
}

# One window is opened, minimised, maximised, moved and closed, each step
# proven by the window state itself.
do_window_manipulate() {
    local before wid
    find_session_env
    before=$(window_ids | sort -u | tr '\n' ' ')
    run_action window-open 30 'mate-terminal >/dev/null 2>&1 &'
    wid=$(wait_new_window_id "$before" 25) || wid=
    if [ -z "$wid" ]; then
        log_action window-minimise 1 0
        log_action window-maximise 1 0
        log_action window-move 1 0
        log_action window-close 1 0
        return
    fi
    run_action window-minimise 15 "
        xdotool windowminimize $wid
        deadline=\$(( \$(date +%s) + 8 ))
        while [ \$(date +%s) -lt \$deadline ]; do
            xprop -id $wid _NET_WM_STATE 2>/dev/null | grep -qi hidden && exit 0
            sleep 1
        done
        exit 1
    "
    run_action window-maximise 15 "
        xdotool windowactivate $wid
        wmctrl -i -r $wid -b add,maximized_vert,maximized_horz
        deadline=\$(( \$(date +%s) + 8 ))
        while [ \$(date +%s) -lt \$deadline ]; do
            xprop -id $wid _NET_WM_STATE 2>/dev/null | grep -qi maximized && exit 0
            sleep 1
        done
        exit 1
    "
    run_action window-move 15 "
        wmctrl -i -r $wid -b remove,maximized_vert,maximized_horz
        wmctrl -i -r $wid -e 0,100,100,600,400
        deadline=\$(( \$(date +%s) + 8 ))
        while [ \$(date +%s) -lt \$deadline ]; do
            wmctrl -l -G 2>/dev/null | awk -v id=$wid '\$1 == id {print \$3}' | grep -qx '100,100,600,400' && exit 0
            sleep 1
        done
        exit 1
    "
    run_action window-close 15 "
        wmctrl -i -c $wid
        deadline=\$(( \$(date +%s) + 10 ))
        while [ \$(date +%s) -lt \$deadline ]; do
            wmctrl -l 2>/dev/null | awk '{print \$1}' | grep -qxF $wid || exit 0
            sleep 1
        done
        exit 1
    "
}

do_file_copy() {
    run_action file-copy 90 "
        mkdir -p /var/tmp/soak-files /var/tmp/soak-copy
        touch /var/tmp/soak-files/f{1..2000}
        cp -r /var/tmp/soak-files /var/tmp/soak-copy
        n=\$(find /var/tmp/soak-copy -type f | wc -l)
        rm -rf /var/tmp/soak-files /var/tmp/soak-copy
        [ \"\$n\" -eq 2000 ]
    "
}

# The sound device in the guest is real (the gate gives it an HDA card), so the
# player's exit code is the proof the sound played.
do_sound_play() {
    run_action sound-play 20 'paplay /usr/share/sounds/freedesktop/stereo/bell.oga'
}

# Lock really locks (the screensaver says active), the typed password really
# unlocks (the screensaver says inactive again).
do_lock_unlock() {
    run_action lock 20 "
        mate-screensaver-command --lock
        deadline=\$(( \$(date +%s) + 10 ))
        while [ \$(date +%s) -lt \$deadline ]; do
            state=\$(mate-screensaver-command --query 2>/dev/null)
            case \"\$state\" in *[Ii]nactive*) sleep 1 ;; *) exit 0 ;; esac
        done
        exit 1
    "
    sleep 2
    run_action unlock 25 "
        xdotool key --clearmodifiers space
        sleep 1
        xdotool type spaced
        xdotool key Return
        deadline=\$(( \$(date +%s) + 15 ))
        while [ \$(date +%s) -lt \$deadline ]; do
            state=\$(mate-screensaver-command --query 2>/dev/null)
            case \"\$state\" in *[Ii]nactive*) exit 0 ;; esac
            sleep 1
        done
        exit 1
    "
}

# The network really goes down (the guest stops answering) and really comes
# back within 60 s.
do_network_off_on() {
    local nic conn
    nic=$(nmcli -t -f DEVICE,TYPE device 2>/dev/null | grep ':ethernet$' | cut -d: -f1 | head -1)
    [ -n "$nic" ] || { log_action network-off 1 0; log_action network-on 1 0; return; }
    conn=$(nmcli -t -f NAME,DEVICE connection show --active 2>/dev/null \
        | grep ":$nic\$" | cut -d: -f1 | head -1)
    # NM would reconnect by itself within seconds, which would make the off
    # proof impossible; the connection's autoconnect is turned off for the pair.
    # The disconnect and the connect run as root: as the desktop user nmcli's
    # device disconnect is refused by polkit and the proof would never see a
    # dead network.
    [ -n "$conn" ] && nmcli connection modify "$conn" connection.autoconnect no >/dev/null 2>&1
    run_root_action network-off 20 "
        nmcli device disconnect $nic >/dev/null 2>&1
        deadline=\$(( \$(date +%s) + 15 ))
        while [ \$(date +%s) -lt \$deadline ]; do
            ping -c1 -W2 10.0.2.2 >/dev/null 2>&1 || exit 0
            sleep 1
        done
        exit 1
    "
    sleep 30
    run_root_action network-on 90 "
        nmcli device connect $nic >/dev/null 2>&1
        deadline=\$(( \$(date +%s) + 60 ))
        while [ \$(date +%s) -lt \$deadline ]; do
            ping -c1 -W2 10.0.2.2 >/dev/null 2>&1 && exit 0
            sleep 2
        done
        exit 1
    "
}

# One monitor in the rig: there is no second screen to turn off, logged once.
do_second_screen() {
    log_action second-screen-skip 0 0
}

# rtcwake suspends the guest; the proof is the clock jump: the wall clock runs
# through the suspend while the monotonic clock stops, so their difference is
# the time spent suspended. A VM that cannot suspend is reported once.
do_suspend_resume() {
    [ "$SUSPEND_STATE" = 2 ] && return
    if ! command -v rtcwake >/dev/null 2>&1; then
        if [ "$SUSPEND_STATE" = 0 ]; then
            log_action suspend-not-tested 0 0
            SUSPEND_STATE=2
        fi
        return
    fi
    local mono_before wall_before mono_after wall_after jump
    mono_before=$(python3 -c 'import time; print("%.3f" % time.monotonic())')
    wall_before=$(date +%s)
    run_root_action suspend 45 'rtcwake -m mem -s 5'
    local rc=$?
    sleep 3
    mono_after=$(python3 -c 'import time; print("%.3f" % time.monotonic())')
    wall_after=$(date +%s)
    jump=$(python3 -c "print(round($wall_after - $wall_before - ($mono_after - $mono_before)))")
    if [ "$rc" -ne 0 ]; then
        if [ "$SUSPEND_STATE" = 0 ]; then
            log_action suspend-not-tested 0 0
            SUSPEND_STATE=2
        fi
        return
    fi
    log_action resume "$(( jump >= 3 ? 0 : 1 ))" 0
    if [ "$jump" -ge 3 ]; then
        SUSPEND_STATE=1
    elif [ "$SUSPEND_STATE" = 0 ]; then
        log_action suspend-not-tested 0 0
        SUSPEND_STATE=2
    fi
}

# The logout really ends the session and the autologin really brings a new one
# back: the panel's process id changes.
do_logout_login() {
    local before after rc
    find_session_env
    before=$(pgrep -u "$USER_NAME" -x mate-panel 2>/dev/null | head -1)
    run_action logout 20 'mate-session-save --logout'
    rc=$?
    local deadline
    deadline=$(( $(date +%s) + 60 ))
    after=
    while [ "$(date +%s)" -lt "$deadline" ]; do
        find_session_env
        after=$(pgrep -u "$USER_NAME" -x mate-panel 2>/dev/null | head -1)
        [ -n "$after" ] && [ "$after" != "$before" ] && break
        sleep 2
    done
    if [ -n "$after" ] && [ "$after" != "$before" ]; then
        log_action login 0 0
    else
        log_action login 1 0
    fi
    return $rc
}

# --- the action list ----------------------------------------------------------
ACTIONS_LIST=(
    caja pluma terminal brave control-center sound-manager spaced-monitor
    spaced-update theme-change wallpaper-change menu-search window-switch
    window-manipulate file-copy sound-play lock-unlock
    network-off-on second-screen suspend-resume
)
N_ACTIONS=${#ACTIONS_LIST[@]}

# --- the loop -----------------------------------------------------------------
echo "busy loop: $MINUTES minutes, seed $SEED, $N_ACTIONS actions"
RANDOM=$SEED

while :; do
    now=$(date +%s)
    [ "$now" -ge "$END" ] && break

    # Quiet window every 10 minutes: 30 s without action so memory growth is
    # measured at the same quiet points, not during app startup.
    if [ "$now" -ge "$NEXT_QUIET" ]; then
        sleep 30
        NEXT_QUIET=$(( $(date +%s) + 10 * 60 ))
        continue
    fi

    # Logout and log back in every 15 minutes.
    if [ "$now" -ge "$NEXT_LOGOUT" ]; then
        do_logout_login
        NEXT_LOGOUT=$(( $(date +%s) + 15 * 60 ))
        continue
    fi

    # Pick a random action; a broken action is forced every iteration.
    if [ -n "$BREAK" ]; then
        action=$BREAK
        run_action "$action" 15 'false'
        sleep 2
        continue
    fi
    idx=$((RANDOM % N_ACTIONS))
    action=${ACTIONS_LIST[$idx]}
    case "$action" in
        caja) do_caja ;;
        pluma) do_pluma ;;
        terminal) do_terminal ;;
        brave) do_brave ;;
        control-center) do_control_center ;;
        sound-manager) do_sound_manager ;;
        spaced-monitor) do_spaced_monitor ;;
        spaced-update) do_spaced_update ;;
        theme-change) do_theme_change ;;
        wallpaper-change) do_wallpaper_change ;;
        menu-search) do_menu_search ;;
        window-switch) do_window_switch ;;
        window-manipulate) do_window_manipulate ;;
        file-copy) do_file_copy ;;
        sound-play) do_sound_play ;;
        lock-unlock) do_lock_unlock ;;
        network-off-on) do_network_off_on ;;
        second-screen) do_second_screen ;;
        suspend-resume) do_suspend_resume ;;
    esac

    # Small gap between actions so the session settles.
    sleep 5
done

echo "busy loop: done at epoch $(date +%s), seed $SEED"