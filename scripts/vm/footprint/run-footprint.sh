#!/bin/bash
# Footprint benchmark rig for issue #487: fresh offline UEFI QEMU/KVM installs
# of the Spaced Linux ISO, measured the ErdOS way (erd.sh/guide/2/
# benchmarks.html): 2 vCPU, 2 GiB RAM, 24 GiB virtio disk, 1280x800 VirtIO
# display, no network, no Bluetooth, no 3D; the install ISO detached before
# the measurement; five /proc/meminfo samples ten seconds apart after a two
# minute settle; df used blocks on root and EFI only.
#
# Each run is one fresh installation: the live ISO is driven over QMP (the
# same terminal-recipe pattern scripts/vm/bench/run-bench.sh uses) into
# scripts/vm/footprint/install.sh on a small tools ISO, which replays the
# Calamares sequence and powers the guest off; a raw results disk carries the
# install log and a status line back to the host. The measurement then boots
# the installed disk alone and scripts/vm/footprint/serial-console.py signs in
# over the serial console, confirms the idle desktop, and captures
# scripts/measure-footprint.sh's JSON.
#
# Per run the work dir keeps: footprint-run<N>.json, install.log, results.raw,
# the QEMU pidfiles and a screen dump. The qcow2 disk is deleted afterwards
# (set FOOTPRINT_KEEP_DISK=1 to keep it for inspection).
#
# Usage: run-footprint.sh [RUN-COUNT]
#
# Environment: FOOTPRINT_WORK_DIR (/media/rhy/data/sb2-work), FOOTPRINT_ISO
# (the tagged v12.26.2 ISO; defaults to the repo's build/iso path),
# FOOTPRINT_RUNS (3), FOOTPRINT_RAM_MB (2048), FOOTPRINT_CPUS (2),
# FOOTPRINT_DISK_SIZE (24G), FOOTPRINT_VNC_PORT (95), FOOTPRINT_GIT_REV,
# FOOTPRINT_ISO_SHA256 (when set, the ISO must match it), FOOTPRINT_KEEP_DISK,
# FOOTPRINT_FREE_MIN_GB (12), FOOTPRINT_INSTALL_TIMEOUT (3900).
set -euo pipefail

SCRIPT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
PROJECT_ROOT=$(cd "$SCRIPT_DIR/../../.." && pwd)
QMP_TYPE=$PROJECT_ROOT/scripts/vm/bench/qmp-type.py
SERIAL_CONSOLE=$SCRIPT_DIR/serial-console.py
INSTALL_SH=$SCRIPT_DIR/install.sh
SAMPLER=$PROJECT_ROOT/scripts/measure-footprint.sh

WORK_DIR=${FOOTPRINT_WORK_DIR:-/media/rhy/data/sb2-work}
SPACED_VERSION=$(<"$PROJECT_ROOT/VERSION")
ISO=${FOOTPRINT_ISO:-$PROJECT_ROOT/build/iso/spaced-linux-$SPACED_VERSION-amd64.iso}
RUNS=${FOOTPRINT_RUNS:-${1:-3}}
RAM_MB=${FOOTPRINT_RAM_MB:-2048}
CPUS=${FOOTPRINT_CPUS:-2}
DISK_SIZE=${FOOTPRINT_DISK_SIZE:-24G}
VNC_PORT=${FOOTPRINT_VNC_PORT:-95}
OVMF_CODE=${FOOTPRINT_OVMF_CODE:-/usr/share/OVMF/OVMF_CODE_4M.fd}
OVMF_VARS=${FOOTPRINT_OVMF_VARS:-/usr/share/OVMF/OVMF_VARS_4M.fd}
GUEST_USER=user
GUEST_PASSWORD=spaced
FREE_MIN_GB=${FOOTPRINT_FREE_MIN_GB:-12}
INSTALL_TIMEOUT=${FOOTPRINT_INSTALL_TIMEOUT:-3900}
GIT_REV=${FOOTPRINT_GIT_REV:-$(git -C "$PROJECT_ROOT" rev-parse HEAD 2>/dev/null || echo unknown)}

for path in "$QMP_TYPE" "$SERIAL_CONSOLE" "$INSTALL_SH" "$SAMPLER" \
            "$OVMF_CODE" "$OVMF_VARS"; do
    [ -f "$path" ] || { echo "missing rig file: $path" >&2; exit 2; }
