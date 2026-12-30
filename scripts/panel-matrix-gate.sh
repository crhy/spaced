#!/bin/bash
# Issue #601 release gate: every panel in every theme, from 768p to 4K, with
# crashes and errors collected. Cases come from config/panel-matrix.txt, one
# per line "WIDTHxHEIGHT SCALE THEME": every combination of the seven modes
# (1366x768@1, 1600x900@1, 1920x1080@1, 2560x1440@1, 2560x1440@2,
# 3840x2160@1, 3840x2160@2) with every theme id in themes.json.
#
# Built on scripts/tests/panel-race: a private rootless Xorg on the dummy
# driver (never DISPLAY :0), login-trial-style isolation per login (private
# HOME, runtime dir, session bus, at-spi bus), a 3840x2160 start switched to
# the case mode at a random 0.3-4 s (bigboy's TV does 4K to 1080p at login),
# scaling through org.mate.interface window-scaling-factor in the private
# dconf, and the theme applied with spaced-switch-theme inside the private
# session before the login. The gate starts its own gtk-window-decorator (the
# task requires it alive at the end); Compiz's decoration plugin launches its
# as_command one alongside. No FREEZE: a 2 s Compiz stop never reproduced
# #601 (0 of 120 logins with 12.26.1).
#
# Per login, matrix-check.py names every failure (panel geometry, applet slot
# widths and 16 px minimums, overlap, process liveness, new cores with a gdb
# backtrace beside each). Component stderr is kept per login with per-line
# timestamps; CRITICAL lines and X Window System errors fail the login,
# warnings are listed. Two criticals of every Spaced session are collected
# but never failed (gtk-window-decorator's Wnck-CRITICAL and mate-panel's
# GLib-CRITICAL g_variant_ref, mate-panel#1632) - see matrix-check.py.
#
# Evidence per case in build/panel-matrix/CASE/; build/panel-matrix/report.md
# has one row per case. Exit status is the number of failed cases.
# --selftest: one 1920x1080@1 case with the default theme, a healthy login
# that must pass, a login with the Menu squeezed to 1 px that must come up
# BROKEN, and a login where Compiz is killed with SIGABRT that must come up a
# crash with a backtrace file; exits 0 only when all three verdicts are right.
set -u

ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
RACE="$ROOT/scripts/tests/panel-race"
OUT="$ROOT/build/panel-matrix"
LOGINS=3
SELFTEST=0
while [ $# -gt 0 ]; do
    case "$1" in
        --selftest) SELFTEST=1 ;;
        --logins) LOGINS=${2:-3}; shift ;;
        *) echo "usage: panel-matrix-gate.sh [--selftest] [--logins N]" >&2; exit 2 ;;
    esac
    shift
done
mkdir -p "$OUT"

THEMES_JSON="$ROOT/overlays/usr/share/spaced-themes/themes.json"
DEFAULT_THEME=$(python3 -c 'import json,sys; print(next(t["id"] for t in json.load(open(sys.argv[1]))["themes"] if t.get("default")))' "$THEMES_JSON")

# The dummy driver: the system one when present, else the downloaded package
# extracted without sudo (start-dummy-xorg.sh wants a dir with drivers/).
if [ -f /usr/lib/xorg/modules/drivers/dummy_drv.so ]; then
    DUMMY_MODULES=/usr/lib/xorg/modules
else
    mkdir -p "$OUT/dummy"
    (cd "$OUT/dummy" && apt-get download xserver-xorg-video-dummy) || { echo "apt-get download xserver-xorg-video-dummy failed" >&2; exit 1; }
    dpkg-deb -x "$OUT/dummy"/xserver-xorg-video-dummy_*.deb "$OUT/dummy/extracted"
    DUMMY_MODULES="$OUT/dummy/extracted/usr/lib/xorg/modules"
fi
export DUMMY_MODULES
[ -f "$DUMMY_MODULES/drivers/dummy_drv.so" ] || { echo "$DUMMY_MODULES/drivers/dummy_drv.so missing" >&2; exit 1; }
[ -x "$RACE/xrec" ] || gcc -O2 -o "$RACE/xrec" "$RACE/xrec.c" -lXtst -lXRes -lX11 || { echo "xrec build failed" >&2; exit 1; }

