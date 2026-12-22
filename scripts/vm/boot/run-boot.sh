#!/bin/bash
# Cold-boot benchmark rig for issue #490: the footprint rig of
# scripts/vm/footprint/run-footprint.sh (fresh offline UEFI QEMU/KVM
# installation of the tagged Spaced Linux ISO, 2 vCPU, 2 GiB RAM, 24 GiB
# virtio disk, 1280x800 VirtIO display, no network, installation media
# detached for the measured boots), measured from power-on to signed-in
# idle desktop, five cold boots, median.
#
# The installed system carries two rig-only additions the footprint install
# does not make, both recorded in boot.json:
#   - a serial getty and LightDM autologin (scripts/vm/footprint/install.sh
#     already adds them, the way ErdOS's own rig samples);
#   - the boot benchmark instrumentation: an inittab sysinit hook that waits
#     for the autologin mate-session and prints one SPACED-BOOT-MARKER line
#     to the system console with the guest's own clocks, and a GRUB cmdline
#     of "loglevel=7 console=ttyS0,115200" so the host can capture the
#     bootchart-style stage timeline over the serial console.
#
# Phases: one fresh unattended installation (the same QMP-typed installer as
# the footprint rig), one instrumentation session, one verification boot
# (not counted), then five counted cold boots. scripts/vm/boot/boot-console.py
# timestamps each boot over the serial console; scripts/vm/boot/aggregate-boot.py
# writes the published boot.json with the raw samples, the median boot's stage
# timeline and the top five slowest stages.
#
# Usage: run-boot.sh
#
# Environment: BOOT_WORK_DIR (/media/rhy/data/sb4-work), BOOT_ISO (defaults
# to the tagged v12.26.2 asset), BOOT_ISO_SHA256 (verified when set),
# BOOT_RUNS (5), BOOT_VNC_PORT (96), BOOT_GIT_REV, BOOT_KEEP_DISK,
# BOOT_FREE_MIN_GB (12), BOOT_INSTALL_TIMEOUT (3900).
set -euo pipefail

SCRIPT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
PROJECT_ROOT=$(cd "$SCRIPT_DIR/../../.." && pwd)
QMP_TYPE=$PROJECT_ROOT/scripts/vm/bench/qmp-type.py
SERIAL_CONSOLE=$PROJECT_ROOT/scripts/vm/footprint/serial-console.py
INSTALL_SH=$PROJECT_ROOT/scripts/vm/footprint/install.sh
SAMPLER=$PROJECT_ROOT/scripts/measure-footprint.sh
BOOT_CONSOLE=$SCRIPT_DIR/boot-console.py
AGGREGATE=$SCRIPT_DIR/aggregate-boot.py

WORK_DIR=${BOOT_WORK_DIR:-/media/rhy/data/sb4-work}
SPACED_VERSION=$(<"$PROJECT_ROOT/VERSION")
ISO=${BOOT_ISO:-/media/rhy/data/sb2-work/spaced-linux-$SPACED_VERSION-amd64.iso}
[ -f "$ISO" ] || ISO=$PROJECT_ROOT/build/iso/spaced-linux-$SPACED_VERSION-amd64.iso
EXPECTED_ISO_SHA256=${BOOT_ISO_SHA256:-fb3a66e27b0c122c6b7a783e17d6426e1336d2a7da5f7494b66445c9aa70de0b}
RUNS=${BOOT_RUNS:-5}
RAM_MB=${BOOT_RAM_MB:-2048}
CPUS=${BOOT_CPUS:-2}
DISK_SIZE=${BOOT_DISK_SIZE:-24G}
VNC_PORT=${BOOT_VNC_PORT:-96}
OVMF_CODE=${BOOT_OVMF_CODE:-/usr/share/OVMF/OVMF_CODE_4M.fd}
OVMF_VARS=${BOOT_OVMF_VARS:-/usr/share/OVMF/OVMF_VARS_4M.fd}
GUEST_USER=user
GUEST_PASSWORD=spaced
FREE_MIN_GB=${BOOT_FREE_MIN_GB:-12}
INSTALL_TIMEOUT=${BOOT_INSTALL_TIMEOUT:-3900}
GIT_REV=${BOOT_GIT_REV:-$(git -C "$PROJECT_ROOT" rev-parse HEAD 2>/dev/null || echo unknown)}

