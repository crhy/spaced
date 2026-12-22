#!/bin/bash
# Issue #424 / task r1262a: why does Spaced 12.26.1 idle heavier and slower to
# boot than 11.26.3, and what can 12.26.2 win back? This boots ONE Spaced live
# ISO in a fresh KVM VM with the bench runner's machine spec (same -cpu host,
# 4 vCPU, 8 GiB as scripts/vm/bench/run-bench.sh and idle-investigate.sh use,
# headless, VNC on 127.0.0.1 only, qcow2 disk under BENCH_VM_DIR destroyed with
# the VM) and records, per boot:
#   * seconds from the QEMU start to root SSH (the live ISO answers SSH, the
#     way idle-investigate.sh reaches it) and to the desktop (mate-panel +
#     caja + compiz all running, the release-measure.sh definition)
#   * the guest uptime at desktop-ready
#   * settle time: the first guest uptime after desktop-ready at which CPU in
#     use stays below 1 % for 10 s in a row (guest-probe.sh's definition)
#   * at a fixed guest uptime (--wait-until, default 300 s, the same point the
#     website chart samples): free -m, /proc/meminfo, the whole process list
#     sorted by RSS (ps has no pss column; rss is the task's metric), the
#     enabled sysvinit runlevel scripts and the XDG autostart entries
#
# The VM and its whole disk are destroyed when the run is done or on error;
# never run two of these at once. Results land on the host as
#   build/bench/idle-compare-<version>-<label>.txt        the guest snapshot
#   build/bench/idle-compare-<version>-<label>.summary    the key=value metrics
#
# Usage: idle-compare.sh <version> <run-label> [OPTION]...
#   --iso PATH              boot this ISO instead of the one under BENCH_ISO_DIR
#   --wait-until SECONDS    sample at this guest uptime (default 300)
#
# Environment: BENCH_VM_DIR (/home/rhy/bench-vms), BENCH_ISO_DIR
# (/media/rhy/data/bench-isos), BENCH_QEMU_RAM (8192), BENCH_QEMU_CPUS (4),
# BENCH_DISK_SIZE (40G), BENCH_VM_SSH_PORT (2240), BENCH_VNC_DISPLAY (121),
# BENCH_ISO_BOOT_TIMEOUT (300), BENCH_DESKTOP_TIMEOUT (180),
# BENCH_OUT_DIR (build/bench), SPACED_LIVE_ROOT_PASSWORD (spaced).
set -euo pipefail

usage() {
    sed -n '/^# Usage:/,/^set -euo/p' "$0" | sed 's/^# \{0,1\}//;$d' >&2
}

SCRIPT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
PROJECT_ROOT=$(cd "$SCRIPT_DIR/../../.." && pwd)
# shellcheck source=../qemu/common.sh
source "$SCRIPT_DIR/../qemu/common.sh"

OUT_DIR=${BENCH_OUT_DIR:-$PROJECT_ROOT/build/bench}
VM_DIR_ROOT=${BENCH_VM_DIR:-/home/rhy/bench-vms}
ISO_DIR=${BENCH_ISO_DIR:-/media/rhy/data/bench-isos}
RAM=${BENCH_QEMU_RAM:-8192}
CPUS=${BENCH_QEMU_CPUS:-4}
DISK_SIZE=${BENCH_DISK_SIZE:-40G}
VM_SSH_PORT=${BENCH_VM_SSH_PORT:-2240}
VNC_DISPLAY=${BENCH_VNC_DISPLAY:-121}
BOOT_TIMEOUT=${BENCH_ISO_BOOT_TIMEOUT:-300}
DESKTOP_TIMEOUT=${BENCH_DESKTOP_TIMEOUT:-180}
ROOT_PASSWORD=${SPACED_LIVE_ROOT_PASSWORD:-spaced}
WAIT_UNTIL=300
ISO_OVERRIDE=''
VM_PID_FILE=''
CURRENT_VM_DIR=''
SSH_CTRL=''

case "${1:-}" in
    -h|--help) usage; exit 0 ;;
