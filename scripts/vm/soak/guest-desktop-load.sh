#!/bin/bash
# Guest-side desktop load for the soak gate: the soak judges a desktop that is
# being used, not an idle one. Pushed by scripts/vm/soak/serial-session.py to
# /usr/local/sbin/spaced-soak-desktop-load.sh and run as root; everything a
# person would do runs as the autologin user inside their own session.
#
#   install          Brave from Flathub (the browser Spaced Welcome installs)
#                    and Brutal Chess from the Devuan archive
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

session_env() {
    local pid
    pid=$(pgrep -u "$U" -x mate-panel | head -n1)
    [ -n "$pid" ] || return 1
    tr '\0' '\n' < "/proc/$pid/environ" |
        grep -E '^(DISPLAY|XAUTHORITY|DBUS_SESSION_BUS_ADDRESS|XDG_RUNTIME_DIR|XDG_DATA_DIRS|HOME|USER|LANG)=' | tr '\n' ' '
}
as_user() {
    # shellcheck disable=SC2046  # the session environment is a list of words
    runuser -u "$U" -- env $(session_env) "$@"
}
window_of() { # window_of CLASS SECONDS -> window id
    local _i
    for _i in $(seq 1 "$2"); do
        as_user xdotool search --onlyvisible --class "$1" 2>/dev/null | tail -n1 && return 0
        sleep 1
    done
    return 1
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
    if smbclient -N -L 127.0.0.1 2>/dev/null | grep -q soak; then log "install-ok samba-share"; else log "install-failed samba-share"; fi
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
    # Once per soak, in the background: a Timeshift snapshot of the system
    # disk (as Spaced Update takes before an update), listed and deleted again,
    # and a package refresh through the Spaced Update helper.
    (
        dev=$(findmnt -no SOURCE /)
        if timeout 1200 timeshift --create --comments "Spaced soak" --tags O --snapshot-device "$dev" \
                --rsync --yes --scripted --quiet >> "$DIR/timeshift.log" 2>&1; then
            snap=$(timeshift --list --snapshot-device "$dev" 2>/dev/null | grep -F 'Spaced soak' |
                   grep -oE '[0-9]{4}-[0-9]{2}-[0-9]{2}_[0-9]{2}-[0-9]{2}-[0-9]{2}' | head -n1)
            if [ -n "$snap" ]; then
                log "timeshift-snapshot $snap"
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
    as_user setsid -f flatpak run com.brave.Browser --no-first-run --no-default-browser-check \
        --new-window "${SITES[@]}" </dev/null >/dev/null 2>&1
    if win=$(window_of brave 180); then log "brave-window $win"; else log "brave-missing"; fi
    while [ "$(date +%s)" -lt "$end" ]; do
        round=$((round + 1))
        # Every site once per round: next tab, reload, read the title.
        for _ in "${SITES[@]}"; do
            [ "$(date +%s)" -lt "$end" ] || break
            win=$(window_of brave 5) || { log "brave-missing"; break; }
            as_user xdotool windowactivate --sync "$win" key --clearmodifiers ctrl+Tab >/dev/null 2>&1
            sleep 1
            as_user xdotool key --clearmodifiers F5 >/dev/null 2>&1
            sleep 6
            title=$(as_user xdotool getwindowname "$win" 2>/dev/null | sed 's/ - Brave$//')
            if site_title_ok "$title"; then log "site-ok $title"; else log "site-bad ${title:-<none>}"; fi
        done
        # Brutal Chess: engine against engine; a new game every six minutes.
        if ! pgrep -x brutalchess >/dev/null || [ $(( $(date +%s) - chess_since )) -ge 360 ]; then
            pkill -u "$U" -x brutalchess 2>/dev/null; sleep 1
            as_user setsid -f brutalchess -l faile brutal -z 800x600 </dev/null >/dev/null 2>&1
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
        if as_user bash -c "gio mount --anonymous $SHARE_URI >/dev/null 2>&1; gio info $SHARE_URI >/dev/null &&
                gio mkdir $SHARE_URI/round-$round && gio copy ~/soak-files/* $SHARE_URI/round-$round/ &&
                mkdir -p ~/soak-back && gio copy $SHARE_URI/round-$round/* ~/soak-back/ &&
                (cd ~/soak-back && sha256sum -c --quiet ../soak-files.sha256) &&
                gio remove $SHARE_URI/round-$round/* && gio remove $SHARE_URI/round-$round && rm -rf ~/soak-back" >/dev/null 2>&1; then
            log "samba-copied 40 files round $round"
        else
            log "samba-copy-failed round $round"
        fi
        # An archive made and unpacked in Engrampa.
        # shellcheck disable=SC2016  # expanded by the user's own shell
        if as_user bash -c 'rm -rf ~/soak.tar.gz ~/soak-unpacked; engrampa --add-to=$HOME/soak.tar.gz ~/soak-files >/dev/null 2>&1 &&
                mkdir -p ~/soak-unpacked && engrampa --extract-to=$HOME/soak-unpacked ~/soak.tar.gz >/dev/null 2>&1 &&
                (cd ~/soak-unpacked/soak-files && sha256sum -c --quiet ../../soak-files.sha256) &&
                rm -rf ~/soak.tar.gz ~/soak-unpacked' >/dev/null 2>&1; then
            log "archive-made"
        else
            log "archive-failed"
        fi
        as_user rm -rf "/home/$U/soak-files" >/dev/null 2>&1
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
        if win=$(window_of eom 20); then sleep 5; as_user xdotool windowactivate --sync "$win" key ctrl+w >/dev/null 2>&1; log "eom-viewed ${img##*/}"; else log "eom-missing"; fi
        as_user setsid -f mate-calc </dev/null >/dev/null 2>&1
        if win=$(window_of mate-calc 20); then
            as_user xdotool windowactivate --sync "$win" type --delay 60 '12*34+56=' >/dev/null 2>&1; sleep 2
            as_user xdotool key ctrl+q >/dev/null 2>&1; log "calc-used"
        else
            log "calc-missing"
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