for path in "$QMP_TYPE" "$SERIAL_CONSOLE" "$INSTALL_SH" "$SAMPLER" \
            "$BOOT_CONSOLE" "$AGGREGATE" "$OVMF_CODE" "$OVMF_VARS"; do
    [ -f "$path" ] || { echo "missing rig file: $path" >&2; exit 2; }
done
command -v qemu-system-x86_64 >/dev/null || { echo "no qemu-system-x86_64" >&2; exit 2; }
command -v xorriso >/dev/null || { echo "no xorriso to build the tools ISO" >&2; exit 2; }
[ -f "$ISO" ] || { echo "no ISO at $ISO; pass BOOT_ISO=<path to the tagged asset>" >&2; exit 2; }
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
if [ "$ISO_SHA256" != "$EXPECTED_ISO_SHA256" ]; then
    echo "ISO sha256 mismatch: got $ISO_SHA256, expected $EXPECTED_ISO_SHA256" >&2
    exit 1
fi
QEMU_VERSION=$(qemu-system-x86_64 --version | head -n 1)

echo "RIG: qemu=$QEMU_VERSION iso=$ISO"
echo "RIG: iso_bytes=$ISO_BYTES iso_sha256=$ISO_SHA256 git_rev=$GIT_REV"
echo "RIG: machine q35 KVM ${CPUS}vcpu ${RAM_MB}MiB disk $DISK_SIZE virtio-vga 1280x800, no NIC, offline UEFI"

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

RIG_DIR="$WORK_DIR/rig"
mkdir -p "$RIG_DIR"
rm -f "$RIG_DIR/qmp.sock" "$RIG_DIR/serial.sock"

install_status() {
    # The first sector of the results disk: a fixed-width status line.
    dd if="$RIG_DIR/results.raw" bs=512 count=1 status=none 2>/dev/null | tr -d '\0' | head -n 1
}

wait_for_install_status() {
    # $1: seconds, $2: wanted status prefix.
    local deadline=$((SECONDS + $1)) status
    while (( SECONDS < deadline )); do
        status=$(install_status) || true
        case "$status" in
            "status=$2"*) echo "$status"; return 0 ;;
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
    # $1: phase directory (sockets and QEMU's own logs), $2: pidfile,
    # $3...: extra boot arguments. The measured disks and firmware variables
    # are the rig's single installed system, shared by every phase.
    local phase_dir=$1 pidfile=$2; shift 2
    rm -f "$phase_dir/qmp.sock" "$phase_dir/serial.sock" "$pidfile"
    mkdir -p "$phase_dir"
    qemu-system-x86_64 \
        -machine q35 -enable-kvm -cpu host -smp "$CPUS" -m "$RAM_MB" \
        -drive "if=pflash,format=raw,readonly=on,file=$OVMF_CODE" \
        -drive "if=pflash,format=raw,file=$RIG_DIR/vars.fd" \
        -vga none -device "virtio-vga,xres=1280,yres=800" \
        -display none -vnc "127.0.0.1:$VNC_PORT" \
        -drive "file=$RIG_DIR/disk.qcow2,if=virtio,format=qcow2" \
        -drive "file=$RIG_DIR/results.raw,if=virtio,format=raw" \
        -rtc base=utc "$@" \
        -serial "unix:$phase_dir/serial.sock,server=on,wait=off" \
        -qmp "unix:$phase_dir/qmp.sock,server=on,wait=off" &
    # QEMU 11's -daemonize keeps a supervisor parent that blocks this script,
    # so the VM is launched in the background and its pid recorded directly.
    echo $! > "$pidfile"
    disown 2>/dev/null || true
}

# --- phase 1: the fresh unattended installation ------------------------------
echo "== PHASE install: fresh installation in $RIG_DIR"
rm -rf "$RIG_DIR"
mkdir -p "$RIG_DIR"
qemu-img create -f qcow2 "$RIG_DIR/disk.qcow2" "$DISK_SIZE" >/dev/null
dd if=/dev/zero of="$RIG_DIR/results.raw" bs=1M count=8 status=none
cp "$OVMF_VARS" "$RIG_DIR/vars.fd"

