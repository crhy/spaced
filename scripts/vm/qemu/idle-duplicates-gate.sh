#!/bin/bash
# Issue #424 / task r1262d: the release gate that fails on duplicate background
# processes. 12.26.1 shipped with a second wsdd (2 of 3 boots) and a second
# D-Bus session bus plus xdg-permission-store (every boot); r1262b fixed both,
# and this gate keeps them from shipping again. For each boot it starts ONE
# Spaced live ISO in a fresh KVM VM with the idle-compare.sh mechanism
# (common.sh's build_common_args, headless, VNC on 127.0.0.1 only, qcow2 disk
# under BENCH_VM_DIR destroyed with the VM, one VM at a time), waits for the
# desktop and guest uptime 300 s, then lists the processes and fails (exit 1,
# naming the process, every PID and the parent chains) when any singleton in
# config/singleton-processes.txt runs more than once. Other names seen more
# than once outside the allow list are reported, not failed, so new duplicates
# get noticed. The VM and its whole disk are destroyed after every boot.
#
# Usage: idle-duplicates-gate.sh <ISO> [boots=2]
#
# Environment: BENCH_VM_DIR (/home/rhy/bench-vms), BENCH_QEMU_RAM (4096),
# BENCH_QEMU_CPUS (4), BENCH_DISK_SIZE (40G), BENCH_VM_SSH_PORT (2241),
# BENCH_VNC_DISPLAY (122), BENCH_ISO_BOOT_TIMEOUT (300),
# BENCH_DESKTOP_TIMEOUT (180), BENCH_OUT_DIR (build/bench),
# SPACED_LIVE_ROOT_PASSWORD (spaced).
set -euo pipefail

usage() {
    sed -n '/^# Usage:/,/^set -euo/p' "$0" | sed 's/^# \{0,1\}//;$d' >&2
}

SCRIPT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
PROJECT_ROOT=$(cd "$SCRIPT_DIR/../../.." && pwd)
# shellcheck source=common.sh
source "$SCRIPT_DIR/common.sh"

OUT_DIR=${BENCH_OUT_DIR:-$PROJECT_ROOT/build/bench}
VM_DIR_ROOT=${BENCH_VM_DIR:-/home/rhy/bench-vms}
RAM=${BENCH_QEMU_RAM:-4096}
CPUS=${BENCH_QEMU_CPUS:-4}
DISK_SIZE=${BENCH_DISK_SIZE:-40G}
VM_SSH_PORT=${BENCH_VM_SSH_PORT:-2241}
VNC_DISPLAY=${BENCH_VNC_DISPLAY:-122}
BOOT_TIMEOUT=${BENCH_ISO_BOOT_TIMEOUT:-300}
DESKTOP_TIMEOUT=${BENCH_DESKTOP_TIMEOUT:-180}
ROOT_PASSWORD=${SPACED_LIVE_ROOT_PASSWORD:-spaced}
UPTIME_TARGET=300
UPTIME_TIMEOUT=600
CHECKER=$SCRIPT_DIR/duplicates-check.py
SINGLETONS=$PROJECT_ROOT/config/singleton-processes.txt

case "${1:-}" in
    -h|--help) usage; exit 0 ;;
