#!/bin/bash
# Guest-side desktop load for the soak gate: the soak judges a desktop that is
# being used, not an idle one. Pushed by scripts/vm/soak/serial-session.py to
# /usr/local/sbin/spaced-soak-desktop-load.sh and run as root; everything a
# person would do runs as the autologin user inside their own session.
#
#   install          Brave from Flathub (the browser Spaced Welcome installs)
#                    and Brutal Chess from the Devuan archive
#                    and the real network the host found: its printers become
#                    real queues (lpadmin, driverless), its Samba hosts are noted
#   run MINUTES      for MINUTES, in rounds: Brave with rhY's websites open,
#                    cycled and reloaded; Brutal Chess, engine against engine;
#                    writing and saving in Pluma; files copied to a Samba share
#                    and back through GVFS (what Caja's copy and paste does),
#                    checked and deleted; local copies checked and deleted; an
#                    archive made and unpacked in Engrampa; a terminal job;
#                    folders in Caja; images in Eye of MATE; the calculator; a
#                    theme switch and back; a screen lock and password unlock;
#                    a sound and a notification; and once per soak a Timeshift
#                    snapshot (taken, listed, deleted) and a Spaced Update
#                    package refresh, both as root the way Spaced Update does
#
# Proof lands in /var/tmp/spaced-soak/workload.log, one line per action
# ("site-ok <title>", "chess-game <n>", "pluma-saved <bytes>", ...), which
# scripts/vm/soak/analyze-soak.py requires before it passes a soak.
set -u

DIR=/var/tmp/spaced-soak
WLOG=$DIR/workload.log
U=${SPACED_SOAK_USER:-user}
PW=${SPACED_SOAK_PASSWORD:-spaced}
SHARE_DIR=/srv/spaced-soak-share
SHARE_URI=smb://127.0.0.1/soak
# rhY's websites (crhy/spaced#610 soak: "open all of my various websites").
SITES=(
    https://spacedlinux.com/
    https://rhydesk.com/
    https://rhyciv.com/
    https://rhyciv.org/
    https://coinkitty.org/
    https://pencilbook.org/
    https://weedkipedia.org/
    https://thortontechs.com/
    https://openairships.com/
    https://supermox.me/
    https://voxaai.me/
    http://spacedos.org/
    https://github.com/crhy
)

log() { printf '%s %s\n' "$(date -u +%H:%M:%S)" "$*" >> "$WLOG"; }
# A regression check: "regress-ok NAME detail" or "regress-FAIL NAME detail".
# Every FAIL fails the soak (analyze-soak.py), and every check must pass at
# least as often as config/soak-workload.txt requires.
check() { local name=$1; shift; if "$@"; then log "regress-ok $name $DETAIL"; else log "regress-FAIL $name $DETAIL"; fi; }
DETAIL=''

session_env() {
    local pid
    pid=$(pgrep -u "$U" -x mate-panel | head -n1)
    [ -n "$pid" ] || return 1
    tr '\0' '\n' < "/proc/$pid/environ" |
        grep -E '^(DISPLAY|XAUTHORITY|DBUS_SESSION_BUS_ADDRESS|XDG_RUNTIME_DIR|XDG_DATA_DIRS|HOME|USER|LANG)=' | tr '\n' ' '
}
# Every user action is bounded (ACTION_TIMEOUT, default 120 s) so one stuck
# program costs one round, not the soak; its errors land in actions.log.
as_user() {
    # shellcheck disable=SC2046  # the session environment is a list of words
    timeout -k 5 "${ACTION_TIMEOUT:-120}" runuser -u "$U" -- env $(session_env) "$@" 2>> "$DIR/actions.log"
}
window_of() { # window_of CLASS SECONDS -> the newest visible window id
    local _i id
    for _i in $(seq 1 "$2"); do
        id=$(ACTION_TIMEOUT=10 as_user xdotool search --onlyvisible --class "$1" | tail -n1)
        [ -n "$id" ] && { echo "$id"; return 0; }
        sleep 1
    done
    return 1
}
brave_window() { # Brave's main window: the visible one whose name ends in "Brave"
    local _i id
    for _i in $(seq 1 "$1"); do
        id=$(ACTION_TIMEOUT=10 as_user xdotool search --onlyvisible --name 'Brave$' | tail -n1)
        [ -n "$id" ] && { echo "$id"; return 0; }
        sleep 1
    done
    return 1
}

