#!/bin/bash
# Issue #601: the panel matrix inside real Spaced VMs. scripts/panel-matrix-gate.sh
# checks every panel in every theme on a private dummy Xorg; this runs the same
# checks in a real live session - lightdm, mate-session, every autostart - with
# the packages from the ISO under test.
#
# Usage: panel-matrix-vm.sh ISO [CASES-FILE]
#
# Cases come from config/panel-matrix.txt (one "WIDTHxHEIGHT SCALE THEME" per
# line) or a CASES-FILE. Every distinct resolution boots the ISO headless once
# with -device virtio-vga,xres=W,yres=H so that mode is the preferred one, and
# waits for the desktop (clock-applet running). In the guest, as the live user
# with mate-panel's DISPLAY/XAUTHORITY/DBUS: set the scale, then per theme run
# spaced-switch-theme and restart lightdm LOGINS times (default 2; the second
# login starts two CPU hogs first, as bigboy's boot load does). After each
# login, applet-widths.py and matrix-check.py (the s601b panel/edge/overlap/
# alive/core checks) are copied into the guest and run there.
#
# kernel.core_pattern is /var/crash/core.%e.%p.%t before the first login. After
# each login the new cores with their gdb backtraces, the user's
# ~/.xsession-errors and the spaced-window-manager/spaced-window-decorator
# syslog lines (Compiz and decorator restarts) are collected into
# build/panel-matrix-vm/CASE/. build/panel-matrix-vm/report.md has one row per
# case in the s601b format; the exit status is the number of failed cases.
#
# --quick: modes 1366x768@1 and 3840x2160@2, two themes (the default and the
# first other id), one login each.
#
# The SSH and QMP helpers follow scripts/vm/qemu/live-checks.sh: sshpass with
# the live root password `spaced`, QMP screendump for the per-login screenshot.
# The host's DISPLAY is never used; every X call runs in the guest.
set -u

usage() {
    cat <<'USAGE'
Usage: panel-matrix-vm.sh ISO [CASES-FILE] [--quick] [--logins N] [--help]

Boot the live ISO headless once per resolution, virtio-vga's preferred mode set
to that resolution, and run the issue #601 panel checks in the real session:
scale set in the guest, spaced-switch-theme per theme, lightdm restarted LOGINS
times per theme (the second login under two CPU hogs), applet-widths.py and
matrix-check.py run in the guest after each login. Evidence per case in
build/panel-matrix-vm/CASE/, report in build/panel-matrix-vm/report.md, exit
status is the number of failed cases.

  --quick      modes 1366x768@1 and 3840x2160@2, the default and the first
               other theme id, one login each
  --logins N   lightdm restarts per theme (default 2)
USAGE
}

ISO='' CASES_FILE='' QUICK=0 LOGINS=2
while [ $# -gt 0 ]; do
    case "$1" in
        --help) usage; exit 0 ;;
        --quick) QUICK=1 ;;
        --logins) LOGINS=${2:-}; shift ;;
        -*) echo "unknown option: $1" >&2; usage >&2; exit 2 ;;
        *)
            if [ -z "$ISO" ]; then ISO=$1;
            elif [ -z "$CASES_FILE" ]; then CASES_FILE=$1;
            else echo "too many arguments: $1" >&2; exit 2; fi ;;
    esac
    shift
done
[ -n "$ISO" ] || { usage >&2; exit 2; }
[ -f "$ISO" ] || { echo "ISO not found: $ISO" >&2; exit 2; }
[[ "$LOGINS" =~ ^[1-9][0-9]*$ ]] || { echo "bad --logins: $LOGINS" >&2; exit 2; }

# shellcheck source=scripts/vm/qemu/common.sh
. "$(dirname "${BASH_SOURCE[0]}")/vm/qemu/common.sh"
build_common_args

for tool in qemu-system-x86_64 sshpass ssh scp python3 pnmtopng; do
    command -v "$tool" >/dev/null || { echo "$tool is required" >&2; exit 2; }
done
[ -e /dev/kvm ] || { echo "the VM matrix needs KVM (/dev/kvm)" >&2; exit 2; }