mkdir -p "$WORK_DIR/install-phase"
start_rig_vm "$WORK_DIR/install-phase" "$WORK_DIR/install-phase/qemu.pid" \
    -drive "file=$ISO,media=cdrom,if=ide,index=0" \
    -drive "file=$TOOLS_ISO,media=cdrom,if=ide,index=1" \
    -boot order=d > "$WORK_DIR/install-phase/qemu.log" 2>&1
loadavg=$(cut -d' ' -f1-3 /proc/loadavg)
strata=no
pgrep -x strata >/dev/null 2>&1 && strata=yes
echo "install: VM up (host load $loadavg, strata running: $strata); waiting for the live desktop"
sleep 100
installed=no
for attempt in 1 2 3 4 5 6; do
    if ! vm_alive "$WORK_DIR/install-phase/qemu.pid"; then
        guest_status=$(install_status) || true
        case "$guest_status" in
            status=ok*) installed=yes ;;
        esac
        echo "install: the guest is gone (${guest_status:-<no status>}); stopping the recipe attempts"
        break
    fi
    echo "install: terminal recipe attempt $attempt"
    python3 "$QMP_TYPE" --qmp "$WORK_DIR/install-phase/qmp.sock" combo ctrl-alt-t || true
    sleep 3
    python3 "$QMP_TYPE" --qmp "$WORK_DIR/install-phase/qmp.sock" type "$INSTALL_CMD" || true
    python3 "$QMP_TYPE" --qmp "$WORK_DIR/install-phase/qmp.sock" key ret || true
    if wait_for_install_status 45 running >/dev/null 2>&1; then
        installed=yes
        break
    fi
    python3 "$QMP_TYPE" --qmp "$WORK_DIR/install-phase/qmp.sock" combo alt-f2 || true
    sleep 2
    python3 "$QMP_TYPE" --qmp "$WORK_DIR/install-phase/qmp.sock" type mate-terminal || true
    python3 "$QMP_TYPE" --qmp "$WORK_DIR/install-phase/qmp.sock" key ret || true
    sleep 3
    python3 "$QMP_TYPE" --qmp "$WORK_DIR/install-phase/qmp.sock" type "$INSTALL_CMD" || true
    python3 "$QMP_TYPE" --qmp "$WORK_DIR/install-phase/qmp.sock" key ret || true
    if wait_for_install_status 45 running >/dev/null 2>&1; then
        installed=yes
        break
    fi
done
if [ "$installed" != yes ]; then
    python3 "$QMP_TYPE" --qmp "$WORK_DIR/install-phase/qmp.sock" screen "$WORK_DIR/install-phase/screen-failed.ppm" >/dev/null 2>&1 || true
    stop_vm "$WORK_DIR/install-phase/qemu.pid"
    echo "install: FAILED the live desktop never took the install command" >&2
    exit 1
fi
echo "install: install started; waiting for the guest to power off (up to ${INSTALL_TIMEOUT}s)"
deadline=$((SECONDS + INSTALL_TIMEOUT))
while (( SECONDS < deadline )) && vm_alive "$WORK_DIR/install-phase/qemu.pid"; do
    sleep 10
done
if vm_alive "$WORK_DIR/install-phase/qemu.pid"; then
    echo "install: install did not finish within ${INSTALL_TIMEOUT}s" >&2
    stop_vm "$WORK_DIR/install-phase/qemu.pid"
    exit 1
fi
status=$(install_status) || true
dd if="$RIG_DIR/results.raw" bs=64K skip=1 status=none 2>/dev/null \
    | tr -d '\0' | head -c 7500000 > "$WORK_DIR/install.log" || true
case "$status" in
    status=ok*) echo "install: OK ($(wc -l < "$WORK_DIR/install.log") log lines)" ;;
    *)
        echo "install: status was: ${status:-<none>}" >&2
        tail -n 30 "$WORK_DIR/install.log" 2>/dev/null || true
        exit 1
        ;;
esac

# --- phase 2: the rig-only instrumentation session ---------------------------
# The marker script, its inittab sysinit hook and the verbose serial GRUB
# cmdline, applied over the serial console; the guest powers itself off.
# Everything is base64-encoded on the host so the single line typed into the
# guest shell carries no quoting hazards at any layer.
echo "== PHASE instrument: rig-only boot instrumentation"