# engrampa_run RESULT ARGS...: Engrampa from the command line, as a file
# manager's "Compress" and "Extract Here" call it. Done when RESULT exists and
# Engrampa has quit; any dialog it shows on the way is answered with Return
# (its default button) and noted ("archive-dialog"), as a person would.
# engrampa_add ARCHIVE FILES: Engrampa adds FILES to an existing ARCHIVE; done
# when the archive lists them and Engrampa has quit.
engrampa_add() {
    local archive=$1 before _i
    shift
    before=$(stat -c %Y.%s "$archive")
    as_user setsid -f engrampa --add-to="$archive" "$@" </dev/null >/dev/null 2>&1
    for _i in $(seq 1 90); do
        sleep 1
        if [ "$(stat -c %Y.%s "$archive")" != "$before" ] && ! pgrep -u "$U" -x engrampa >/dev/null; then
            tar -tzf "$archive" | grep -q 'soak-files/file-40.bin' && return 0
        fi
        if win=$(window_of engrampa 1); then
            log "archive-dialog $(as_user xprop -id "$win" _NET_WM_NAME 2>/dev/null | sed -n 's/.*= "\(.*\)"$/\1/p')"
            as_user xdotool windowactivate --sync "$win" key Return >/dev/null 2>&1
        fi
    done
    pkill -u "$U" -x engrampa
    return 1
}

engrampa_run() {
    local result=$1 _i
    shift
    as_user setsid -f engrampa "$@" </dev/null >/dev/null 2>&1
    for _i in $(seq 1 90); do
        sleep 1
        if [ -e "$result" ] && ! pgrep -u "$U" -x engrampa >/dev/null; then return 0; fi
        # Its "Compress" dialog (archive name and type, already filled in from
        # --add-to) or a final notice: Return takes the default button.
        if win=$(window_of engrampa 1); then
            log "archive-dialog $(as_user xprop -id "$win" _NET_WM_NAME 2>/dev/null | sed -n 's/.*= "\(.*\)"$/\1/p')"
            as_user xdotool windowactivate --sync "$win" key Return >/dev/null 2>&1
        fi
    done
    pkill -u "$U" -x engrampa
    return 1
}

# --- regression checks: each one is a bug that shipped in an earlier build ---