esac
if [ $# -lt 1 ] || [ $# -gt 2 ]; then
    usage
    exit 2
fi
ISO=$1
BOOTS=${2:-2}
if [ ! -f "$ISO" ]; then
    echo "REFUSED: no ISO at $ISO" >&2
    exit 2
fi
if [[ ! "$BOOTS" =~ ^[0-9]+$ ]] || [ "$BOOTS" -lt 1 ]; then
    echo "boots must be a positive number" >&2
    exit 2
fi
for value in "$RAM" "$CPUS" "$VM_SSH_PORT" "$VNC_DISPLAY" "$BOOT_TIMEOUT" \
             "$DESKTOP_TIMEOUT" "$UPTIME_TARGET" "$UPTIME_TIMEOUT"; do
    [[ "$value" =~ ^[0-9]+$ ]] || { echo "Invalid numeric setting: $value" >&2; exit 2; }
done
for tool in qemu-system-x86_64 qemu-img sshpass ssh python3; do
    command -v "$tool" >/dev/null || { echo "$tool is required for the duplicates gate" >&2; exit 2; }
done
if [ ! -e /dev/kvm ]; then
    echo "REFUSED: the duplicates gate needs KVM (/dev/kvm)" >&2
    exit 2
fi
[ -f "$CHECKER" ] || { echo "REFUSED: missing $CHECKER" >&2; exit 2; }
[ -f "$SINGLETONS" ] || { echo "REFUSED: missing $SINGLETONS" >&2; exit 2; }

mkdir -p "$OUT_DIR"
OUT_DIR=$(cd "$OUT_DIR" && pwd)
mkdir -p "$VM_DIR_ROOT"
vm_dir=$VM_DIR_ROOT/idle-duplicates-gate
VM_PID_FILE=''
SSH_CTRL=''
CURRENT_VM_DIR=''

guest_ssh() {
    SSHPASS=$ROOT_PASSWORD sshpass -e ssh -p "$VM_SSH_PORT" \
        -o ConnectTimeout=10 -o StrictHostKeyChecking=no \
        -o UserKnownHostsFile=/dev/null -o ControlPath="${SSH_CTRL:-none}" \
        root@127.0.0.1 "$@"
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

vm_alive() {
    local pid
    pid=$(cat "$VM_PID_FILE" 2>/dev/null || true)
    [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null
}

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
    stop_vm
    if [ -n "$CURRENT_VM_DIR" ]; then
        rm -rf "$CURRENT_VM_DIR"
        CURRENT_VM_DIR=''
    fi
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

# One boot: fresh VM, ISO, SSH, desktop, guest uptime target, process list.
# Returns 0 when the snapshot was captured; the checker decides pass or fail.
run_boot() {
    local boot=$1
    local stem=$OUT_DIR/idle-duplicates-boot$boot
    local ps_file=$stem.ps
    local qmp_sock=$stem.qmp
    local iso_log=$stem.qemu.log
    local pidfile=$stem.qemu.pid
    local started attempt next_try tapped SSH_READY UPTIME_OK up

    echo "BOOT $boot/$BOOTS: $ISO ($RAM MiB, $CPUS CPUs, KVM, $DISK_SIZE disk under $vm_dir, headless, VNC 127.0.0.1:$VNC_DISPLAY)"
    rm -rf "$vm_dir"
    mkdir -p "$vm_dir"
    CURRENT_VM_DIR=$vm_dir
    if ! qemu-img create -f qcow2 "$vm_dir/disk.qcow2" "$DISK_SIZE" >/dev/null; then
        echo "FAIL: boot $boot: could not create $vm_dir/disk.qcow2" >&2
        return 1
    fi
    rm -f "$qmp_sock" "$ps_file"
    VM_PID_FILE=$pidfile

    export SPACED_QEMU_RAM=$RAM SPACED_QEMU_CPUS=$CPUS VM_SSH_PORT
    build_common_args
    if ! qemu-system-x86_64 "${QEMU_COMMON[@]}" \
        -drive "file=$vm_dir/disk.qcow2,if=virtio,format=qcow2" \
        -cdrom "$ISO" -boot order=cdn \
        -vga std -display none -vnc "127.0.0.1:$VNC_DISPLAY" \
        -qmp "unix:$qmp_sock,server=on,wait=off" \
        -serial "file:$stem.serial.log" \
        -name "spaced-duplicates-gate" > "$iso_log" 2>&1 \
        -daemonize -pidfile "$pidfile"; then
        echo "FAIL: boot $boot: qemu refused to start; see $iso_log" >&2
        return 1
    fi

    # The boot menu: tap Enter early so a stalled menu cannot eat the timeout.
    started=$SECONDS
    attempt=0
    next_try=$((SECONDS + 8))
    SSH_READY=no
    while (( SECONDS - started < BOOT_TIMEOUT )); do
        if ! vm_alive; then
            echo "FAIL: boot $boot: the VM exited while booting; see $iso_log" >&2
            return 1
        fi
        if ssh_is_ready && guest_ssh 'printf ok' >/dev/null 2>&1; then
            SSH_READY=yes
            break
        fi
        if (( SECONDS >= next_try )); then
            attempt=$((attempt + 1))
            if (( attempt <= 3 )); then
                echo "BOOT $boot: tapping Enter at the boot menu (attempt $attempt)"
                tapped=0
                while [ "$tapped" -lt 3 ]; do
                    python3 "$SCRIPT_DIR/../bench/qmp-type.py" --qmp "$qmp_sock" key ret || true
                    sleep 2
                    tapped=$((tapped + 1))
                done
                next_try=$((SECONDS + 15))
            fi
        fi
        echo "WAIT $boot: SSH ($((SECONDS - started))s/$BOOT_TIMEOUT)"
        sleep 3
    done
    if [ "$SSH_READY" != yes ]; then
        echo "FAIL: boot $boot: the live ISO never offered SSH within ${BOOT_TIMEOUT}s" >&2
        return 1
    fi
    echo "READY $boot: SSH after $((SECONDS - started))s"

    # Desktop ready = mate-panel, caja and compiz all running
    # (release-measure.sh / idle-compare.sh's definition).
    started=$SECONDS
    local DESKTOP_READY=no
    while (( SECONDS - started < DESKTOP_TIMEOUT )); do
        if ! vm_alive; then
            echo "FAIL: boot $boot: the VM exited while waiting for the desktop; see $iso_log" >&2
            return 1
        fi
        if guest_ssh 'pgrep -x mate-panel >/dev/null && pgrep -x caja >/dev/null && pgrep -x compiz >/dev/null' 2>/dev/null; then
            DESKTOP_READY=yes
            break
        fi
        echo "WAIT $boot: desktop ($((SECONDS - started))s/$DESKTOP_TIMEOUT)"
        sleep 2
    done
    if [ "$DESKTOP_READY" != yes ]; then
        echo "FAIL: boot $boot: the desktop never started within ${DESKTOP_TIMEOUT}s" >&2
        return 1
    fi
    echo "READY $boot: desktop after $((SECONDS - started))s"

    # The duplicate check samples at guest uptime 300 s, the same point the
    # idle comparison samples (idle-compare.sh's WAIT_UNTIL).
    started=$SECONDS
    UPTIME_OK=no
    while (( SECONDS - started < UPTIME_TIMEOUT )); do
        if ! vm_alive; then
            echo "FAIL: boot $boot: the VM exited while waiting for guest uptime; see $iso_log" >&2
            return 1
        fi
        up=$(guest_ssh 'cut -d" " -f1 /proc/uptime' 2>/dev/null || true)
        if [[ "$up" =~ ^[0-9]+([.][0-9]+)?$ ]] \
            && awk -v u="$up" -v t="$UPTIME_TARGET" 'BEGIN { exit !(u >= t) }'; then
            UPTIME_OK=yes
            break
        fi
        echo "WAIT $boot: guest uptime (${up:-?}s/$UPTIME_TARGET)"
        sleep 5
    done
    if [ "$UPTIME_OK" != yes ]; then
        echo "FAIL: boot $boot: guest uptime never reached ${UPTIME_TARGET}s within ${UPTIME_TIMEOUT}s" >&2
        return 1
    fi
    echo "READY $boot: guest uptime ${UPTIME_TARGET}s after $((SECONDS - started))s"

    if ! guest_ssh 'ps -eo pid=,ppid=,user=,comm=,args=' > "$ps_file"; then
        echo "FAIL: boot $boot: could not list the guest processes" >&2
        return 1
    fi
    if [ ! -s "$ps_file" ]; then
        echo "FAIL: boot $boot: the process list is empty" >&2
        return 1
    fi
    echo "SNAPSHOT $boot: $(wc -l < "$ps_file") processes in $ps_file"

    stop_vm
    rm -f "$qmp_sock"
    rm -rf "$vm_dir"
    CURRENT_VM_DIR=''
    return 0
}

rc=0
for (( boot = 1; boot <= BOOTS; boot++ )); do
    if ! run_boot "$boot"; then
        rc=1
        break
    fi
done

if [ "$rc" -eq 0 ]; then
    for (( boot = 1; boot <= BOOTS; boot++ )); do
        echo "CHECK $boot/$BOOTS:"
        if ! python3 "$CHECKER" --ps "$OUT_DIR/idle-duplicates-boot$boot.ps" \
            --singletons "$SINGLETONS"; then
            rc=1
        fi
    done
fi

if [ "$rc" -eq 0 ]; then
    echo "PASS: $BOOTS boots, no singleton daemon ran twice"
else
    echo "FAIL: duplicate background processes found (or the gate could not run)" >&2
fi
exit "$rc"