# The marker: an inittab sysinit hook backgrounds this; it waits for the
# autologin MATE session and prints one marker line to the system console
# with the guest's own clocks. It mounts /proc itself if it is not up yet
# (the kernel does not auto-mount devtmpfs here) and opens /dev/console only
# when the marker fires, which is always after the desktop is up.
MARKER_SCRIPT=$(cat <<'MARKER_EOF'
#!/bin/sh
# Rig-only boot-benchmark marker (issue #490): waits for the autologin MATE
# session and prints one marker line to the system console with the clocks.
(
    [ -d /proc/1 ] || mount -t proc proc /proc 2>/dev/null
    i=0
    while [ "$i" -lt 5500 ]; do
        if pgrep -x mate-session >/dev/null 2>&1; then
            printf 'SPACED-BOOT-MARKER uptime=%s epoch=%s\n' \
                "$(cut -d' ' -f1 /proc/uptime)" "$(date +%s)" \
                >/dev/console 2>/dev/null
            exit 0
        fi
        i=$((i + 1))
        sleep 0.1
    done
    printf 'SPACED-BOOT-MARKER-TIMEOUT\n' >/dev/console 2>/dev/null
    exit 0
) &
exit 0
MARKER_EOF
)
MARKER_B64=$(printf '%s\n' "$MARKER_SCRIPT" | base64 -w0)