# The panel applets, read like scripts/tests/panel-race/matrix-check.py:
# "class width" for every applet window in the window tree.
APPLET_CLASSES='brisk-menu|wnck-applet|clock-applet|notification-area-applet|mate-volume-control-applet'
applet_windows() {
    as_user xwininfo -root -tree 2>/dev/null |
        sed -nE 's/^ +0x[0-9a-f]+ "[^"]*": \("('"$APPLET_CLASSES"')" "[^"]*"\) +([0-9]+)x[0-9]+.*/\1 \2/p'
}
APPLETS_AT_START=''
# #601 applets stay 1 pixel wide; #594 an applet vanishes mid-session. Every
# applet present at the start must still be there, and the Menu, clock and
# volume applets at least 16 px wide (the window list may be 1 px).
applets_ok() {
    local now cls missing='' narrow=''
    now=$(applet_windows)
    for cls in $APPLETS_AT_START; do
        printf '%s\n' "$now" | grep -q "^$cls " || missing="$missing $cls"
    done
    # Each applet has inner windows too: its own width is its widest window.
    narrow=$(printf '%s\n' "$now" | awk '$1 ~ /^(brisk-menu|clock-applet|mate-volume-control-applet)$/ {if ($2 > w[$1]) w[$1] = $2}
        END {for (c in w) if (w[c] < 16) printf " %s=%spx", c, w[c]}')
    DETAIL="applets=[$(printf '%s\n' "$now" | awk '{printf "%s=%s ", $1, $2}')] missing=[${missing# }] narrow=[${narrow# }]"
    [ -z "$missing" ] && [ -z "$narrow" ] && [ -n "$now" ]
}
# #398 the theme monitor dies; #504 it spins a core at 100 %.
TM_TICKS=0; TM_AT=0
theme_monitor_ok() {
    local pid ticks now pct
    pid=$(pgrep -u "$U" -f spaced-theme-monitor | head -n1)
    [ -n "$pid" ] || { DETAIL="not running"; return 1; }
    ticks=$(awk '{print $14+$15}' "/proc/$pid/stat"); now=$(date +%s)
    pct=0
    if [ "$TM_AT" -gt 0 ] && [ "$now" -gt "$TM_AT" ]; then
        pct=$(( (ticks - TM_TICKS) * 100 / ($(getconf CLK_TCK) * (now - TM_AT)) ))
    fi
    TM_TICKS=$ticks; TM_AT=$now
    DETAIL="pid=$pid cpu=${pct}%"
    [ "$pct" -lt 20 ]
}
# #513 the tray crashes after a program used its own D-Bus session.
tray_ok() {
    as_user dbus-run-session -- notify-send "soak" "private bus" >/dev/null 2>&1; sleep 2
    # Who owns the tray selection, asked of Xlib directly (GDK only sees its
    # own windows).
    DETAIL=$(as_user python3 -c 'import ctypes, os
x = ctypes.CDLL("libX11.so.6"); x.XOpenDisplay.restype = ctypes.c_void_p
x.XInternAtom.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int]; x.XInternAtom.restype = ctypes.c_ulong
x.XGetSelectionOwner.argtypes = [ctypes.c_void_p, ctypes.c_ulong]; x.XGetSelectionOwner.restype = ctypes.c_ulong
d = x.XOpenDisplay(os.environ["DISPLAY"].encode())
owner = x.XGetSelectionOwner(d, x.XInternAtom(d, b"_NET_SYSTEM_TRAY_S0", 0))
print("owner=0x%x" % owner if owner else "none")' 2>/dev/null)
    [ "${DETAIL#owner=}" != "$DETAIL" ]
}
# #436 Flatpak apps fail to start: the document portal is not mounted.
# (A user's FUSE mount cannot be stat()ed by root, so /proc/mounts is asked.)
doc_portal_ok() { DETAIL="/run/user/$(id -u "$U")/doc"; grep -q " $DETAIL fuse" /proc/mounts; }
# #540 only the last copied file gets its icon; #412/#389/#406 new desktop
# items land below the panel, out of sight.
desktop_icons_ok() {
    local f pos x y bad=0 n=0 h
    h=$(as_user xdotool getdisplaygeometry 2>/dev/null | awk '{print $2}')
    for f in 1 2 3 4 5; do as_user cp /etc/os-release "/home/$U/Desktop/soak-$f.txt"; done
    sleep 8
    for f in 1 2 3 4 5; do
        pos=$(as_user gio info -a metadata::caja-icon-position "/home/$U/Desktop/soak-$f.txt" 2>/dev/null |
              sed -n 's/.*metadata::caja-icon-position: //p')
        n=$((n + 1)); x=${pos%%,*}; y=${pos##*,}
        if [ -z "$pos" ] || [ "${y:-99999}" -ge "$(( ${h:-800} - 48 ))" ] || [ "${x:-0}" -lt 0 ]; then bad=$((bad + 1)); fi
    done
    as_user rm -f "/home/$U/Desktop"/soak-?.txt
    DETAIL="files=$n misplaced_or_unplaced=$bad screen_h=${h:-?}"
    [ "$bad" -eq 0 ]
}
# #442 opening a network folder creates a desktop icon.
DESKTOP_BEFORE=''
no_share_icon_ok() { local now; now=$(find "/home/$U/Desktop" -mindepth 1 -maxdepth 1 -printf "%f\n" 2>/dev/null | sort | tr '\n' ' '); DETAIL="desktop=[$now]"; [ "$now" = "$DESKTOP_BEFORE" ]; }
# #583/#606 Cairo-Dock: a dock theme starts it, the next theme closes it.
dock_theme_ok() {
    local up=no gone=no
    as_user gsettings set org.mate.interface gtk-theme Spaced-MacOS >/dev/null 2>&1
    for _i in $(seq 1 30); do pgrep -u "$U" -x cairo-dock >/dev/null && { up=yes; break; }; sleep 1; done
    as_user gsettings set org.mate.interface gtk-theme Spaced-Clear >/dev/null 2>&1
    for _i in $(seq 1 30); do pgrep -u "$U" -x cairo-dock >/dev/null || { gone=yes; break; }; sleep 1; done
    DETAIL="dock_started=$up dock_closed=$gone"
    [ "$up" = yes ] && [ "$gone" = yes ]
}
# #456 Asian texts do not display: no CJK font.
cjk_fonts_ok() { DETAIL=$(fc-list :lang=ja family 2>/dev/null | head -n1); [ -n "$DETAIL" ]; }
# #590 the lock screen has no picture.
lock_picture_ok() {
    DETAIL=$(as_user gsettings get org.mate.screensaver picture-filename 2>/dev/null | tr -d "'")
    [ -z "$DETAIL" ] || [ -f "$DETAIL" ]
}
# #527 logs grow without a limit; #557 crash files fill the disk.
LOG_KB_START=0; CRASH_START=0
logs_ok() {
    local kb crashes
    kb=$(du -sk /var/log 2>/dev/null | awk '{print $1}'); crashes=$(find /var/crash -type f 2>/dev/null | wc -l)
    DETAIL="var_log_growth_kb=$((kb - LOG_KB_START)) crash_files=$((crashes - CRASH_START))"
    [ $((kb - LOG_KB_START)) -lt 51200 ] && [ $((crashes - CRASH_START)) -eq 0 ]
}

# --- the real network (the host's avahi discovery, pushed as a list) ---------
NETCONF=/var/tmp/spaced-soak-network.conf
real_network_setup() {
    local kind a b c
    [ -s "$NETCONF" ] || { log "real-network none"; return 0; }
    service cups start >/dev/null 2>&1 || true
    while read -r kind a b c <&3; do
        case $kind in
            printer)
                if timeout 90 lpadmin -p "real-$a" -E -v "ipp://$b/$c" -m everywhere >> "$DIR/load-install.log" 2>&1; then
                    log "real-printer-found real-$a $b"
                else
                    log "real-printer-add-failed real-$a $b"
                fi ;;
            smb) log "real-samba-found $a" ;;
        esac
    done 3< "$NETCONF"
}
# A real printer stays reachable and its queue takes jobs: a held job is
# queued and cancelled again, so nothing is printed (no paper is used).
real_printer_ok() {
    local q=$1 id state
    state=$(LC_ALL=C lpstat -p "$q" 2>/dev/null | head -n1)
    id=$(LC_ALL=C lp -d "$q" -H hold -t "Spaced soak (held, never printed)" /etc/os-release 2>/dev/null |
         grep -oE "$q-[0-9]+" | head -n1)
    DETAIL="queue=$q state=[${state:-none}] held_job=${id:-none}"
    [ -n "$id" ] || return 1
    LC_ALL=C lpstat -o "$q" 2>/dev/null | grep -q "^$id " || { cancel "$id" 2>/dev/null; return 1; }
    cancel "$id" 2>/dev/null
    case $state in *disabled*|"") return 1 ;; esac
}
# A real Samba host lists its shares, and one of them can be browsed through
# GVFS as the user, the way Caja opens it. Read-only: nothing is written.
real_samba_ok() {
    local ip=$1 shares share n browsed=none
    shares=$(LC_ALL=C smbclient -N -g -L "$ip" 2>/dev/null | awk -F'|' '$1=="Disk" && $2 !~ /\$$/ && $2 != "nobody" {print $2}')
    for share in $(printf '%s\n' "$shares" | grep -x -m1 Public; printf '%s\n' "$shares" | grep -v -x Public | head -n2); do
        # A share that opens and lists counts, even when it is empty.
        if n=$(as_user bash -c "gio mount --anonymous 'smb://$ip/$share' >/dev/null 2>&1; gio list 'smb://$ip/$share/' > ~/.soak-list && wc -l < ~/.soak-list"); then
            browsed="$share(${n:-0} entries)"; break
        fi
    done
    DETAIL="host=$ip shares=$(printf '%s\n' "$shares" | grep -c . || true) browsed=$browsed"
    [ -n "$shares" ] && [ "$browsed" != none ]
}
real_network_round() {
    local kind a b c
    [ -s "$NETCONF" ] || return 0
    while read -r kind a b c <&3; do
        case $kind in
            printer) check real-printer real_printer_ok "real-$a" ;;
            smb) check real-samba real_samba_ok "$a" ;;
        esac
    done 3< "$NETCONF"
}