esac
if [ $# -lt 2 ]; then
    usage
    exit 2
fi
VERSION=$1
RUN_LABEL=$2
shift 2
while [ $# -gt 0 ]; do
    case "$1" in
        --iso) ISO_OVERRIDE=$2; shift 2 ;;
        --wait-until) WAIT_UNTIL=$2; shift 2 ;;
        -h|--help) usage; exit 0 ;;
        *) echo "Unknown option: $1" >&2; usage; exit 2 ;;
    esac
done

if [[ ! "$VERSION" =~ ^[0-9]+\.[0-9]+(\.[0-9]+)?$ ]] || [[ ! "$RUN_LABEL" =~ ^[A-Za-z0-9._-]+$ ]]; then
    echo "version must be like 11.26.3 and run-label must match [A-Za-z0-9._-]+" >&2
    exit 2
fi
for value in "$RAM" "$CPUS" "$VM_SSH_PORT" "$VNC_DISPLAY" "$BOOT_TIMEOUT" \
             "$DESKTOP_TIMEOUT" "$WAIT_UNTIL"; do
    [[ "$value" =~ ^[0-9]+$ ]] || { echo "Invalid numeric setting: $value" >&2; exit 2; }
done
for tool in qemu-system-x86_64 qemu-img sshpass ssh python3 awk; do
    command -v "$tool" >/dev/null || { echo "$tool is required for the idle comparison" >&2; exit 2; }
done
if [ ! -e /dev/kvm ]; then
    echo "The idle comparison needs KVM (/dev/kvm)" >&2
    exit 2
fi

if [ -n "$ISO_OVERRIDE" ]; then
    iso=$ISO_OVERRIDE
else
    iso=$ISO_DIR/spaced-linux-$VERSION-amd64.iso
fi
if [ ! -f "$iso" ]; then
    echo "SKIP: no iso at $iso" >&2
    exit 1
fi

mkdir -p "$OUT_DIR"
OUT_DIR=$(cd "$OUT_DIR" && pwd)
STEM=idle-compare-$VERSION-$RUN_LABEL

guest_ssh() {
    SSHPASS=$ROOT_PASSWORD sshpass -e ssh -p "$VM_SSH_PORT" \
        -o ConnectTimeout=10 -o StrictHostKeyChecking=no \
        -o UserKnownHostsFile=/dev/null -o ControlPath="${SSH_CTRL:-none}" \
        root@127.0.0.1 "$@"
}

