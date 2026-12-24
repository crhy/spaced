#!/bin/bash
# Guest-side busy loop for the soak gate. Runs as root in the guest but drives
# the desktop user's real session (its display, D-Bus, Xauthority). Actions are
# picked in a seeded random order; the seed is printed at the end and recorded
# in seed.txt. Every action has a time limit and is written with time and result
# to actions.tsv. Every 10 minutes there is a 30-second quiet window (no action)
# so the memory-growth check compares RSS at the same quiet points, not during
# app startup. Every 15 minutes the session logs out and logs back in.
#
# Usage (guest, root): guest-busy.sh <minutes> [seed]
set -u

DIR=/var/tmp/spaced-soak
MINUTES=${1:-60}
SEED=${2:-$(date +%s)}
USER_NAME=user
USER_UID=$(id -u "$USER_NAME")
RUN_USER_DIR=/run/user/$USER_UID

case "$MINUTES" in (''|*[!0-9]*) echo "busy: minutes must be a number" >&2; exit 2 ;; esac
(( MINUTES >= 1 )) || { echo "busy: minutes must be at least 1" >&2; exit 2; }

echo "$SEED" > "$DIR/seed.txt"
ACTIONS=$DIR/actions.tsv
: > "$ACTIONS"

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
    local name=$1 timeout=$2; shift 2
    local start=$(date +%s) rc=0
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

# --- the actions --------------------------------------------------------------
# Each action is a command string run as the user. The timeout is generous:
# a slow VM can take a while to bring up a window.

do_caja() {
    run_action caja 30 'caja /home/user &'
    sleep 3
    run_action caja-close 15 'wmctrl -c Caja || pkill -u user -x caja; true'
}

do_pluma() {
    run_action pluma 20 'pluma /var/tmp/soak-page.txt &'
    sleep 2
    run_action pluma-close 10 'wmctrl -c Pluma || pkill -u user -x pluma; true'
}

do_terminal() {
    run_action terminal 20 'mate-terminal &'
    sleep 2
    run_action terminal-close 10 'wmctrl -c Terminal || pkill -u user -x mate-terminal; true'
}

do_brave() {
    run_action brave 45 'flatpak run com.brave.Browser --no-first-run file:///var/tmp/soak-page.html &'
    sleep 5
    run_action brave-close 15 'pkill -u user -f brave; true'
}

do_control_center() {
    run_action control-center 20 'mate-control-center &'
    sleep 2
    run_action control-center-close 10 'wmctrl -c Control\ Center || pkill -u user -x mate-control-center; true'
}

do_sound_manager() {
    run_action sound-manager 20 'mate-volume-control &'
    sleep 2
    run_action sound-manager-close 10 'pkill -u user -f mate-volume-control; true'
}

do_spaced_monitor() {
    command -v spaced-monitor >/dev/null 2>&1 || { log_action spaced-monitor 0 0; log_action spaced-monitor-close 0 0; return; }
    run_action spaced-monitor 20 'spaced-monitor &'
    sleep 2
    run_action spaced-monitor-close 10 'pkill -u user -x spaced-monitor || true'
}

do_spaced_update() {
    command -v spaced-update >/dev/null 2>&1 || { log_action spaced-update 0 0; return; }
    run_action spaced-update 30 'spaced-update --check'
}