done
command -v qemu-system-x86_64 >/dev/null || { echo "no qemu-system-x86_64" >&2; exit 2; }
command -v xorriso >/dev/null || { echo "no xorriso to build the tools ISO" >&2; exit 2; }
[ -f "$ISO" ] || {
    echo "no ISO at $ISO; pass FOOTPRINT_ISO=<path to the tagged v12.26.2 asset>" >&2
    exit 2
}
case "$RUNS" in (''|*[!0-9]*) echo "invalid run count: $RUNS" >&2; exit 2 ;; esac

free_gb() {
    df -BG --output=avail "$(dirname "$WORK_DIR")" 2>/dev/null | tail -n 1 | tr -dc '0-9'
}
available_gb=$(free_gb)
if [ -z "$available_gb" ] || (( available_gb < FREE_MIN_GB )); then
    echo "REFUSED: ${available_gb:-0} GB free on $(dirname "$WORK_DIR"); need at least ${FREE_MIN_GB} GB"
    exit 1
fi

ISO_BYTES=$(stat -c %s "$ISO")
ISO_SHA256=$(sha256sum "$ISO" | cut -d' ' -f1)
if [ -n "${FOOTPRINT_ISO_SHA256:-}" ] && [ "$ISO_SHA256" != "$FOOTPRINT_ISO_SHA256" ]; then
    echo "ISO sha256 mismatch: got $ISO_SHA256, expected $FOOTPRINT_ISO_SHA256" >&2
    exit 1
fi
QEMU_VERSION=$(qemu-system-x86_64 --version | head -n 1)

echo "RIG: qemu=$QEMU_VERSION iso=$ISO"
echo "RIG: iso_bytes=$ISO_BYTES iso_sha256=$ISO_SHA256 git_rev=$GIT_REV"
echo "RIG: machine q35 KVM 2vcpu ${RAM_MB}MiB disk $DISK_SIZE virtio-vga 1280x800, no NIC, offline UEFI"

# The tools ISO carries the installer and the sampler; the guest mounts it and
# runs the installer from there (no network exists to fetch anything).
TOOLS_ISO="$WORK_DIR/tools.iso"
mkdir -p "$WORK_DIR"
xorriso -as mkisofs -V SPACEDTOOLS -J -r -o "$TOOLS_ISO" \
    "$INSTALL_SH" "$SAMPLER" >/dev/null

# One command typed into the live desktop's terminal: find the tools ISO among
# the attached optical drives, mount it, run the installer. Everything is
# lowercase so the QMP typist never needs a shift it might not resolve.
# shellcheck disable=SC2016  # the guest-side $d must stay unexpanded on the host
INSTALL_CMD='sudo bash -c '"'"'for d in /dev/sr0 /dev/sr1 /dev/sr2; do mkdir -p /mnt/t && mount -o ro "$d" /mnt/t 2>/dev/null && [ -f /mnt/t/install.sh ] && break; done; bash /mnt/t/install.sh'"'"''

install_status() {
    # The first sector of the results disk: a fixed-width status line.
    dd if="$1/results.raw" bs=512 count=1 status=none 2>/dev/null | tr -d '\0' | head -n 1
}

wait_for_install_status() {
    # $1: run dir, $2: seconds, $3: wanted status prefix.
    local deadline=$((SECONDS + $2)) status
    while (( SECONDS < deadline )); do
        status=$(install_status "$1") || true
        case "$status" in
            "status=$3"*) echo "$status"; return 0 ;;
        esac
        sleep 5
    done
    return 1
}

vm_alive() {
    local pidfile=$1
    [ -f "$pidfile" ] && kill -0 "$(cat "$pidfile")" 2>/dev/null
}