install_load() {
    mkdir -p "$DIR"
    export DEBIAN_FRONTEND=noninteractive
    if timeout 600 apt-get update -qq >> "$DIR/load-install.log" 2>&1 &&
       timeout 600 apt-get install -y -qq brutalchess >> "$DIR/load-install.log" 2>&1; then
        log "install-ok brutalchess"
    else
        log "install-failed brutalchess"
    fi
    if timeout 1200 flatpak install --system -y --noninteractive flathub com.brave.Browser \
            >> "$DIR/load-install.log" 2>&1; then
        log "install-ok brave"
    else
        log "install-failed brave"
    fi
    # A Samba share on this machine, guest-writable, like a folder a family
    # member shares from Caja.
    mkdir -p "$SHARE_DIR" && chmod 1777 "$SHARE_DIR"
    if ! grep -q '^\[soak\]' /etc/samba/smb.conf; then
        printf '\n[soak]\n   path = %s\n   guest ok = yes\n   read only = no\n' "$SHARE_DIR" >> /etc/samba/smb.conf
    fi
    service smbd restart >/dev/null 2>&1 || service samba restart >/dev/null 2>&1 || true
    for _i in $(seq 1 15); do smbclient -N -L 127.0.0.1 2>/dev/null | grep -q soak && break; sleep 1; done
    if smbclient -N -L 127.0.0.1 2>/dev/null | grep -q soak; then log "install-ok samba-share"; else log "install-failed samba-share"; fi
    real_network_setup
    session_env >/dev/null || log "no-session for $U"
    echo LOAD-INSTALL-DONE
}