# The candidate desktop packages (the #601 fixes), as in scripts/tests/
# panel-logins.sh: newest version per package from $CANDIDATE_REPO, else
# build/test-repo2, else build/test-repo, extracted without sudo; PATH and
# LD_LIBRARY_PATH make every login run them. Packages a repository lacks are
# skipped; without any candidate the installed ones run.
CANDIDATE_REPO=${CANDIDATE_REPO:-}
if [ -z "$CANDIDATE_REPO" ]; then
    for repo in "$ROOT/build/test-repo2" "$ROOT/build/test-repo"; do
        [ -f "$repo/dists/spaced/main/binary-amd64/Packages" ] && { CANDIDATE_REPO=$repo; break; }
    done
fi
COMPIZ_BIN=""
if [ -n "$CANDIDATE_REPO" ]; then
    index=$CANDIDATE_REPO/dists/spaced/main/binary-amd64/Packages
    [ -f "$index" ] || index=$index.gz
    [ -f "$index" ] || { echo "no Packages index in $CANDIDATE_REPO" >&2; exit 1; }
    rm -rf "$OUT/candidate"
    mkdir -p "$OUT/candidate/root"
    case $index in
        *.gz) gzip -dc "$index" > "$OUT/candidate-Packages" ;;
        *) cp "$index" "$OUT/candidate-Packages" ;;
    esac
    newest_file() { # <index-file> <package>: a repository keeps older versions too
        local best='' file='' version path
        while read -r version path; do
            if [ -z "$best" ] || dpkg --compare-versions "$version" gt "$best"; then
                best=$version file=$path
            fi
        done < <(awk -v want="$2" '
            function flush() { if (pkg == want) print ver, name; pkg = ver = name = "" }
            /^$/ { flush() }
            $1 == "Package:" { pkg = $2 }
            $1 == "Version:" { ver = $2 }
            $1 == "Filename:" { name = $2 }
            END { flush() }' "$1")
        printf '%s\n' "$file"
    }
    for pkg in compiz-core compiz-plugins libdecoration0t64 mate-panel mate-panel-common \
               libmate-panel-applet-4-1 gir1.2-matepanelapplet-4.0; do
        file=$(newest_file "$OUT/candidate-Packages" "$pkg")
        [ -n "$file" ] || continue
        dpkg-deb -x "$CANDIDATE_REPO/$file" "$OUT/candidate/root"
    done
    if [ -x "$OUT/candidate/root/usr/bin/compiz" ]; then
        COMPIZ_BIN=$OUT/candidate/root/usr/bin/compiz
        export PATH=$OUT/candidate/root/usr/bin:$PATH
        export LD_LIBRARY_PATH=$OUT/candidate/root/usr/lib/x86_64-linux-gnu${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}
    fi
fi

CASES=()
if [ "$SELFTEST" = 1 ]; then
    CASES=("1920x1080 1 $DEFAULT_THEME")
else
    while IFS= read -r line; do
        line=${line%%#*}
        line=${line#"${line%%[![:space:]]*}"}
        [ -n "$line" ] && CASES+=("$line")
    done < "$ROOT/config/panel-matrix.txt"
fi

# tsrun NAME LOG VAR CMD...: run CMD with every stdout/stderr line
# timestamped into LOG as "HH:MM:SS NAME line"; sets VAR to the command's pid.
# A variable, not command substitution: a $( ) pipe would be inherited by the
# timestamp loop, which lives as long as the command, and the substitution
# would wait for it forever.
tsrun() {
    local name=$1 log=$2 var=$3
    shift 3
    "$@" > >(while IFS= read -r line; do printf '%s %s %s\n' "$(date +%H:%M:%S)" "$name" "$line"; done >> "$log") 2>&1 &
    eval "$var=$!"
}

# The pid a component really runs as: Compiz and the decorator fork, so the
# started pid is not the one to kill or signal.
alive_pid() {
    local name=$1 n=$2 pid
    for pid in $(pgrep -x "${name:0:15}"); do
        grep -qz "DISPLAY=:$n" "/proc/$pid/environ" 2>/dev/null && { echo "$pid"; return 0; }
    done
    return 1
}

# kill without ever signalling pid 0 (that would be the whole process group)
kpid() {
    [ -n "${1:-}" ] && [ "$1" != 0 ] && kill "$1" 2>/dev/null
    return 0
}

run_login() {
    local CASE_DIR=$1 IDX=$2 MODE=$3 SCALE=$4 THEME=$5
    local L="$CASE_DIR/login-$IDX"
    mkdir -p "$L/home/.config" "$L/home/.cache" "$L/home/.local/share"
    local N=""
    local n
    for n in $(seq 90 199); do
        if [ ! -e "/tmp/.X$n-lock" ]; then N=$n; break; fi
    done
    if [ -z "$N" ]; then
        echo "FAIL no free display for $CASE_DIR/login-$IDX"
        return 1
    fi
    # The runtime dir stays short: the at-spi bus socket under it must fit the
    # 108-char sun_path limit (the deep case path made atk-bridge fail).
    local RUN="/tmp/pmr-$$-$N"
    mkdir -p "$RUN"
    chmod 700 "$RUN"
    (
        export DISPLAY=":$N" HOME="$L/home" XDG_CONFIG_HOME="$L/home/.config" \
               XDG_CACHE_HOME="$L/home/.cache" XDG_DATA_HOME="$L/home/.local/share" \
               XDG_RUNTIME_DIR="$RUN" XDG_CURRENT_DESKTOP=MATE XDG_SESSION_TYPE=x11 \
               GSETTINGS_BACKEND=dconf \
               XDG_DATA_DIRS="$ROOT/overlays/usr/share:/usr/local/share:/usr/share"
        unset SESSION_MANAGER DBUS_SESSION_BUS_ADDRESS XAUTHORITY
        local START
        START=$(date +%s)
        echo "$START" > "$L/start"
        LOGDIR="$L" setsid -f "$RACE/start-dummy-xorg.sh" "$N" >"$L/xorg-launch.log" 2>&1 &
        for _ in $(seq 40); do xdpyinfo >/dev/null 2>&1 && break; sleep 0.25; done
        if ! xdpyinfo >/dev/null 2>&1; then
            echo "FAIL xorg: :$N never came up"
            exit 1
        fi
        # The dummy driver's default modes cover three of the five; the rest
        # are added at runtime (a name already present makes newmode fail).
        xrandr --newmode "1366x768" 85.50 1366 1414 1478 1574 768 771 777 795 +hsync +vsync 2>/dev/null
        xrandr --newmode "1600x900" 108.00 1600 1648 1696 1792 900 903 909 936 +hsync +vsync 2>/dev/null
        xrandr --newmode "1920x1080" 148.50 1920 2008 2052 2200 1080 1084 1089 1125 +hsync +vsync 2>/dev/null
        xrandr --newmode "2560x1440" 241.50 2560 2608 2640 2720 1440 1443 1448 1481 +hsync +vsync 2>/dev/null
        xrandr --newmode "3840x2160" 533.25 3840 3888 3920 4000 2160 2163 2168 2222 +hsync -vsync 2>/dev/null
        local m
        for m in 1366x768 1600x900 1920x1080 2560x1440 3840x2160; do
            xrandr --addmode DUMMY0 "$m" 2>/dev/null
        done
        xrandr --output DUMMY0 --mode 3840x2160
        xprop -root -remove AT_SPI_BUS 2>/dev/null
        eval "$(dbus-launch --sh-syntax)"
        [ -x /usr/libexec/at-spi-bus-launcher ] && /usr/libexec/at-spi-bus-launcher --launch-immediately >"$L/atspi.log" 2>&1 &
        gsettings set org.mate.interface window-scaling-factor "$SCALE"
        echo "autospawn = no" > "$HOME/pulse-client.conf"
        export PULSE_CLIENTCONFIG="$HOME/pulse-client.conf"
        tsrun switch-theme "$L/switch-theme.log" _SWITCH /usr/local/bin/spaced-switch-theme "$THEME"
        mkdir -p "$HOME/.config/compiz/compizconfig"
        cp "$RACE/compiz-profile/config" "$RACE/compiz-profile/Default.ini" "$HOME/.config/compiz/compizconfig/"
        tsrun compiz "$L/compiz.log" COMPIZ_START "${COMPIZ_BIN:-compiz}" ccp --replace
        for _ in $(seq 50); do xprop -root _NET_SUPPORTING_WM_CHECK 2>/dev/null | grep -q window && break; sleep 0.1; done
        COMPIZ_PID=$(alive_pid compiz "$N" || echo "$COMPIZ_START")
        tsrun msd "$L/msd.log" MSD_START /usr/libexec/mate-settings-daemon
        MSD_PID=$(alive_pid mate-settings-daemon "$N" || echo "$MSD_START")
        # the session's own decorator, as the task requires it alive at the end;
        # Compiz's decoration plugin also launches its as_command one
        tsrun decorator "$L/decorator.log" DEC_START gtk-window-decorator
        DEC_PID=$(alive_pid gtk-window-decorator "$N" || echo "$DEC_START")
        tsrun panel "$L/panel.log" PANEL_START mate-panel
        PANEL_PID=$(alive_pid mate-panel "$N" || echo "$PANEL_START")
        local delay
        delay=$(awk -v r="$RANDOM" 'BEGIN{printf "%.1f", 0.3 + (r % 1000) / 1000 * 3.7}')
        ( sleep "$delay"; xrandr --output DUMMY0 --mode "$MODE" ) &
        "$RACE/xrec" > "$L/xrec.log" 2>&1 &
        local xrec_pid=$!
        # wait for the five applet classes (wnck-applet hosts window list and
        # Show Desktop, so six windows over five processes)
        local waited=0
        local count
        while [ "$waited" -lt 120 ]; do
            count=$(xwininfo -root -tree 2>/dev/null | grep -cE '"(brisk-menu|wnck-applet|clock-applet|notification-area-applet|mate-volume-control-applet)"')
            [ "$count" -ge 5 ] && break
            sleep 0.25
            waited=$((waited + 1))
        done
        sleep "${SETTLE:-6}"
        local applet_pid=0
        if [ "${SQUEEZE:-}" = 1 ]; then
            # freeze the panel and the applet itself: the GtkSocket does not
            # re-layout and the applet does not reconfigure its own size back;
            # Compiz ignores an override_redirect window
            applet_pid=$(alive_pid brisk-menu "$N" || echo 0)
            [ "${PANEL_PID:-0}" != 0 ] && kill -STOP "$PANEL_PID"
            [ "$applet_pid" != 0 ] && kill -STOP "$applet_pid"
            python3 "$RACE/squeeze-applet.py" brisk-menu > "$L/squeeze.log" 2>&1
        fi
        if [ "${ABRT:-}" = 1 ]; then
            kill -ABRT "${COMPIZ_PID:-$COMPIZ_START}" 2>/dev/null
            sleep 3
        fi
        xwininfo -root -tree > "$L/wtree.txt" 2>&1
        if command -v import >/dev/null 2>&1; then
            import -window root "$L/panel.png" 2>"$L/import.log"
        fi
        if [ ! -s "$L/panel.png" ] && command -v xwd >/dev/null 2>&1; then
            xwd -root -out "$L/panel.xwd" 2>/dev/null && convert "$L/panel.xwd" "$L/panel.png" 2>/dev/null
        fi
        # the panel and applet stayed frozen so the squeezed geometry survived
        # to wtree and the screenshot; let them run again
        [ "${PANEL_PID:-0}" != 0 ] && kill -CONT "$PANEL_PID"
        [ "${applet_pid:-0}" != 0 ] && kill -CONT "$applet_pid"
        printf 'compiz %s\nmsd %s\npanel %s\ndecorator %s\n' \
            "${COMPIZ_PID:-0}" "${MSD_PID:-0}" "${PANEL_PID:-0}" "${DEC_PID:-0}" > "$L/pids.txt"
        python3 "$RACE/matrix-check.py" "$L" "$START" | tee "$L/check.txt"
        local rc=${PIPESTATUS[0]}
        # the backtrace sits next to the core in /var/crash; keep it with the evidence
        while read -r bt; do
            [ -f "$bt" ] && cp -f "$bt" "$L/"
        done < <(grep -o 'backtrace [^)]*' "$L/check.txt" | cut -d' ' -f2-)
        # the trace is evidence only for a failed login
        [ "$rc" = 0 ] && rm -f "$L/xrec.log"
        pkill -f "spaced-dock-supervise.*$L" 2>/dev/null
        kpid "${PANEL_PID:-}"; kpid "${MSD_PID:-}"; kpid "${DEC_PID:-}"; kpid "${COMPIZ_PID:-}"; kpid "$xrec_pid"
        local p
        for p in brisk-menu wnck-applet clock-applet notification-area-applet mate-volume-control-applet cairo-dock; do
            for pid in $(pgrep -x "${p:0:15}"); do
                grep -qz "DISPLAY=:$N" "/proc/$pid/environ" 2>/dev/null && kill "$pid"
            done
        done
        pkill -P "$DBUS_SESSION_BUS_PID" 2>/dev/null
        kill "$DBUS_SESSION_BUS_PID" 2>/dev/null
        # the setsid wrapper pid is not Xorg's: kill the server itself, or it
        # survives every login and holds its display
        for pid in $(pgrep -f "Xorg :$N "); do kill "$pid" 2>/dev/null; done
        wait 2>/dev/null
        rm -f "/tmp/.X$N-lock"
        rm -rf "$RUN"
        exit "$rc"
    )
}

FAILED_CASES=0
TABLE="$OUT/report.md"
{
    echo "# Panel matrix gate (issue #601)"
    echo
    echo "One row per case: $LOGINS logins each, verdict is the case's."
    echo
    echo "| case | verdict | failed checks | crashes | evidence |"
    echo "|---|---|---|---|---|"
} > "$TABLE"

for CASE in "${CASES[@]}"; do
    read -r MODE SCALE THEME <<<"$CASE"
    CASE_DIR="$OUT/${MODE}@${SCALE}-${THEME}"
    mkdir -p "$CASE_DIR"
    CASE_CRASHES=0
    CASE_OK=1
    for ((IDX = 1; IDX <= LOGINS; IDX++)); do
        echo "== $MODE@${SCALE} $THEME login $IDX/$LOGINS"
        if [ "$SELFTEST" = 1 ] && [ "$IDX" = 2 ]; then
            SQUEEZE=1 run_login "$CASE_DIR" "$IDX" "$MODE" "$SCALE" "$THEME"
        elif [ "$SELFTEST" = 1 ] && [ "$IDX" = 3 ]; then
            ABRT=1 run_login "$CASE_DIR" "$IDX" "$MODE" "$SCALE" "$THEME"
        else
            run_login "$CASE_DIR" "$IDX" "$MODE" "$SCALE" "$THEME"
        fi
        rc=$?
        [ "$rc" != 0 ] && CASE_OK=0
        if [ -f "$CASE_DIR/login-$IDX/check.txt" ]; then
            grep '^FAIL' "$CASE_DIR/login-$IDX/check.txt" | sed "s/^FAIL /L$IDX /" >> "$CASE_DIR/fails.txt"
            CASE_CRASHES=$((CASE_CRASHES + $(grep -c 'core-file' "$CASE_DIR/login-$IDX/check.txt" || true)))
        fi
    done
    if [ "$CASE_OK" = 1 ]; then
        VERDICT=pass
    else
        VERDICT=FAIL
        FAILED_CASES=$((FAILED_CASES + 1))
    fi
    CHECKS=$(cat "$CASE_DIR/fails.txt" 2>/dev/null | awk '{sub(":","",$2); print $2}' | sort | uniq -c | awk '{printf "%s x%s; ", $2, $1}')
    echo "| ${MODE}@${SCALE} ${THEME} | $VERDICT | ${CHECKS:-none} | $CASE_CRASHES | [${MODE}@${SCALE}-${THEME}](${MODE}@${SCALE}-${THEME}/) |" >> "$TABLE"
done

if [ "$SELFTEST" = 1 ]; then
    D="$OUT/1920x1080@1-$DEFAULT_THEME"
    V1=$(grep -o 'VERDICT [A-Z]*' "$D/login-1/check.txt" 2>/dev/null | head -1)
    V2=$(grep -o 'VERDICT [A-Z]*' "$D/login-2/check.txt" 2>/dev/null | head -1)
    V3=$(grep -o 'VERDICT [A-Z]*' "$D/login-3/check.txt" 2>/dev/null | head -1)
    BT=$(find "$D/login-3" -maxdepth 1 -name '*.bt' -print -quit 2>/dev/null)
    echo "selftest: healthy=${V1:-none} squeezed=${V2:-none} sigabrt=${V3:-none} backtrace=${BT:-none}"
    if [ "$V1" = "VERDICT PASS" ] && [ "$V2" = "VERDICT BROKEN" ] && \
       [ "$V3" = "VERDICT CRASH" ] && [ -n "$BT" ]; then
        exit 0
    fi
    exit 1
fi
exit "$FAILED_CASES"