# What the guest runs as root over the serial console: install the marker,
# hook it into inittab, switch the GRUB cmdline to the verbose serial boot,
# then emit the JSON serial-console.py captures.
OUTER_SCRIPT=$(cat <<'OUTER_EOF'
printf %s __MARKER_B64__ | base64 -d > /etc/init.d/spaced-boot-bench
chmod 0755 /etc/init.d/spaced-boot-bench
grep -q '^bm::sysinit' /etc/inittab || echo 'bm::sysinit:/etc/init.d/spaced-boot-bench start' >> /etc/inittab
sed -i 's/^GRUB_CMDLINE_LINUX_DEFAULT=.*/GRUB_CMDLINE_LINUX_DEFAULT="loglevel=7 console=ttyS0,115200"/' /etc/default/grub
update-grub
echo FOOTPRINT-JSON-BEGIN
echo '{"rig":"sb4-boot","instrumented":true}'
echo FOOTPRINT-JSON-END
echo SB2-MEASURE-DONE
OUTER_EOF
)
OUTER_SCRIPT=${OUTER_SCRIPT//__MARKER_B64__/$MARKER_B64}
OUTER_B64=$(printf '%s\n' "$OUTER_SCRIPT" | base64 -w0)

INSTRUMENT_CMD="printf '%s\\n' '$GUEST_PASSWORD' | sudo -S -p '' bash -c \"\$(echo $OUTER_B64 | base64 -d)\""
echo "instrument: command assembled ($(wc -c <<< "$INSTRUMENT_CMD") bytes)"

mkdir -p "$WORK_DIR/instrument"
start_rig_vm "$WORK_DIR/instrument" "$WORK_DIR/instrument/qemu.pid" -boot order=c \
    > "$WORK_DIR/instrument/qemu.log" 2>&1
python3 "$SERIAL_CONSOLE" --serial "$WORK_DIR/instrument/serial.sock" \
    --user "$GUEST_USER" --password "$GUEST_PASSWORD" \
    --measure-cmd "$INSTRUMENT_CMD" \
    --json-out "$WORK_DIR/instrument/instrument.json" \
    || { echo "instrument: FAILED" >&2; stop_vm "$WORK_DIR/instrument/qemu.pid"; exit 1; }
stop_vm "$WORK_DIR/instrument/qemu.pid" 2>/dev/null || true
sleep 2

# --- phase 3: the verification boot (not counted) ----------------------------
echo "== PHASE verify: one instrumented cold boot"
mkdir -p "$WORK_DIR/run0"
t0=$(date +%s.%N)
start_rig_vm "$WORK_DIR/run0" "$WORK_DIR/run0/qemu.pid" -boot order=c \
    > "$WORK_DIR/run0/qemu.log" 2>&1
python3 "$BOOT_CONSOLE" --serial "$WORK_DIR/run0/serial.sock" \
    --qmp "$WORK_DIR/run0/qmp.sock" --poweron-epoch "$t0" \
    --user "$GUEST_USER" --password "$GUEST_PASSWORD" \
    --json-out "$WORK_DIR/run0/boot-run0.json" \
    --raw-out "$WORK_DIR/run0/serial-raw.log" \
    --marker-timeout 570 \
    2> "$WORK_DIR/run0/boot-console.err" \
    || { echo "verify: the instrumented boot did not measure" >&2; cat "$WORK_DIR/run0/boot-console.err" >&2; stop_vm "$WORK_DIR/run0/qemu.pid"; exit 1; }
python3 - "$WORK_DIR/run0/boot-run0.json" "$WORK_DIR/run0/serial-raw.log" <<'EOF'
import json, sys
report = json.load(open(sys.argv[1]))
uptime = report.get('guest_uptime_at_desktop_seconds')
marker = report.get('marker_line', '')
total = report.get('host_poweron_to_desktop_seconds')
if 'TIMEOUT' in marker:
    sys.exit('verification boot: the desktop marker TIMED OUT')
if uptime is None or not (5.0 < uptime < 600.0):
    sys.exit('verification boot: implausible guest uptime %r' % uptime)
if total is None or not (5.0 < total < 900.0):
    sys.exit('verification boot: implausible host boot time %r' % total)
raw = open(sys.argv[2], 'rb').read()
if b'SPACED-BOOT-MARKER' not in raw:
    sys.exit('verification boot: the serial capture has no marker')
# The instrumented cmdline must put the whole boot timeline on the serial
# console; without these the stage timeline below would be empty.
for needle in (b'Linux version', b'Run /init as init process',
               b'INIT: Entering runlevel: 2',
               b'makefile-style concurrent boot in runlevel 2'):
    if needle not in raw:
        sys.exit('verification boot: the serial capture is missing %r'
                 % needle.decode())
print('verify: OK marker uptime %.2fs, host %.2fs, %d service lines'
      % (uptime, total, raw.count(b'\nStarting ')))
EOF
stop_vm "$WORK_DIR/run0/qemu.pid" 2>/dev/null || true

# --- phases 4..: the counted cold boots ---------------------------------------
for run_index in $(seq 1 "$RUNS"); do
    echo "== BOOT $run_index/$RUNS"
    boot_dir="$WORK_DIR/run$run_index"
    rm -rf "$boot_dir"
    mkdir -p "$boot_dir"
    # The power-on epoch: recorded just before QEMU is exec'd, so it includes
    # the OVMF firmware and the GRUB menu like a real power-on does.
    t0=$(date +%s.%N)
    start_rig_vm "$boot_dir" "$boot_dir/qemu.pid" -boot order=c \
        > "$boot_dir/qemu.log" 2>&1
    if ! python3 "$BOOT_CONSOLE" --serial "$boot_dir/serial.sock" \
        --qmp "$boot_dir/qmp.sock" --poweron-epoch "$t0" \
        --user "$GUEST_USER" --password "$GUEST_PASSWORD" \
        --json-out "$boot_dir/boot-run$run_index.json" \
        --raw-out "$boot_dir/serial-raw.log" \
        --marker-timeout 570 \
        2> "$boot_dir/boot-console.err"; then
        echo "boot $run_index: FAILED" >&2
        cat "$boot_dir/boot-console.err" >&2
        stop_vm "$boot_dir/qemu.pid" 2>/dev/null || true
        exit 1
    fi
    # A cold boot means fully powered off before the next one starts.
    waited=0
    while vm_alive "$boot_dir/qemu.pid" && (( waited < 60 )); do
        sleep 1
        waited=$((waited + 1))
    done
    stop_vm "$boot_dir/qemu.pid" 2>/dev/null || true
    sleep 3
done

# --- aggregation ---------------------------------------------------------------
echo "== AGGREGATE: writing $WORK_DIR/boot.json"
python3 "$AGGREGATE" --work-dir "$WORK_DIR" --git-rev "$GIT_REV" \
    --iso-sha256 "$ISO_SHA256" --iso-bytes "$ISO_BYTES" --runs "$RUNS" \
    --out "$WORK_DIR/boot.json"

if [ "${BOOT_KEEP_DISK:-0}" != 1 ]; then
    rm -f "$RIG_DIR/disk.qcow2" "$RIG_DIR/vars.fd"
fi

echo "Artifacts: $WORK_DIR/boot.json, $WORK_DIR/run*/{boot-run*.json,serial-raw.log}"
echo "RESULT: runs=$RUNS measured=$RUNS"