open_ssh_master() {
    local candidate="$OUT_DIR/$STEM-ssh-ctl"
    rm -f "$candidate"
    if SSHPASS=$ROOT_PASSWORD sshpass -e ssh -p "$VM_SSH_PORT" -o ControlMaster=yes \
        -o ControlPath="$candidate" -o ConnectTimeout=10 -o ServerAliveInterval=10 \
        -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null \
        -fN root@127.0.0.1 2>>"$OUT_DIR/$STEM-ssh.log"; then
        if SSHPASS=$ROOT_PASSWORD sshpass -e ssh -p "$VM_SSH_PORT" -o ControlPath="$candidate" \
            -O check root@127.0.0.1 2>/dev/null; then
            SSH_CTRL=$candidate
            return 0
        fi
    fi
    echo "WARNING: no shared SSH connection; polling is slower but still valid" >&2
    return 0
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

# shellcheck disable=SC2317,SC2329  # cleanup calls it; the trap EXIT runs cleanup
stop_vm() {
    if [ -n "$VM_PID_FILE" ] && [ -f "$VM_PID_FILE" ]; then
        local pid
        pid=$(cat "$VM_PID_FILE" 2>/dev/null || true)
        if [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null; then
            kill "$pid" 2>/dev/null || true
            for _ in {1..20}; do
                kill -0 "$pid" 2>/dev/null || break
                sleep 0.2
            done
            kill -KILL "$pid" 2>/dev/null || true
        fi
        rm -f "$VM_PID_FILE"
    fi
    VM_PID_FILE=''
}

# shellcheck disable=SC2317,SC2329  # run by the trap EXIT below
cleanup() {
    if [ -n "$SSH_CTRL" ]; then
        SSHPASS=$ROOT_PASSWORD sshpass -e ssh -p "$VM_SSH_PORT" -o ControlPath="$SSH_CTRL" \
            -O exit root@127.0.0.1 >/dev/null 2>&1 || true
    fi
    stop_vm
    if [ -n "$CURRENT_VM_DIR" ]; then
        rm -rf "$CURRENT_VM_DIR"
        CURRENT_VM_DIR=''
    fi
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

# Fresh VM under BENCH_VM_DIR, destroyed with the run (idle-investigate.sh's
# rules): one qcow2 disk, gone when the VM is gone, nothing written outside
# build/bench and that directory.
if ! df -BG --output=avail "$(dirname "$VM_DIR_ROOT")" 2>/dev/null \
    | tail -n 1 | tr -dc '0-9' | grep -qE '[0-9]'; then
    echo "REFUSED: cannot read free space under $VM_DIR_ROOT" >&2
    exit 1
fi
vm_dir=$VM_DIR_ROOT/idle-compare
rm -rf "$vm_dir"
mkdir -p "$vm_dir"
CURRENT_VM_DIR=$vm_dir
if ! qemu-img create -f qcow2 "$vm_dir/disk.qcow2" "$DISK_SIZE" >/dev/null; then
    echo "SKIP: could not create $vm_dir/disk.qcow2" >&2
    exit 1
fi

qmp_sock=$OUT_DIR/$STEM.qmp
iso_log=$OUT_DIR/$STEM.qemu.log
VM_PID_FILE=$OUT_DIR/$STEM.qemu.pid
rm -f "$qmp_sock"

export SPACED_QEMU_RAM=$RAM SPACED_QEMU_CPUS=$CPUS VM_SSH_PORT
build_common_args
echo "BOOT: $VERSION label=$RUN_LABEL ($RAM MiB, $CPUS CPUs, KVM, $DISK_SIZE disk" \
    "under $vm_dir, VNC 127.0.0.1:$VNC_DISPLAY, QMP $qmp_sock, headless)"
if ! qemu-system-x86_64 "${QEMU_COMMON[@]}" \
    -drive "file=$vm_dir/disk.qcow2,if=virtio,format=qcow2" \
    -cdrom "$iso" -boot order=cdn \
    -vga std -display none -vnc "127.0.0.1:$VNC_DISPLAY" \
    -qmp "unix:$qmp_sock,server=on,wait=off" \
    -serial "file:$OUT_DIR/$STEM.serial.log" \
    -name "spaced-$VERSION" > "$iso_log" 2>&1 \
    -daemonize -pidfile "$VM_PID_FILE"; then
    echo "SKIP: qemu refused to start; see $iso_log" >&2
    exit 1
fi
QEMU_START_NS=$(date +%s%N)

vm_alive() {
    local pid
    pid=$(cat "$VM_PID_FILE" 2>/dev/null || true)
    [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null
}

# The boot menu: tap Enter early so a stalled menu cannot eat the boot timeout
# (idle-investigate.sh's BOOT_MENU_TAPS).
started=$SECONDS
attempt=0
next_try=$((SECONDS + 8))
SSH_READY=no
while (( SECONDS - started < BOOT_TIMEOUT )); do
    if ! vm_alive; then
        echo "SKIP: the VM exited while booting; see $iso_log" >&2
        exit 1
    fi
    if ssh_is_ready && guest_ssh 'printf ok' >/dev/null 2>&1; then
        SSH_READY=yes
        SSH_READY_NS=$(date +%s%N)
        break
    fi
    if (( SECONDS >= next_try )); then
        attempt=$((attempt + 1))
        if (( attempt <= 3 )); then
            echo "BOOT: tapping Enter at the boot menu (attempt $attempt)"
            tapped=0
            while [ "$tapped" -lt 3 ]; do
                python3 "$SCRIPT_DIR/qmp-type.py" --qmp "$qmp_sock" key ret || true
                sleep 2
                tapped=$((tapped + 1))
            done
            next_try=$((SECONDS + 15))
        fi
    fi
    echo "WAIT: SSH ($((SECONDS - started))s/$BOOT_TIMEOUT)"
    sleep 3
done
if [ "$SSH_READY" != yes ]; then
    echo "SKIP: the live ISO never offered SSH within ${BOOT_TIMEOUT}s" >&2
    exit 1
fi
boot_ssh_s=$(awk -v start="$QEMU_START_NS" -v end="$SSH_READY_NS" \
    'BEGIN { printf "%.1f", (end - start) / 1000000000 }')
echo "READY: SSH after ${boot_ssh_s}s"
open_ssh_master

# Desktop ready = mate-panel, caja and compiz all running (release-measure.sh);
# the guest uptime is read in the same command so it costs no extra round trip.
DESKTOP_READY=no
UPTIME_AT_READY=''
DESKTOP_READY_NS=''
started=$SECONDS
while (( SECONDS - started < DESKTOP_TIMEOUT )); do
    if ! vm_alive; then
        echo "SKIP: the VM exited while waiting for the desktop; see $iso_log" >&2
        exit 1
    fi
    if ready_out=$(guest_ssh 'if pgrep -x mate-panel >/dev/null && pgrep -x caja >/dev/null && pgrep -x compiz >/dev/null; then cut -d" " -f1 /proc/uptime; else exit 1; fi' 2>/dev/null); then
        DESKTOP_READY_NS=$(date +%s%N)
        UPTIME_AT_READY=$(printf '%s' "$ready_out" | tr -dc '0-9.')
        DESKTOP_READY=yes
        break
    fi
    echo "WAIT: desktop ($((SECONDS - started))s/$DESKTOP_TIMEOUT)"
    sleep 1
done
if [ "$DESKTOP_READY" != yes ]; then
    echo "SKIP: the desktop never started within ${DESKTOP_TIMEOUT}s" >&2
    exit 1
fi
boot_desktop_s=$(awk -v start="$QEMU_START_NS" -v end="$DESKTOP_READY_NS" \
    'BEGIN { printf "%.1f", (end - start) / 1000000000 }')
echo "READY: desktop after ${boot_desktop_s}s (guest uptime ${UPTIME_AT_READY}s)"

# The guest script: settle poll from desktop-ready, then the fixed-uptime
# snapshot. IDLE_START_UPTIME comes from the environment; everything is read,
# nothing in the guest is changed.
cat > "$OUT_DIR/$STEM-guest.sh" <<'GUEST'
cpu_line() { LC_ALL=C awk '/^cpu / { sub(/^cpu[ \t]+/, ""); print }' /proc/stat; }
uptime_f() { LC_ALL=C awk '{ printf "%.1f", $1 }' /proc/uptime; }
# CPU percentage in use between two /proc/stat cpu lines: the guest-probe.sh
# formula (total minus idle and iowait).
cpu_in_use() {
    LC_ALL=C awk -v c0="$1" -v c1="$2" '
        BEGIN {
            n = split(c0, a); split(c1, b); total = 0; idle = 0
            for (i = 1; i <= n; i++) {
                total += b[i] - a[i]
                if (i == 4 || (i == 5 && i <= n)) idle += b[i] - a[i]
            }
            if (total < 1) total = 1
            printf "%.2f", 100.0 * (total - idle) / total
        }'
}
# From desktop-ready, poll /proc/stat every 1 s: settle is the first uptime at
# which CPU in use stays below 1 % for 10 s in a row (guest-probe.sh). The same
# poll waits out the fixed start point, so the snapshot is never taken at a
# different uptime than the other versions.
settle=''
streak=0
first_of_streak=''
prev_cpu=''
prev_uptime=''
poll_i=0
poll_max=$(( IDLE_START_UPTIME + 240 ))
while :; do
    u=$(uptime_f)
    cpu=$(cpu_line)
    if [ -n "$prev_cpu" ]; then
        pct=$(cpu_in_use "$prev_cpu" "$cpu")
        if LC_ALL=C awk -v p="$pct" 'BEGIN { exit !(p < 1) }'; then
            streak=$((streak + 1))
            [ "$streak" -eq 1 ] && first_of_streak=$prev_uptime
            if [ -z "$settle" ] && [ "$streak" -ge 10 ]; then
                settle=$first_of_streak
            fi
        else
            streak=0
        fi
    fi
    if LC_ALL=C awk -v u="$u" -v t="$IDLE_START_UPTIME" 'BEGIN { exit !(u >= t) }'; then
        break
    fi
    prev_cpu=$cpu
    prev_uptime=$u
    poll_i=$((poll_i + 1))
    [ "$poll_i" -ge "$poll_max" ] && break
    sleep 1
done

echo "===MARK metrics==="
echo "settle_time_s ${settle:--}"
echo "sample_uptime_s $(uptime_f)"
echo "poll_iterations $poll_i"
echo "===MARK free==="
free -m
echo "===MARK meminfo==="
cat /proc/meminfo
echo "===MARK ps==="
ps -eo pid,ppid,rss,comm,args --sort=-rss
echo "===MARK counts==="
echo "process_count $(ps -e --no-headers | wc -l)"
echo "top10_rss_kib $(ps -eo rss= --sort=-rss | head -n 10 | awk '{ s += $1 } END { print s + 0 }')"
echo "===MARK os==="
sed -n 's/^VERSION=//p' /etc/os-release 2>/dev/null | tr -d '"'
uname -r
echo "===MARK init==="
# The enabled sysvinit scripts: the S* links of every runlevel directory.
for d in /etc/rc0.d /etc/rc1.d /etc/rc2.d /etc/rc3.d /etc/rc4.d /etc/rc5.d /etc/rc6.d; do
    [ -d "$d" ] || continue
    for f in "$d"/S*; do
        [ -e "$f" ] || continue
        echo "$(basename "$d") $(basename "$f") -> $(readlink "$f" 2>/dev/null)"
    done
done
echo "===MARK autostart==="
# The XDG autostart entries: system-wide plus every user's session directory.
for f in /etc/xdg/autostart/*.desktop; do
    [ -e "$f" ] || continue
    echo "etc $(basename "$f")"
done
for d in /root/.config/autostart /home/*/.config/autostart; do
    [ -d "$d" ] || continue
    for f in "$d"/*; do
        [ -e "$f" ] || continue
        echo "user $(basename "$f")"
    done
done
echo "===MARK end==="
GUEST

echo "RUN: settle + snapshot at guest uptime ${WAIT_UNTIL}s"
# The snapshot runs over SSH; the cap bounds a hung guest (the VM itself is
# destroyed by the cleanup trap either way).
guest_cap=$((WAIT_UNTIL + DESKTOP_TIMEOUT + 120))
guest_ssh "IDLE_START_UPTIME=$WAIT_UNTIL bash -s" \
    < "$OUT_DIR/$STEM-guest.sh" > "$OUT_DIR/$STEM.txt" 2>&1 &
GUEST_PID=$!
end=$((SECONDS + guest_cap))
while [ $SECONDS -lt $end ] && kill -0 "$GUEST_PID" 2>/dev/null; do
    sleep 5
done
if kill -0 "$GUEST_PID" 2>/dev/null; then
    kill "$GUEST_PID" 2>/dev/null || true
    wait "$GUEST_PID" 2>/dev/null || true
    echo "SKIP: the guest snapshot timed out after ${guest_cap}s; see $OUT_DIR/$STEM.txt" >&2
    exit 1
fi
GUEST_RC=0
wait "$GUEST_PID" || GUEST_RC=$?
if [ "$GUEST_RC" -ne 0 ]; then
    echo "SKIP: the guest snapshot failed (ssh rc $GUEST_RC); see $OUT_DIR/$STEM.txt" >&2
    exit 1
fi
# The deadline only bounds the wait; the guest script prints its own end mark.
if ! grep -q '===MARK end===' "$OUT_DIR/$STEM.txt"; then
    echo "SKIP: the guest snapshot has no end mark; see $OUT_DIR/$STEM.txt" >&2
    exit 1
fi

# Parse the snapshot into the summary the doc and the test read.
python3 - "$OUT_DIR/$STEM.txt" "$OUT_DIR/$STEM.summary" \
    "$VERSION" "$RUN_LABEL" "$iso" "$boot_ssh_s" "$boot_desktop_s" \
    "$UPTIME_AT_READY" "$(cut -d' ' -f1-3 /proc/loadavg)" <<'PY'
import subprocess
import sys

snapshot, summary_path, version, run_label, iso, boot_ssh_s, boot_desktop_s, \
    uptime_at_ready, host_load = sys.argv[1:10]

blocks = {}
current = None
for line in open(snapshot, encoding='utf-8', errors='replace'):
    if line.startswith('===MARK '):
        current = line[8:-4].strip()
        blocks[current] = []
    elif current is not None:
        blocks[current].append(line.rstrip('\n'))


def metric(lines, name):
    for line in lines:
        if line.startswith(name + ' '):
            return line.split(None, 1)[1].strip()
    return ''


metrics = dict(line.split(' ', 1) for line in blocks.get('metrics', []) if ' ' in line)

free_used = ''
for line in blocks.get('free', []):
    if line.startswith('Mem:'):
        free_used = line.split()[2]
        break

meminfo = {}
for line in blocks.get('meminfo', []):
    parts = line.split()
    if len(parts) >= 2 and parts[0].endswith(':'):
        meminfo[parts[0].rstrip(':')] = int(parts[1])

# The website chart's ram_mib: (MemTotal - MemFree - Buffers - Cached) / 1024,
# the guest-probe.sh formula, so the numbers are comparable with the chart.
meminfo_used = ''
if all(k in meminfo for k in ('MemTotal', 'MemFree', 'Buffers', 'Cached')):
    meminfo_used = '%.1f' % ((meminfo['MemTotal'] - meminfo['MemFree']
                              - meminfo['Buffers'] - meminfo['Cached']) / 1024)

counts = dict(line.split(' ', 1) for line in blocks.get('counts', []) if ' ' in line)
top10_mib = ''
if counts.get('top10_rss_kib', '').isdigit():
    top10_mib = '%.1f' % (int(counts['top10_rss_kib']) / 1024)

os_lines = blocks.get('os', [])
os_version = os_lines[0].strip() if os_lines else ''
guest_kernel = os_lines[1].strip() if len(os_lines) > 1 else ''

strata = subprocess.run(['pgrep', '-x', 'strata'], capture_output=True)

values = (
    ('version', version),
    ('run_label', run_label),
    ('iso', iso),
    ('boot_ssh_s', boot_ssh_s),
    ('boot_to_desktop_s', boot_desktop_s),
    ('uptime_at_desktop_ready_s', uptime_at_ready),
    ('settle_time_s', metrics.get('settle_time_s', '-')),
    ('sample_uptime_s', metrics.get('sample_uptime_s', '')),
    ('used_mib_free', free_used),
    ('used_mib_meminfo', meminfo_used),
    ('process_count', counts.get('process_count', '')),
    ('top10_rss_mib', top10_mib),
    ('os_version', os_version),
    ('guest_kernel', guest_kernel),
    ('host_load_at_sample', host_load),
    ('strata_running', 'yes' if strata.returncode == 0 else 'no'),
)
with open(summary_path, 'w', encoding='utf-8') as handle:
    for name, value in values:
        handle.write('%s=%s\n' % (name, value))
for name, value in values:
    print('INFO: %s=%s' % (name, value))
PY

echo "DONE: $VERSION label=$RUN_LABEL"
echo "Artifacts: $OUT_DIR/$STEM.txt $OUT_DIR/$STEM.summary"
exit 0