stop_vm() {
    # Only the pidfile this runner wrote is ever signalled, never by name.
    local pidfile=$1 pid waited=0
    if [ -f "$pidfile" ]; then
        pid=$(cat "$pidfile" 2>/dev/null || true)
        if [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null; then
            kill "$pid" 2>/dev/null || true
            while (( waited < 20 )) && kill -0 "$pid" 2>/dev/null; do
                sleep 0.5
                waited=$((waited + 1))
            done
            kill -KILL "$pid" 2>/dev/null || true
        fi
        rm -f "$pidfile"
    fi
}

start_rig_vm() {
    # $1: run dir, $2: extra boot arguments (the ISOs for the install phase,
    # none for the measurement phase, which boots the installed disk alone).
    # wait=off on the serial chardev: QEMU 11 holds a server-mode serial
    # socket's VM at start until a client connects, and the measurement
    # console only connects after the installed system is up.
    local run_dir=$1; shift
    rm -f "$run_dir/qmp.sock" "$run_dir/serial.sock" "$run_dir/qemu.pid"
    qemu-system-x86_64 \
        -machine q35 -enable-kvm -cpu host -smp "$CPUS" -m "$RAM_MB" \
        -drive "if=pflash,format=raw,readonly=on,file=$OVMF_CODE" \
        -drive "if=pflash,format=raw,file=$run_dir/vars.fd" \
        -vga none -device "virtio-vga,xres=1280,yres=800" \
        -display none -vnc "127.0.0.1:$VNC_PORT" \
        -drive "file=$run_dir/disk.qcow2,if=virtio,format=qcow2" \
        -drive "file=$run_dir/results.raw,if=virtio,format=raw" \
        -rtc base=utc "$@" \
        -serial "unix:$run_dir/serial.sock,server=on,wait=off" \
        -qmp "unix:$run_dir/qmp.sock,server=on,wait=off" &
    # QEMU 11's -daemonize keeps a supervisor parent that blocks this script,
    # so the VM is launched in the background and its pid recorded directly.
    echo $! > "$run_dir/qemu.pid"
    disown 2>/dev/null || true
}

ok_runs=0
failed_runs=0
for run_index in $(seq 1 "$RUNS"); do
    run_dir="$WORK_DIR/run$run_index"
    echo "== RUN $run_index/$RUNS: fresh install in $run_dir"
    rm -rf "$run_dir"
    mkdir -p "$run_dir"
    qemu-img create -f qcow2 "$run_dir/disk.qcow2" "$DISK_SIZE" >/dev/null
    dd if=/dev/zero of="$run_dir/results.raw" bs=1M count=8 status=none
    cp "$OVMF_VARS" "$run_dir/vars.fd"

    # --- install phase: the live ISO, driven over QMP -----------------------
    # Both optical drives are attached with explicit ide indices: the q35 auto
    # placement collides with the pflash and virtio drives otherwise.
    start_rig_vm "$run_dir" \
        -drive "file=$ISO,media=cdrom,if=ide,index=0" \
        -drive "file=$TOOLS_ISO,media=cdrom,if=ide,index=1" \
        -boot order=d > "$run_dir/qemu-install.log" 2>&1
    loadavg=$(cut -d' ' -f1-3 /proc/loadavg)
    strata=no
    pgrep -x strata >/dev/null 2>&1 && strata=yes
    echo "RUN $run_index: VM up (host load $loadavg, strata running: $strata); waiting for the live desktop"
    sleep 100
    installed=no
    for attempt in 1 2 3 4 5 6; do
        if ! vm_alive "$run_dir/qemu.pid"; then
            # The guest ended on its own: keep whatever status it left so the
            # outcome below is reported from the install, not from the typing.
            guest_status=$(install_status "$run_dir") || true
            case "$guest_status" in
                status=ok*) installed=yes ;;
            esac
            echo "RUN $run_index: the guest is gone (${guest_status:-<no status>}); stopping the recipe attempts"
            break
        fi
        echo "RUN $run_index: terminal recipe attempt $attempt"
        python3 "$QMP_TYPE" --qmp "$run_dir/qmp.sock" combo ctrl-alt-t || true
        sleep 3
        python3 "$QMP_TYPE" --qmp "$run_dir/qmp.sock" type "$INSTALL_CMD" || true
        python3 "$QMP_TYPE" --qmp "$run_dir/qmp.sock" key ret || true
        if wait_for_install_status "$run_dir" 45 running >/dev/null 2>&1; then
            installed=yes
            break
        fi
        python3 "$QMP_TYPE" --qmp "$run_dir/qmp.sock" combo alt-f2 || true
        sleep 2
        python3 "$QMP_TYPE" --qmp "$run_dir/qmp.sock" type mate-terminal || true
        python3 "$QMP_TYPE" --qmp "$run_dir/qmp.sock" key ret || true
        sleep 3
        python3 "$QMP_TYPE" --qmp "$run_dir/qmp.sock" type "$INSTALL_CMD" || true
        python3 "$QMP_TYPE" --qmp "$run_dir/qmp.sock" key ret || true
        if wait_for_install_status "$run_dir" 45 running >/dev/null 2>&1; then
            installed=yes
            break
        fi
    done
    if [ "$installed" != yes ]; then
        python3 "$QMP_TYPE" --qmp "$run_dir/qmp.sock" screen "$run_dir/screen-install-failed.ppm" >/dev/null 2>&1 || true
        stop_vm "$run_dir/qemu.pid"
        echo "RUN $run_index: FAILED the live desktop never took the install command"
        failed_runs=$((failed_runs + 1))
    else
        echo "RUN $run_index: install started; waiting for the guest to power off (up to ${INSTALL_TIMEOUT}s)"
        deadline=$((SECONDS + INSTALL_TIMEOUT))
        while (( SECONDS < deadline )) && vm_alive "$run_dir/qemu.pid"; do
            sleep 10
        done
        if vm_alive "$run_dir/qemu.pid"; then
            echo "RUN $run_index: install did not finish within ${INSTALL_TIMEOUT}s"
            stop_vm "$run_dir/qemu.pid"
        fi
        status=$(install_status "$run_dir") || true
        python3 "$QMP_TYPE" --qmp "$run_dir/qmp.sock" screen "$run_dir/screen-install-end.ppm" >/dev/null 2>&1 || true
        dd if="$run_dir/results.raw" bs=64K skip=1 status=none 2>/dev/null \
            | tr -d '\0' | head -c 7500000 > "$run_dir/install.log" || true
        case "$status" in
            status=ok*)
                echo "RUN $run_index: install OK ($(wc -l < "$run_dir/install.log") log lines)"
                # --- measurement phase: the installed disk, ISOs detached ----
                start_rig_vm "$run_dir" -boot order=c \
                    > "$run_dir/qemu-measure.log" 2>&1
                measure_cmd="/usr/local/sbin/measure-footprint.sh"
                measure_cmd+=" --iso-sha256 $ISO_SHA256 --iso-bytes $ISO_BYTES"
                measure_cmd+=" --git-rev $GIT_REV --label sb2-run$run_index"
                measure_cmd+=" > /var/tmp/fp.json 2>/var/tmp/fp.err"
                measure_cmd+="; echo SB2-MEASURE-RC=\$?"
                measure_cmd+="; cat /var/tmp/fp.json"
                measure_cmd+="; echo SB2-MEASURE-DONE"
                if python3 "$SERIAL_CONSOLE" --serial "$run_dir/serial.sock" \
                    --user "$GUEST_USER" --password "$GUEST_PASSWORD" \
                    --measure-cmd "$measure_cmd" \
                    --json-out "$run_dir/footprint-run$run_index.json"; then
                    echo "RUN $run_index: MEASURED"
                    ok_runs=$((ok_runs + 1))
                else
                    python3 "$QMP_TYPE" --qmp "$run_dir/qmp.sock" screen "$run_dir/screen-measure-failed.ppm" >/dev/null 2>&1 || true
                    stop_vm "$run_dir/qemu.pid"
                    echo "RUN $run_index: FAILED during measurement"
                    failed_runs=$((failed_runs + 1))
                fi
                ;;
            *)
                echo "RUN $run_index: install status was: ${status:-<none>}"
                echo "RUN $run_index: last 30 install log lines:"
                tail -n 30 "$run_dir/install.log" 2>/dev/null || true
                failed_runs=$((failed_runs + 1))
                ;;
        esac
    fi

    if [ "${FOOTPRINT_KEEP_DISK:-0}" != 1 ]; then
        rm -f "$run_dir/disk.qcow2" "$run_dir/vars.fd"
    fi
done

echo "Artifacts: $WORK_DIR/run*/{footprint-run*.json,install.log}"
echo "RESULT: runs=$RUNS measured=$ok_runs failed=$failed_runs"
[ "$failed_runs" -eq 0 ]