do_theme_change() {
    command -v spaced-switch-theme >/dev/null 2>&1 || { log_action theme-change 0 0; return; }
    local themes=(spaced-clear spaced-dark win11-dark android linux-dark ubuntu)
    local pick=${themes[$((RANDOM % ${#themes[@]}))]}
    run_action theme-change 20 "spaced-switch-theme $pick"
}

do_wallpaper_change() {
    local walls=(SimpleBackb.png spaced-orbit-4k.jpg)
    local pick=${walls[$((RANDOM % ${#walls[@]}))]}
    run_action wallpaper-change 15 "gsettings set org.mate.background picture-filename /usr/share/backgrounds/spaced/$pick"
}

do_menu_search() {
    run_action menu-search 20 'xdotool key --clearmodifiers Super; sleep 1; xdotool type terminal; sleep 1; xdotool key Return'
}

do_workspace_cube() {
    run_action workspace-cube 15 'xdotool key --clearmodifiers ctrl+alt+Right; sleep 1; xdotool key --clearmodifiers ctrl+alt+Left'
}

do_window_manipulate() {
    run_action window-open 15 'mate-terminal &'
    sleep 3
    local wid
    wid=$(xdotool search --name Terminal 2>/dev/null | head -1)
    [ -n "$wid" ] || { log_action window-minimise 0 0; log_action window-maximise 0 0; log_action window-move 0 0; log_action window-close 0 0; return; }
    run_action window-minimise 10 "xdotool windowminimize $wid; sleep 1; xdotool windowactivate $wid"
    run_action window-maximise 10 "xdotool windowactivate $wid; wmctrl -i -r $wid -b add,maximized_vert,maximized_horz"
    run_action window-move 10 "wmctrl -i -r $wid -e 0,100,100,600,400"
    run_action window-close 10 "wmctrl -i -c $wid || pkill -u user -x mate-terminal"
}

do_file_copy() {
    run_action file-copy 60 '
        mkdir -p /var/tmp/soak-files /var/tmp/soak-copy
        for i in $(seq 1 2000); do touch /var/tmp/soak-files/f$i; done
        cp -r /var/tmp/soak-files /var/tmp/soak-copy
        rm -rf /var/tmp/soak-files /var/tmp/soak-copy
    '
}

do_sound_play() {
    run_action sound-play 15 'paplay /usr/share/sounds/freedesktop/stereo/bell.oga 2>/dev/null || canberra-gtk-play -i bell 2>/dev/null || true'
}

do_video_play() {
    command -v mpv >/dev/null 2>&1 || command -v totem >/dev/null 2>&1 || {
        log_action video-gen 0 0; log_action video-play 0 0; log_action video-close 0 0; return;
    }
    if [ ! -f /var/tmp/soak-video.mp4 ]; then
        run_action video-gen 30 'ffmpeg -f lavfi -i testsrc=size=320x240:rate=10 -t 2 -f mp4 /var/tmp/soak-video.mp4 -y 2>/dev/null || true'
    fi
    run_action video-play 30 'mpv --no-video --really-quiet /var/tmp/soak-video.mp4 2>/dev/null || totem /var/tmp/soak-video.mp4 2>/dev/null || true'
    sleep 3
    run_action video-close 10 'pkill -u user -x mpv; pkill -u user -x totem'
}

do_lock_unlock() {
    run_action lock 15 'mate-screensaver-command --lock'
    sleep 3
    run_action unlock 15 'xdotool key --clearmodifiers space; sleep 1; xdotool type spaced; xdotool key Return'
}

do_network_off_on() {
    local nic
    nic=$(nmcli -t -f DEVICE,TYPE device 2>/dev/null | awk -F: '$2=="ethernet"{print $1; exit}')
    [ -n "$nic" ] || { log_action network-off 0 0; log_action network-on 0 0; return; }
    run_action network-off 10 "nmcli device disconnect $nic || true"
    sleep 30
    run_action network-on 15 "nmcli device connect $nic || true"
}

do_second_screen() {
    local outputs
    outputs=$(xrandr --display "$SESSION_DISPLAY" --listmonitors 2>/dev/null | tail -n +2 | wc -l)
    if [ "${outputs:-1}" -ge 2 ]; then
        run_action second-screen-off 15 "xrandr --display $SESSION_DISPLAY --output $(xrandr --display $SESSION_DISPLAY --listmonitors 2>/dev/null | tail -1 | awk '{print $2}') --off"
        sleep 2
        run_action second-screen-on 15 "xrandr --display $SESSION_DISPLAY --auto"
    else
        log_action second-screen-skip 0 0
    fi
}

do_suspend_resume() {
    if command -v rtcwake >/dev/null 2>&1; then
        run_action suspend 30 'rtcwake -m mem -s 5 || true'
        sleep 3
    fi
    log_action resume 0 0
}

do_logout_login() {
    run_action logout 20 'mate-session-save --logout'
    sleep 15
    find_session_env
    log_action login 0 0
}

# --- the action list ----------------------------------------------------------
ACTIONS_LIST=(
    caja pluma terminal brave control-center sound-manager spaced-monitor
    spaced-update theme-change wallpaper-change menu-search workspace-cube
    window-manipulate file-copy sound-play video-play lock-unlock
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

    # Pick a random action.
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
        workspace-cube) do_workspace_cube ;;
        window-manipulate) do_window_manipulate ;;
        file-copy) do_file_copy ;;
        sound-play) do_sound_play ;;
        video-play) do_video_play ;;
        lock-unlock) do_lock_unlock ;;
        network-off-on) do_network_off_on ;;
        second-screen) do_second_screen ;;
        suspend-resume) do_suspend_resume ;;
    esac

    # Small gap between actions so the session settles.
    sleep 5
done

echo "busy loop: done at epoch $(date +%s), seed $SEED"