site_title_ok() { # the page loaded: a real title, not an error page
    case "$1" in
        ''|*"can't be reached"*|*"is not available"*|*"Privacy error"*|*"Untitled"*|"Brave"|"New Tab"*) return 1 ;;
    esac
    return 0
}

run_load() {
    local minutes=${1:-20} end games=0 round=0 win chess_since=0 title
    end=$(( $(date +%s) + minutes * 60 ))
    log "load start: ${minutes} minutes, ${#SITES[@]} sites"
    APPLETS_AT_START=$(applet_windows | awk '{print $1}' | sort -u | tr '\n' ' ')
    DESKTOP_BEFORE=$(find "/home/$U/Desktop" -mindepth 1 -maxdepth 1 -printf "%f\n" 2>/dev/null | sort | tr '\n' ' ')
    LOG_KB_START=$(du -sk /var/log 2>/dev/null | awk '{print $1}')
    CRASH_START=$(find /var/crash -type f 2>/dev/null | wc -l)
    theme_monitor_ok >/dev/null 2>&1
    check cjk-fonts cjk_fonts_ok
    check lock-picture lock_picture_ok
    # Once per soak, in the background: a Timeshift snapshot of the system
    # disk (as Spaced Update takes before an update), listed and deleted again,
    # and a package refresh through the Spaced Update helper.
    (
        dev=$(findmnt -no SOURCE / | sed 's/\[.*\]$//')
        # The first-boot "Fresh install" snapshot sleeps two minutes and then
        # runs Timeshift: wait until it has finished (its own state files), so
        # the two never collide. Its result is also #574's check: the first
        # restore point must exist.
        fb=/var/lib/spaced-linux/first-boot-snapshot
        for _w in $(seq 1 180); do
            { [ -e "$fb/complete" ] || [ ! -e "$fb/pending" ]; } && ! pgrep -x timeshift >/dev/null && break
            sleep 5
        done
        DETAIL="complete=$(cat "$fb/complete" 2>/dev/null || echo no) attempts=$(cat "$fb/attempts" 2>/dev/null || echo 0)"
        check first-restore-point test -e "$fb/complete"
        ts_start=$(date +%s)
        # Up to five tries a minute apart, with Timeshift's debug output; every
        # failed try leaves its evidence (mounts, /run/timeshift, the config).
        ts_ok=no
        for try in 1 2 3 4 5; do
            if timeout 1200 timeshift --create --comments "Spaced soak" --tags O --snapshot-device "$dev" \
                    --rsync --yes --scripted --debug > "$DIR/timeshift-create.log" 2>&1; then
                ts_ok=yes; break
            fi
            { echo "== try $try failed ($(date -u +%T)), device $dev"; cat "$DIR/timeshift-create.log"
              findmnt -R /run/timeshift 2>&1; findmnt "$dev" 2>&1; ls -la /run/timeshift 2>&1
              cat /etc/timeshift/timeshift.json 2>&1; } >> "$DIR/timeshift-failures.log"
            sleep 60
        done
        if [ "$ts_ok" = yes ]; then
            cat "$DIR/timeshift-create.log" >> "$DIR/timeshift.log"
            # Timeshift names the snapshot in its own output ("Tagged snapshot 'NAME'").
            snap=$(sed -n "s/^Tagged snapshot '\([0-9_-]*\)'.*/\1/p" "$DIR/timeshift-create.log" | tail -n1)
            [ -n "$snap" ] && ! timeshift --list --snapshot-device "$dev" 2>/dev/null | grep -q "$snap" && snap=
            if [ -n "$snap" ]; then
                log "timeshift-snapshot $snap took=$(( $(date +%s) - ts_start ))s"
                timeshift --delete --snapshot "$snap" --snapshot-device "$dev" --yes --scripted \
                    >> "$DIR/timeshift.log" 2>&1 && log "timeshift-deleted $snap"
            else
                log "timeshift-missing"
            fi
        else
            log "timeshift-failed"
        fi
        if timeout 600 /usr/lib/spaced-linux/spaced-update-helper apt-refresh >> "$DIR/update.log" 2>&1; then
            log "update-checked"
        else
            log "update-check-failed"
        fi
    ) &
    # --password-store=basic: with autologin no keyring is unlocked at login, and
    # Brave's first start would otherwise sit behind "Choose password for new
    # keyring" (a person who logs in with a password never sees it).
    as_user setsid -f flatpak run com.brave.Browser --no-first-run --no-default-browser-check --password-store=basic \
        --new-window "${SITES[@]}" </dev/null >/dev/null 2>&1
    if win=$(brave_window 180); then log "brave-window $win"; else log "brave-missing"; fi
    # Brave opens its sites as tabs with the last one in front, so the first
    # Ctrl+Tab lands on the first site.
    local tab=$(( ${#SITES[@]} - 1 )) shot
    mkdir -p "$DIR/screens"
    while [ "$(date +%s)" -lt "$end" ]; do
        round=$((round + 1))
        log "round-start $round"
        # The system as this round starts: load, free memory, swap, disk.
        log "system round=$round load1=$(cut -d' ' -f1 /proc/loadavg) mem_avail_mb=$(awk '/MemAvailable/{print int($2/1024)}' /proc/meminfo) swap_used_mb=$(awk '/SwapTotal/{t=$2}/SwapFree/{f=$2}END{print int((t-f)/1024)}' /proc/meminfo) root_used_pct=$(df --output=pcent / | tail -1 | tr -dc 0-9) procs=$(find /proc -maxdepth 1 -name '[0-9]*' | wc -l)"
        # Every site once per round: next tab, reload, read the title.
        for _ in "${SITES[@]}"; do
            [ "$(date +%s)" -lt "$end" ] || break
            win=$(brave_window 10) || { log "brave-missing"; break; }
            as_user xdotool windowactivate --sync "$win" key --clearmodifiers ctrl+Tab >/dev/null 2>&1
            tab=$(( (tab + 1) % ${#SITES[@]} ))
            sleep 1
            as_user xdotool key --clearmodifiers F5 >/dev/null 2>&1
            sleep 6
            title=$(as_user xprop -id "$win" _NET_WM_NAME 2>/dev/null | sed -n 's/^_NET_WM_NAME(UTF8_STRING) = "\(.*\)"$/\1/p' | sed 's/ - Brave$//')
            if site_title_ok "$title"; then log "site-ok ${SITES[$tab]} | $title"; else log "site-bad ${SITES[$tab]} | ${title:-<none>}"; fi
        done
        # Brutal Chess: its Brutal engine against its Random player (its parser
        # takes brutal, human, random, test or xboard; "faile" only appears in
        # the help text); a new game every six minutes.
        if ! pgrep -x brutalchess >/dev/null || [ $(( $(date +%s) - chess_since )) -ge 360 ]; then
            pkill -u "$U" -x brutalchess 2>/dev/null; sleep 1
            as_user setsid -f /usr/games/brutalchess --player1=brutal --player2=random </dev/null >/dev/null 2>&1
            chess_since=$(date +%s)
            if window_of brutalchess 30 >/dev/null || pgrep -x brutalchess >/dev/null; then
                games=$((games + 1)); log "chess-game $games"
            else
                log "chess-missing"
            fi
        fi
        # Writing: a note typed into Pluma and saved.
        as_user setsid -f pluma "/home/$U/soak-notes.txt" </dev/null >/dev/null 2>&1
        if win=$(window_of pluma 30); then
            as_user xdotool windowactivate --sync "$win" key ctrl+End type --delay 40 \
                "Round $round: the soak is using this desktop like a person would. " >/dev/null 2>&1
            as_user xdotool key ctrl+s >/dev/null 2>&1; sleep 2
            as_user xdotool key ctrl+q >/dev/null 2>&1; sleep 1
            log "pluma-saved $(stat -c %s "/home/$U/soak-notes.txt" 2>/dev/null || echo 0)"
        else
            log "pluma-missing"
        fi
        # A terminal job.
        as_user setsid -f mate-terminal --title=soak-terminal -- bash -c \
            'ls -lR /usr/share/doc > ~/soak-ls.txt 2>/dev/null; du -sh ~ > ~/soak-du.txt; sleep 4' \
            </dev/null >/dev/null 2>&1
        sleep 8; log "terminal-ran $(wc -l < "/home/$U/soak-ls.txt" 2>/dev/null || echo 0)"
        # Files: 40 files (about 80 MB) made, copied locally and over Samba
        # through GVFS, checked against their checksums, and deleted again.
        # shellcheck disable=SC2016  # expanded by the user's own shell
        as_user bash -c 'rm -rf ~/soak-files ~/soak-copy ~/soak-back; mkdir -p ~/soak-files &&
            for n in $(seq 1 40); do head -c 2M /dev/urandom > ~/soak-files/file-$n.bin; done &&
            (cd ~/soak-files && sha256sum ./* > ../soak-files.sha256)' >/dev/null 2>&1
        if as_user bash -c 'gio copy ~/soak-files/* ~/soak-copy/ 2>/dev/null || { mkdir -p ~/soak-copy && gio copy ~/soak-files/* ~/soak-copy/; }
                (cd ~/soak-copy && sha256sum -c --quiet ../soak-files.sha256) && rm -rf ~/soak-copy' >/dev/null 2>&1; then
            log "local-copied 40 files"
        else
            log "local-copy-failed"
        fi
        t_share=$(date +%s.%N)
        if ACTION_TIMEOUT=300 as_user bash -c "gio mount --anonymous $SHARE_URI 2>&1 | grep -v -i 'already mounted' >&2; gio info $SHARE_URI >/dev/null &&
                gio mkdir $SHARE_URI/round-$round && gio copy ~/soak-files/* $SHARE_URI/round-$round/ &&
                mkdir -p ~/soak-back && for f in \$(gio list $SHARE_URI/round-$round/); do gio copy $SHARE_URI/round-$round/\$f ~/soak-back/ || exit 1; done &&
                (cd ~/soak-back && sha256sum -c --quiet ../soak-files.sha256) &&
                for f in \$(gio list $SHARE_URI/round-$round/); do gio remove $SHARE_URI/round-$round/\$f || exit 1; done &&
                gio remove $SHARE_URI/round-$round && rm -rf ~/soak-back" >/dev/null; then
            # #363 SMB transfers were far slower than they should be: 80 MB there
            # and back must stay above 5 MB/s on this loopback share.
            mbps=$(awk -v a="$t_share" -v b="$(date +%s.%N)" 'BEGIN{printf "%.1f", 160/(b-a)}')
            log "samba-copied 40 files round $round ${mbps} MB/s"
            DETAIL="${mbps} MB/s"; check samba-speed awk -v m="$mbps" 'BEGIN{exit !(m >= 5)}'
            check no-share-icon no_share_icon_ok
        else
            log "samba-copy-failed round $round"
        fi
        # An archive made and unpacked in Engrampa.
        # An archive made, listed, unpacked and checked with 7-Zip (Engrampa's
        # command line always opens its Compress/Extract dialogs).
        # shellcheck disable=SC2016  # expanded by the user's own shell
        if as_user bash -c 'rm -rf ~/soak.7z ~/soak-unpacked && cd ~ && 7z a -bd -y soak.7z soak-files >/dev/null &&
                7z l soak.7z | grep -q "soak-files/file-40.bin" && 7z x -bd -y -o"$HOME/soak-unpacked" soak.7z >/dev/null &&
                (cd ~/soak-unpacked/soak-files && sha256sum -c --quiet ../../soak-files.sha256)' >/dev/null; then
            log "archive-made $(stat -c %s "/home/$U/soak.7z") bytes"
        else
            log "archive-failed"
        fi
        as_user rm -rf "/home/$U/soak.7z" "/home/$U/soak-unpacked"
        as_user mkdir -p "/home/$U/soak-unpacked"
        as_user tar -czf "/home/$U/soak.tar.gz" -C "/home/$U" soak-notes.txt
        if engrampa_add "/home/$U/soak.tar.gz" "/home/$U/soak-files" &&
           engrampa_run "/home/$U/soak-unpacked/soak-files" --force --extract-to="/home/$U/soak-unpacked" "/home/$U/soak.tar.gz" &&
           as_user bash -c 'cd ~/soak-unpacked/soak-files && sha256sum -c --quiet ../../soak-files.sha256' >/dev/null; then
            log "archive-made $(stat -c %s "/home/$U/soak.tar.gz") bytes"
        else
            log "archive-failed"
        fi
        as_user rm -rf "/home/$U/soak.tar.gz" "/home/$U/soak-unpacked"
        as_user rm -rf "/home/$U/soak-files" >/dev/null 2>&1
        # Regression checks for this round.
        check panel-applets applets_ok
        check theme-monitor theme_monitor_ok
        check tray tray_ok
        check doc-portal doc_portal_ok
        check desktop-icons desktop_icons_ok
        check dock-theme dock_theme_ok
        check logs-and-crashes logs_ok
        real_network_round
        # A theme switch and back, through the setting Appearance changes.
        as_user gsettings set org.mate.interface gtk-theme Spaced-Dark >/dev/null 2>&1; sleep 8
        as_user gsettings set org.mate.interface gtk-theme Spaced-Clear >/dev/null 2>&1; sleep 8
        log "theme-switched $(as_user gsettings get org.mate.interface gtk-theme 2>/dev/null)"
        # Lock the screen, then unlock it with the password, like a person.
        as_user mate-screensaver-command --lock >/dev/null 2>&1; sleep 5
        as_user mate-screensaver-command -d >/dev/null 2>&1; sleep 2
        as_user xdotool type --delay 80 "$PW" >/dev/null 2>&1; as_user xdotool key Return >/dev/null 2>&1; sleep 4
        if as_user mate-screensaver-command -q 2>/dev/null | grep -q inactive; then log "unlocked"; else log "unlock-failed"; fi
        # A sound through the user's sound server and a desktop notification.
        if as_user paplay /usr/share/sounds/freedesktop/stereo/complete.oga >/dev/null 2>&1; then log "sound-played"; else log "sound-failed"; fi
        if as_user notify-send "Spaced soak" "Round $round done" >/dev/null 2>&1; then log "notified"; else log "notify-failed"; fi
        # Folders in Caja, images in Eye of MATE, a sum in the calculator.
        as_user setsid -f caja --browser /usr/share/backgrounds </dev/null >/dev/null 2>&1
        if win=$(window_of caja 20); then sleep 4; as_user xdotool windowactivate --sync "$win" key ctrl+w >/dev/null 2>&1; log "caja-browsed"; else log "caja-missing"; fi
        img=$(find /usr/share/backgrounds -type f \( -name '*.jpg' -o -name '*.png' \) | shuf -n1)
        as_user setsid -f eom "$img" </dev/null >/dev/null 2>&1
        if win=$(window_of eom 20); then
            sleep 5; as_user xdotool windowactivate --sync "$win" key --clearmodifiers ctrl+w >/dev/null 2>&1; sleep 2
            # Closing its only window ends the viewer; one that stays is closed
            # the way the window manager would, so windows never pile up.
            pgrep -u "$U" -x eom >/dev/null && pkill -u "$U" -x eom
            log "eom-viewed ${img##*/}"
        else
            log "eom-missing"
        fi
        as_user setsid -f mate-calc </dev/null >/dev/null 2>&1
        if win=$(window_of mate-calc 20); then
            as_user xdotool windowactivate --sync "$win" type --delay 60 '12*34+56=' >/dev/null 2>&1; sleep 2
            as_user xdotool key ctrl+q >/dev/null 2>&1; log "calc-used"
        else
            log "calc-missing"
        fi
        # What the screen looked like at the end of the round (640 px wide).
        shot="/home/$U/.soak-shot.png"
        if as_user python3 -c 'import sys, gi; gi.require_version("Gdk", "3.0"); from gi.repository import Gdk, GdkPixbuf
w = Gdk.get_default_root_window(); g = w.get_geometry(); p = Gdk.pixbuf_get_from_window(w, 0, 0, g.width, g.height)
p.scale_simple(640, int(640 * g.height / g.width), GdkPixbuf.InterpType.BILINEAR).savev(sys.argv[1], "png", [], [])' "$shot" &&
           mv "$shot" "$DIR/screens/round-$round.png"; then
            log "screenshot screens/round-$round.png"
        fi
    done
    pkill -u "$U" -x brutalchess 2>/dev/null
    wait
    log "load end: $round rounds, $games chess games"
}

case "${1:-}" in
    install) install_load ;;
    run) shift; run_load "$@" ;;
    *) echo "usage: guest-desktop-load.sh install | run MINUTES" >&2; exit 2 ;;
esac