ROOT_PASSWORD=${SPACED_LIVE_ROOT_PASSWORD:-spaced}
BOOT_TIMEOUT=${SPACED_ISO_BOOT_TIMEOUT:-300}
DESKTOP_TIMEOUT=${SPACED_DESKTOP_TIMEOUT:-180}
POLL=${SPACED_VM_POLL:-5}
SETTLE=${SPACED_PANEL_SETTLE:-6}
VNC_DISPLAY=${SPACED_QEMU_VNC_DISPLAY:-43}

OUT="$PROJECT_ROOT/build/panel-matrix-vm"
mkdir -p "$OUT"
RACE="$PROJECT_ROOT/scripts/tests/panel-race"
PROJECT_GUEST=/tmp/panel-vm

THEMES_JSON="$PROJECT_ROOT/overlays/usr/share/spaced-themes/themes.json"
DEFAULT_THEME=$(python3 -c 'import json,sys; print(next(t["id"] for t in json.load(open(sys.argv[1]))["themes"] if t.get("default")))' "$THEMES_JSON")
FIRST_OTHER_THEME=$(python3 -c 'import json,sys; print(next(t["id"] for t in json.load(open(sys.argv[1]))["themes"] if not t.get("default")))' "$THEMES_JSON")

CASES=()
if [ "$QUICK" = 1 ]; then
    LOGINS=1
    CASES=("1366x768 1 $DEFAULT_THEME" "1366x768 1 $FIRST_OTHER_THEME"
           "3840x2160 2 $DEFAULT_THEME" "3840x2160 2 $FIRST_OTHER_THEME")
else
    CASES_FILE=${CASES_FILE:-$PROJECT_ROOT/config/panel-matrix.txt}
    [ -f "$CASES_FILE" ] || { echo "cases file not found: $CASES_FILE" >&2; exit 2; }
    while IFS= read -r line; do
        line=${line%%#*}
        line=${line#"${line%%[![:space:]]*}"}
        [ -n "$line" ] && CASES+=("$line")
    done < "$CASES_FILE"
fi
[ ${#CASES[@]} -gt 0 ] || { echo "no cases to run" >&2; exit 2; }

# The live image regenerates its SSH host keys every boot, so keys are not pinned.
guest_ssh() {
    SSHPASS="$ROOT_PASSWORD" sshpass -e ssh -p "$VM_SSH_PORT" \
        -o ConnectTimeout=10 -o StrictHostKeyChecking=no \
        -o UserKnownHostsFile=/dev/null root@127.0.0.1 "$@"
}

guest_copy_in() {
    SSHPASS="$ROOT_PASSWORD" sshpass -e scp -P "$VM_SSH_PORT" \
        -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null "$@" >/dev/null
}

guest_copy_out() {
    SSHPASS="$ROOT_PASSWORD" sshpass -e scp -r -P "$VM_SSH_PORT" \
        -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null "$@" >/dev/null
}

# The session's own environment: DISPLAY, XAUTHORITY and DBUS from mate-panel's
# environ, never an SSH-created bus. Re-read after every lightdm restart, the
# session is a new one.
G_DISPLAY='' G_XAUTHORITY='' G_DBUS=''
read_session_env() {
    local out
    # shellcheck disable=SC2016  # $PID and $(...) must expand in the guest, not here
    out=$(guest_ssh 'PID=$(pgrep -u user -x mate-panel | head -n 1);
        [ -n "$PID" ] && tr "\0" "\n" < "/proc/$PID/environ"' 2>/dev/null) || return 1
    G_DISPLAY=$(sed -n 's/^DISPLAY=//p' <<<"$out" | head -n 1)
    G_XAUTHORITY=$(sed -n 's/^XAUTHORITY=//p' <<<"$out" | head -n 1)
    G_DBUS=$(sed -n 's/^DBUS_SESSION_BUS_ADDRESS=//p' <<<"$out" | head -n 1)
    [ -n "$G_DISPLAY" ] || return 1
    [ -n "$G_XAUTHORITY" ] || G_XAUTHORITY=/home/user/.Xauthority
    return 0
}

# Run a command as the live user inside the session's X and D-Bus environment.
guest_user() {
    guest_ssh "su - user -c 'export DISPLAY=$G_DISPLAY XAUTHORITY=$G_XAUTHORITY DBUS_SESSION_BUS_ADDRESS=$G_DBUS; $1'"
}

ssh_is_ready() {
    local banner=
    if ! exec 3<>"/dev/tcp/127.0.0.1/$VM_SSH_PORT" 2>/dev/null; then
        return 1
    fi
    IFS= read -r -t 2 banner <&3 || true
    exec 3<&-
    exec 3>&-
    [[ "$banner" == SSH-* ]]
}

capture_screen() { # <qmp-socket> <out.ppm>
    python3 - "$1" "$2" <<'PY'
import json
import socket
import sys
with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
    sock.settimeout(5)
    sock.connect(sys.argv[1])
    stream = sock.makefile('rwb')
    json.loads(stream.readline())
    for request in ({'execute': 'qmp_capabilities'},
                    {'execute': 'screendump', 'arguments': {'filename': sys.argv[2]}}):
        stream.write(json.dumps(request).encode() + b'\n')
        stream.flush()
        while True:
            result = json.loads(stream.readline())
            if 'error' in result:
                raise SystemExit(str(result['error']))
            if 'return' in result:
                break
PY
}

QEMU_PID=''
# shellcheck disable=SC2317,SC2329  # invoked by the EXIT trap
stop_qemu() {
    if [ -n "$QEMU_PID" ] && kill -0 "$QEMU_PID" 2>/dev/null; then
        kill "$QEMU_PID" 2>/dev/null || true
        for _ in {1..20}; do
            kill -0 "$QEMU_PID" 2>/dev/null || break
            sleep 0.2
        done
        kill -KILL "$QEMU_PID" 2>/dev/null || true
    fi
    [ -z "$QEMU_PID" ] || wait "$QEMU_PID" 2>/dev/null || true
    QEMU_PID=''
}
trap stop_qemu EXIT

# Wait for the desktop the way the task names it: clock-applet running. The old
# session's clock-applet must be gone first, or the check would pass on the
# session lightdm just killed.
wait_desktop() {
    local waited=0
    while [ "$waited" -lt 30 ]; do
        guest_ssh 'pgrep -u user -x clock-applet >/dev/null' 2>/dev/null || break
        sleep "$POLL"
        waited=$((waited + POLL))
    done
    waited=0
    while [ "$waited" -lt "$DESKTOP_TIMEOUT" ]; do
        guest_ssh 'pgrep -u user -x clock-applet >/dev/null' 2>/dev/null && return 0
        sleep "$POLL"
        waited=$((waited + POLL))
    done
    return 1
}

# One login: restart lightdm, wait for the desktop, run the s601b checks in the
# guest, pull the evidence back. $1 CASE_DIR, $2 IDX, $3 MODE, $4 SCALE, $5 THEME.
run_login() {
    local CASE_DIR=$1 IDX=$2 MODE=$3 SCALE=$4 THEME=$5
    local L="$CASE_DIR/login-$IDX"
    local G="/tmp/panel-vm/login-$IDX"
    mkdir -p "$L"
    # The checks run as the live user, so the directory must be the user's.
    guest_ssh "rm -rf '$G'; mkdir -p '$G'; chown user:user '$G'"

    local HOG=0
    # bigboy's boot load: two CPU hogs on one login (the second one, or the
    # only one with --quick), bounded so they cannot outlive the login.
    if [ "$LOGINS" -ge 2 ] && [ "$IDX" = 2 ]; then HOG=1; fi
    if [ "$LOGINS" = 1 ] && [ "$IDX" = 1 ]; then HOG=1; fi
    if [ "$HOG" = 1 ]; then
        guest_user 'for i in 1 2; do setsid timeout 30 sh -c "while :; do :; done" >/dev/null 2>&1 & done' \
            >/dev/null 2>&1 || true
    fi

    guest_ssh 'service lightdm restart' >/dev/null 2>&1
    local BOOT_START
    BOOT_START=$(guest_ssh 'date +%s' | tr -d '[:space:]')
    if ! wait_desktop; then
        echo "FAIL no-desktop: clock-applet never ran after lightdm restart" > "$L/check.txt"
        return 1
    fi
    sleep "$SETTLE"
    read_session_env || { echo "FAIL no-session: mate-panel is not running" > "$L/check.txt"; return 1; }

    guest_user "xwininfo -root -tree > '$G/wtree.txt' 2>&1" || true
    guest_user "python3 $PROJECT_GUEST/applet-widths.py > '$G/applet-widths.txt' 2>&1" || true
    guest_ssh "pid_compiz=\$(pgrep -x compiz | head -n 1); pid_compiz=\${pid_compiz:-0}
pid_msd=\$(pgrep -x mate-settings-d | head -n 1); pid_msd=\${pid_msd:-0}
pid_panel=\$(pgrep -x mate-panel | head -n 1); pid_panel=\${pid_panel:-0}
pid_dec=\$(pgrep -x gtk-window-deco | head -n 1); pid_dec=\${pid_dec:-0}
printf 'compiz %s\nmsd %s\npanel %s\ndecorator %s\n' \$pid_compiz \$pid_msd \$pid_panel \$pid_dec > '$G/pids.txt'" || true
    # The session's own error log: matrix-check.py scans every *.log in the
    # login dir, so this is where critical-error and x-error come from. The
    # copies belong to the user, which runs the check.
    guest_user "cp /home/user/.xsession-errors '$G/xsession-errors.log'" || true
    guest_ssh "grep -E 'spaced-window-manager|spaced-window-decorator' /var/log/syslog \
        > '$G/syslog-restarts.log' 2>/dev/null; chown user:user '$G/syslog-restarts.log'; true" || true

    guest_user "python3 $PROJECT_GUEST/matrix-check.py '$G' '$BOOT_START' \
        > '$G/check.txt' 2>&1; echo CHECK_STATUS \$?" | tail -n 1 > "$L/check-status"
    guest_copy_out "root@127.0.0.1:$G/*" "$L/" 2>/dev/null || true
    capture_screen "$QMP_SOCKET" "$L/screen.ppm" >/dev/null 2>&1 && \
        pnmtopng "$L/screen.ppm" > "$L/screen.png" 2>/dev/null && rm -f "$L/screen.ppm"
    local status
    status=$(sed -n 's/^CHECK_STATUS //p' "$L/check-status" 2>/dev/null | head -n 1)
    [ -n "$status" ] || status=1
    return "$status"
}

FAILED_CASES=0
TABLE="$OUT/report.md"
{
    echo "# Panel matrix VM gate (issue #601)"
    echo
    echo "One row per case: $LOGINS lightdm logins each, one headless boot per"
    echo "resolution with virtio-vga's preferred mode, verdict is the case's."
    echo
    echo "| case | verdict | failed checks | crashes | evidence |"
    echo "|---|---|---|---|---|"
} > "$TABLE"

# The resolutions, in first-seen order: one boot each, every case of that
# resolution runs in the same session (the scale is set in the guest, so 2560x1440
# at scale 1 and 2 share one boot).
MODES=()
for CASE in "${CASES[@]}"; do
    MODE=${CASE%% *}
    seen=0
    for M in ${MODES[@]+"${MODES[@]}"}; do [ "$M" = "$MODE" ] && seen=1; done
    [ "$seen" = 0 ] && MODES+=("$MODE")
done

for MODE in ${MODES[@]+"${MODES[@]}"}; do
    W=${MODE%x*} H=${MODE#*x}
    OUT_MODE="$OUT/mode-$MODE"
    mkdir -p "$OUT_MODE"
    QMP_SOCKET="$OUT_MODE/qmp.sock"
    rm -f "$QMP_SOCKET" "$OUT_MODE/qemu.log" "$OUT_MODE/serial.log"
    echo "== booting $ISO at $MODE (virtio-vga preferred, SSH 127.0.0.1:$VM_SSH_PORT)"
    qemu-system-x86_64 "${QEMU_COMMON[@]}" \
        -vga none -device "virtio-vga,xres=$W,yres=$H" \
        -display none -vnc "127.0.0.1:$VNC_DISPLAY" \
        -serial "file:$OUT_MODE/serial.log" \
        -qmp "unix:$QMP_SOCKET,server=on,wait=off" \
        -cdrom "$ISO" -boot order=d > "$OUT_MODE/qemu.log" 2>&1 &
    QEMU_PID=$!

    started=$SECONDS
    SSH_READY=no
    while (( SECONDS - started < BOOT_TIMEOUT )); do
        if ! kill -0 "$QEMU_PID" 2>/dev/null; then
            echo "the VM exited early; see $OUT_MODE/qemu.log" >&2
            break
        fi
        if ssh_is_ready 2>/dev/null && guest_ssh 'printf ok' >/dev/null 2>&1; then
            SSH_READY=yes
            break
        fi
        echo "Waiting for live SSH ($((SECONDS - started))s/${BOOT_TIMEOUT}s)"
        sleep "$POLL"
    done
    if [ "$SSH_READY" != yes ]; then
        MODE_FAILED=0
        for CASE in "${CASES[@]}"; do
            [ "${CASE%% *}" = "$MODE" ] || continue
            read -r _ SCALE THEME <<<"$CASE"
            CASE_DIR="$OUT/${MODE}@${SCALE}-${THEME}"
            mkdir -p "$CASE_DIR"
            echo "FAIL no-boot: the live ISO never offered SSH within ${BOOT_TIMEOUT}s" > "$CASE_DIR/fails.txt"
            echo "| ${MODE}@${SCALE} ${THEME} | FAIL | no-boot x1; | 0 | [${MODE}@${SCALE}-${THEME}](${MODE}@${SCALE}-${THEME}/) |" >> "$TABLE"
            MODE_FAILED=$((MODE_FAILED + 1))
        done
        stop_qemu
        FAILED_CASES=$((FAILED_CASES + MODE_FAILED))
        continue
    fi
    echo "Live ISO is up after $((SECONDS - started))s"

    # kernel.core_pattern before the first login, as root via sysctl; /var/crash
    # may not exist on the live image.
    guest_ssh 'mkdir -p /var/crash; sysctl -w kernel.core_pattern=/var/crash/core.%e.%p.%t' \
        >/dev/null 2>&1 || true
    # gdb for the core backtraces; a missing gdb must not fail the run.
    guest_ssh 'command -v gdb >/dev/null || apt-get install -y gdb >/dev/null 2>&1; true' || true

    # The s601b check tools, copied into the guest once per boot.
    guest_ssh 'mkdir -p /tmp/panel-vm' >/dev/null
    guest_copy_in "$RACE/applet-widths.py" "$RACE/matrix-check.py" "root@127.0.0.1:/tmp/panel-vm/"

    for CASE in "${CASES[@]}"; do
        [ "${CASE%% *}" = "$MODE" ] || continue
        read -r _ SCALE THEME <<<"$CASE"
        CASE_DIR="$OUT/${MODE}@${SCALE}-${THEME}"
        mkdir -p "$CASE_DIR"
        CASE_OK=1
        CASE_CRASHES=0
        : > "$CASE_DIR/fails.txt"
        read_session_env || true
        guest_user "gsettings set org.mate.interface window-scaling-factor '$SCALE'" >/dev/null 2>&1 || true
        guest_user "/usr/local/bin/spaced-switch-theme '$THEME'" > "$CASE_DIR/switch-theme.log" 2>&1 || true
        for ((IDX = 1; IDX <= LOGINS; IDX++)); do
            echo "== $MODE@$SCALE $THEME login $IDX/$LOGINS"
            run_login "$CASE_DIR" "$IDX" "$MODE" "$SCALE" "$THEME"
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
        CHECKS=$(cat "$CASE_DIR/fails.txt" | awk '{sub(":","",$2); print $2}' | sort | uniq -c | awk '{printf "%s x%s; ", $2, $1}')
        echo "| ${MODE}@${SCALE} ${THEME} | $VERDICT | ${CHECKS:-none} | $CASE_CRASHES | [${MODE}@${SCALE}-${THEME}](${MODE}@${SCALE}-${THEME}/) |" >> "$TABLE"
    done
    stop_qemu
done

echo "Report: $TABLE"
exit "$FAILED_CASES"