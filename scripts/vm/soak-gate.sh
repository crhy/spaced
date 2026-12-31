#!/bin/bash
# 60-minute soak gate for the Spaced Linux release image (task rel2-spaced-soak-gate).
#
# rhY 2026-12-17: "We need to make sure spaced is rock solid and reliable moving
# forward." Two past failures this gate exists for: cups-browsed reached 3.2 GB
# on a real install and died unnoticed (issue s1228s), and background daemons
# ran twice (issue #424, spaced-gate-duplicates). Neither is visible to a boot
# check - they only show up after an hour of a desktop in use - so this gate
# soaks a real installed system and fails on any of: a process whose RSS grew by
# more than 20 MB over the last 30 minutes, a process above its entry in
# config/memory-budgets.txt, a service that was running when the soak started and
# is not at the end, a singleton from config/singleton-processes.txt running more
# than once, or a kernel oops or OOM kill.
#
# The rig is the one scripts/vm/footprint/run-footprint.sh already proves, minus
# the benchmark:
#
#   1. the tagged release ISO is installed unattended onto a 24 GiB qcow2 by
#      scripts/vm/footprint/install.sh, driven from the live desktop over QMP
#      with the footprint rig's own terminal recipe. The installed image is
#      cached under the work directory keyed by the ISO's sha256 and is never
#      written to again, so every soak boots a pristine copy through a throwaway
#      qcow2 overlay;
#   2. that image is booted with 4 GB of RAM, a SLIRP NIC (NetworkManager brings
#      eth0 up on its own; the host is 10.0.2.2) and a serial console - the
#      installed system has no SSH server, the installer removed it;
#   3. scripts/vm/soak/serial-session.py signs in over that console, pushes
#      scripts/vm/soak/guest-soak.sh, and the guest creates the CUPS queue that
#      points at an ippeveprinter the gate runs on the host, starts a print job
#      every five minutes, and leaves scripts/vm/soak/guest-sampler.sh sampling
#      for SOAK_MINUTES;
#   4. every 30 s the guest records per-process RSS, every /etc/init.d service's
#      status and a full ps snapshot. The host pulls the whole directory back and
#      scripts/vm/soak/analyze-soak.py turns it into the verdict, running
#      scripts/vm/qemu/duplicates-check.py unmodified over every sample.
#
# Everything lands in build/soak/<timestamp>/ (guest records, the per-sample
# duplicate verdicts, analysis.txt) with build/soak/latest pointing at it and
# summary.txt inside - the release gate's artefact.
#
# Usage: SOAK_MINUTES=20 bash scripts/vm/soak-gate.sh (the release gate runs 20 minutes under load)
#
# Environment: SOAK_MINUTES (60, the soak length), SOAK_ISO (the release ISO;
# defaults to build/iso, then the work directory's isos cache, then the
# published GitHub release asset for the repo's VERSION), SOAK_WORK_DIR
# (/media/rhy/data/spaced-soak-gate by default: the qcow2 cache and the live
# guest need room the repository's own filesystem does not have),
# SOAK_REUSE_DISK (0 forces a fresh install even when the cache is warm),
# SOAK_KEEP_DISK (1 keeps the soak guest's overlay for inspection),
# SOAK_FREE_MIN_GB (20), SOAK_INSTALL_TIMEOUT (1500), SOAK_VNC_PORT (127).
set -euo pipefail

SCRIPT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
PROJECT_ROOT=$(cd "$SCRIPT_DIR/../.." && pwd)
SOAK=$SCRIPT_DIR/soak
QMP_TYPE=$PROJECT_ROOT/scripts/vm/bench/qmp-type.py
INSTALL_SH=$PROJECT_ROOT/scripts/vm/footprint/install.sh
SINGLETONS=$PROJECT_ROOT/config/singleton-processes.txt
BUDGETS=$PROJECT_ROOT/config/memory-budgets.txt
WORKLOAD=$PROJECT_ROOT/config/soak-workload.txt
LIFECYCLE=$PROJECT_ROOT/config/soak-service-lifecycle.txt
SESSION=$SOAK/serial-session.py
GUEST_SOAK=$SOAK/guest-soak.sh
GUEST_SAMPLER=$SOAK/guest-sampler.sh
GUEST_LOAD=$SOAK/guest-desktop-load.sh
ANALYZE=$SOAK/analyze-soak.py
REPORT_ROOT=$PROJECT_ROOT/build/soak

SPACED_VERSION=$(<"$PROJECT_ROOT/VERSION")
ISO_NAME=spaced-linux-$SPACED_VERSION-amd64.iso
SOAK_MINUTES=${SOAK_MINUTES:-60}
# 1 (default): the guest is used like a desktop for the whole soak (Brave with
# the websites, Brutal Chess, Pluma, a terminal, Caja, Eye of MATE, the
# calculator); 0 soaks an idle desktop.
SOAK_DESKTOP_LOAD=${SOAK_DESKTOP_LOAD:-1}
REUSE_DISK=${SOAK_REUSE_DISK:-1}
KEEP_DISK=${SOAK_KEEP_DISK:-0}
FREE_MIN_GB=${SOAK_FREE_MIN_GB:-20}
INSTALL_TIMEOUT=${SOAK_INSTALL_TIMEOUT:-1500}
VNC_PORT=${SOAK_VNC_PORT:-127}
OVMF_CODE=${SOAK_OVMF_CODE:-/usr/share/OVMF/OVMF_CODE_4M.fd}
OVMF_VARS=${SOAK_OVMF_VARS:-/usr/share/OVMF/OVMF_VARS_4M.fd}
GUEST_USER=user
GUEST_PASSWORD=spaced
PRINTER_NAME=soak
RAM_MB=4096
CPUS=4

case "$SOAK_MINUTES" in (''|*[!0-9]*) echo "REFUSED: SOAK_MINUTES must be a number" >&2; exit 2 ;; esac
(( SOAK_MINUTES >= 1 )) || { echo "REFUSED: SOAK_MINUTES must be at least 1" >&2; exit 2; }

for path in "$QMP_TYPE" "$INSTALL_SH" "$SINGLETONS" "$BUDGETS" "$LIFECYCLE" \
            "$SESSION" "$GUEST_SOAK" "$GUEST_SAMPLER" "$GUEST_LOAD" "$WORKLOAD" "$ANALYZE" \
            "$OVMF_CODE" "$OVMF_VARS"; do
    [ -f "$path" ] || { echo "REFUSED: missing rig file: $path" >&2; exit 2; }
done
command -v qemu-system-x86_64 >/dev/null || { echo "REFUSED: no qemu-system-x86_64" >&2; exit 2; }
command -v qemu-img >/dev/null || { echo "REFUSED: no qemu-img" >&2; exit 2; }
command -v xorriso >/dev/null || { echo "REFUSED: no xorriso to build the tools ISO" >&2; exit 2; }
IPPEVE=$(command -v ippeveprinter || true)
[ -n "$IPPEVE" ] || IPPEVE=/usr/sbin/ippeveprinter
[ -x "$IPPEVE" ] || { echo "REFUSED: no ippeveprinter (apt install cups-ipp-utils)" >&2; exit 2; }

# --- the work directory: the qcow2 cache and the live guest -------------------
# The repository's own filesystem is full on the development machine, so the
# multi-gigabyte rig lives outside it unless told otherwise. The first candidate
# with enough free space wins; build/soak/work is the last resort so the gate is
# still reproducible on a machine with room in the repository.
work_candidates=()
[ -n "${SOAK_WORK_DIR:-}" ] && work_candidates+=("$SOAK_WORK_DIR")
work_candidates+=(/media/rhy/data/spaced-soak-gate "$PROJECT_ROOT/build/soak/work")
WORK_DIR=
for candidate in "${work_candidates[@]}"; do
    mkdir -p "$candidate" 2>/dev/null || continue
    available_gb=$(df -BG --output=avail "$candidate" 2>/dev/null | tail -n 1 | tr -dc '0-9')
    if [ -n "$available_gb" ] && (( available_gb >= FREE_MIN_GB )); then
        WORK_DIR=$candidate
        break
    fi
done
[ -n "$WORK_DIR" ] || {
    echo "REFUSED: no work directory with ${FREE_MIN_GB} GB free (tried: ${work_candidates[*]})" >&2
    exit 2
}
mkdir -p "$WORK_DIR/isos" "$WORK_DIR/cache" "$WORK_DIR/spool"
RUN_DIR=$WORK_DIR/run

# --- the release ISO ----------------------------------------------------------
# The built ISO when it exists, the downloaded one next time, and the published
# release asset as the last resort: building an ISO needs sudo, which a release
# check does not always have, and the soak is about the shipped image anyway.
ISO=${SOAK_ISO:-}
if [ -z "$ISO" ]; then
    for candidate in "$PROJECT_ROOT/build/iso/$ISO_NAME" "$WORK_DIR/isos/$ISO_NAME"; do
        [ -f "$candidate" ] && { ISO=$candidate; break; }
    done
fi
if [ -z "$ISO" ]; then
    echo "== no local $ISO_NAME; downloading the published release asset"
    gh release download "v$SPACED_VERSION" --repo crhy/spaced \
        --pattern "$ISO_NAME" --pattern "$ISO_NAME.sha256" --dir "$WORK_DIR/isos" \
        || { echo "REFUSED: could not download v$SPACED_VERSION/$ISO_NAME" >&2; exit 2; }
    ISO=$WORK_DIR/isos/$ISO_NAME
fi
[ -f "$ISO" ] || { echo "REFUSED: no ISO at $ISO" >&2; exit 2; }
ISO_SHA256=$(sha256sum "$ISO" | cut -d' ' -f1)
if [ -f "$ISO.sha256" ]; then
    expected=$(cut -d' ' -f1 "$ISO.sha256")
    [ "$ISO_SHA256" = "$expected" ] || {
        echo "REFUSED: $ISO is not the published image (sha256 $ISO_SHA256, expected $expected)" >&2
        exit 2
    }
    echo "== ISO verified against its published sha256"
fi
# The installed disk belongs to exactly this ISO: a rebuild under the same version
# must be installed again (issue #512). Disks of earlier builds are dropped.
CACHE_DIR=$WORK_DIR/cache/$SPACED_VERSION-${ISO_SHA256:0:16}
for stale in "$WORK_DIR/cache/$SPACED_VERSION" "$WORK_DIR/cache/$SPACED_VERSION"-*; do
    if [ -d "$stale" ] && [ "$stale" != "$CACHE_DIR" ]; then
        rm -rf -- "$stale"
    fi
done
echo "RIG: iso=$ISO sha256=$ISO_SHA256 minutes=$SOAK_MINUTES work=$WORK_DIR"

# --- the live guest and the host printer are torn down on every exit ----------
QEMU_PID=
PRINTER_PID=
# shellcheck disable=SC2317,SC2329  # run by the trap EXIT below
cleanup() {
    local pid
    for pid in "$QEMU_PID" "$PRINTER_PID"; do
        if [ -n "$pid" ]; then
            kill "$pid" 2>/dev/null || true
        fi
    done
    if [ -n "$QEMU_PID" ] && [ "$KEEP_DISK" != 1 ]; then
        rm -f "$RUN_DIR/overlay.qcow2" "$RUN_DIR/vars-run.fd"
    fi
}
trap cleanup EXIT

# --- phase 1: install the ISO once, then cache the pristine image -------------
BASE_QCOV2=$CACHE_DIR/base.qcow2
if [ "$REUSE_DISK" != 1 ] || [ ! -f "$BASE_QCOV2" ]; then
    echo "== installing $ISO_NAME onto a fresh 24 GiB disk (cached at $BASE_QCOV2)"
    rm -rf "$CACHE_DIR.tmp"
    mkdir -p "$CACHE_DIR.tmp"
    TOOLS_ISO=$CACHE_DIR.tmp/tools.iso
    xorriso -as mkisofs -V SPACEDTOOLS -J -r -o "$TOOLS_ISO" "$INSTALL_SH" >/dev/null
    qemu-img create -f qcow2 "$CACHE_DIR.tmp/base.qcow2" 24G >/dev/null
    dd if=/dev/zero of="$CACHE_DIR.tmp/results.raw" bs=1M count=8 status=none
    cp "$OVMF_VARS" "$CACHE_DIR.tmp/vars.fd"
    rm -f "$CACHE_DIR.tmp/qmp.sock" "$CACHE_DIR.tmp/serial.sock"

    qemu-system-x86_64 \
        -machine q35 -enable-kvm -cpu host -smp "$CPUS" -m "$RAM_MB" \
        -drive "if=pflash,format=raw,readonly=on,file=$OVMF_CODE" \
        -drive "if=pflash,format=raw,file=$CACHE_DIR.tmp/vars.fd" \
        -vga none -device "virtio-vga,xres=1280,yres=800" \
        -display none -vnc "127.0.0.1:$((VNC_PORT + 1))" \
        -drive "file=$CACHE_DIR.tmp/base.qcow2,if=virtio,format=qcow2" \
        -drive "file=$CACHE_DIR.tmp/results.raw,if=virtio,format=raw" \
        -rtc base=utc \
        -drive "file=$ISO,media=cdrom,if=ide,index=0" \
        -drive "file=$TOOLS_ISO,media=cdrom,if=ide,index=1" \
        -boot order=d \
        -serial "unix:$CACHE_DIR.tmp/serial.sock,server=on,wait=off" \
        -qmp "unix:$CACHE_DIR.tmp/qmp.sock,server=on,wait=off" \
        > "$CACHE_DIR.tmp/qemu.log" 2>&1 &
    QEMU_PID=$!

    status_of() {
        { dd if="$CACHE_DIR.tmp/results.raw" bs=512 count=1 status=none 2>/dev/null \
              | tr -d '\0' | head -n 1; } || true
    }
    # The footprint rig's terminal recipe, verbatim: open a terminal on the live
    # desktop and type the installer command, falling back to a second terminal.
    # shellcheck disable=SC2016  # the guest-side $d must stay unexpanded on the host
INSTALL_CMD='sudo bash -c '"'"'for d in /dev/sr0 /dev/sr1 /dev/sr2; do mkdir -p /mnt/t && mount -o ro "$d" /mnt/t 2>/dev/null && [ -f /mnt/t/install.sh ] && break; done; bash /mnt/t/install.sh'"'"''
    sleep 100
    started=$SECONDS
    installed=no
    for attempt in 1 2 3 4 5 6; do
        kill -0 "$QEMU_PID" 2>/dev/null || break
        echo "== live desktop: install recipe attempt $attempt"
        python3 "$QMP_TYPE" --qmp "$CACHE_DIR.tmp/qmp.sock" combo ctrl-alt-t || true
        sleep 3
        python3 "$QMP_TYPE" --qmp "$CACHE_DIR.tmp/qmp.sock" type "$INSTALL_CMD" || true
        python3 "$QMP_TYPE" --qmp "$CACHE_DIR.tmp/qmp.sock" key ret || true
        for _ in $(seq 1 9); do
            case "$(status_of)" in status=running*) installed=yes; break ;; esac
            sleep 5
        done
        [ "$installed" = yes ] && break
        python3 "$QMP_TYPE" --qmp "$CACHE_DIR.tmp/qmp.sock" combo alt-f2 || true
        sleep 2
        python3 "$QMP_TYPE" --qmp "$CACHE_DIR.tmp/qmp.sock" type mate-terminal || true
        python3 "$QMP_TYPE" --qmp "$CACHE_DIR.tmp/qmp.sock" key ret || true
        sleep 3
        python3 "$QMP_TYPE" --qmp "$CACHE_DIR.tmp/qmp.sock" type "$INSTALL_CMD" || true
        python3 "$QMP_TYPE" --qmp "$CACHE_DIR.tmp/qmp.sock" key ret || true
        for _ in $(seq 1 9); do
            case "$(status_of)" in status=running*) installed=yes; break ;; esac
            sleep 5
        done
    done
    if [ "$installed" != yes ]; then
        echo "REFUSED: the live desktop never took the install command" >&2
        exit 1
    fi

    deadline=$((SECONDS + INSTALL_TIMEOUT))
    while (( SECONDS < deadline )) && kill -0 "$QEMU_PID" 2>/dev/null; do sleep 10; done
    if kill -0 "$QEMU_PID" 2>/dev/null; then
        kill "$QEMU_PID" 2>/dev/null || true
    fi
    QEMU_PID=
    status=$(status_of)
    { dd if="$CACHE_DIR.tmp/results.raw" bs=64K skip=1 status=none 2>/dev/null \
          | tr -d '\0' | head -c 2000000; } > "$CACHE_DIR.tmp/install.log" || true
    case "$status" in
        status=ok*) echo "== installed $ISO_NAME in $((SECONDS - started))s (log: $CACHE_DIR.tmp/install.log)" ;;
        *) echo "REFUSED: the install ended with: ${status:-<none>} (log: $CACHE_DIR.tmp/install.log)" >&2
           exit 1 ;;
    esac
    rm -rf "$CACHE_DIR"
    mv "$CACHE_DIR.tmp" "$CACHE_DIR"
    rm -f "$CACHE_DIR/results.raw" "$CACHE_DIR/tools.iso" "$CACHE_DIR/serial.sock" \
          "$CACHE_DIR/qmp.sock"
    echo "== cached the pristine installed image at $BASE_QCOV2"
else
    echo "== reusing the cached installed image at $BASE_QCOV2"
fi

# --- phase 2: the soak guest --------------------------------------------------
rm -rf "$RUN_DIR"
mkdir -p "$RUN_DIR" "$WORK_DIR/pulled"
rm -rf "$WORK_DIR/pulled/spaced-soak" "$WORK_DIR/pulled/soak.tar.gz"
qemu-img create -f qcow2 -b "$BASE_QCOV2" -F qcow2 "$RUN_DIR/overlay.qcow2" >/dev/null
cp "$OVMF_VARS" "$RUN_DIR/vars-run.fd"
rm -f "$RUN_DIR/serial.sock" "$RUN_DIR/qemu.log"

# The printer the guest prints into. SLIRP routes 10.0.2.2 to the host's
# loopback, so a printer bound here is reachable from the guest.
PRINTER_PORT=$(python3 -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1",0)); print(s.getsockname()[1]); s.close()')
SPOOL_DIR=$WORK_DIR/spool/$PRINTER_PORT
mkdir -p "$SPOOL_DIR"
"$IPPEVE" -k -d "$SPOOL_DIR" -p "$PRINTER_PORT" -f application/pdf "$PRINTER_NAME" \
    > "$WORK_DIR/print.log" 2>&1 &
PRINTER_PID=$!
for _ in $(seq 20); do
    python3 -c "import socket,sys; s=socket.socket(); s.settimeout(0.5); rc=s.connect_ex(('127.0.0.1',$PRINTER_PORT)); s.close(); sys.exit(0 if rc==0 else 1)" \
        >/dev/null 2>&1 && break
    sleep 0.25
done
kill -0 "$PRINTER_PID" 2>/dev/null || { echo "REFUSED: ippeveprinter exited; see $WORK_DIR/print.log" >&2; exit 1; }
echo "== host printer $PRINTER_NAME listening on 127.0.0.1:$PRINTER_PORT"

qemu-system-x86_64 \
    -machine q35 -enable-kvm -cpu host -smp "$CPUS" -m "$RAM_MB" \
    -drive "if=pflash,format=raw,readonly=on,file=$OVMF_CODE" \
    -drive "if=pflash,format=raw,file=$RUN_DIR/vars-run.fd" \
    -vga none -device "virtio-vga,xres=1280,yres=800" \
    -display none -vnc "127.0.0.1:$VNC_PORT" \
    -drive "file=$RUN_DIR/overlay.qcow2,if=virtio,format=qcow2" \
    -rtc base=utc \
    -netdev "user,id=n0" -device "e1000,netdev=n0" \
    -serial "unix:$RUN_DIR/serial.sock,server=on,wait=off" \
    -boot order=c \
    > "$RUN_DIR/qemu.log" 2>&1 &
QEMU_PID=$!
echo "== soak guest booting (4 GB, ${CPUS} vCPU, VNC :$VNC_PORT)"

# The soak itself, and the pull of everything the guest recorded. serial-session
# powers the guest off when it is done; the soak window plus the prepare and pull
# steps all get generous timeouts because a loaded host slows the guest down. A
# failure here is not the end of the gate: phase 3 still has to leave a
# summary.txt behind, so the verdict is recorded and the run continues.
# The real network: QEMU's NAT lets the guest reach the LAN by address but not
# hear its broadcasts, so the host discovers the real printers and Samba hosts
# (avahi) and hands the list to the guest, which adds the printers as real
# queues and browses the shares read-only (guest-desktop-load.sh). A host with
# no LAN devices hands over an empty list and those checks do not apply.
NETWORK_CONF="$WORK_DIR/real-network.conf"
: > "$NETWORK_CONF"
if command -v avahi-browse >/dev/null 2>&1; then
    timeout 15 avahi-browse -rtp _ipp._tcp 2>/dev/null | awk -F';' '$1=="=" && $3=="IPv4" {
        rp="ipp/print"; if (match($0, /"rp=[^"]*"/)) rp=substr($0, RSTART+4, RLENGTH-5)
        name=$4; gsub(/\\032/, "-", name); gsub(/[^A-Za-z0-9_-]/, "", name)
        print "printer " name " " $8 " " rp }' | sort -u >> "$NETWORK_CONF" || true
    timeout 15 avahi-browse -rtp _smb._tcp 2>/dev/null | awk -F';' '$1=="=" && $3=="IPv4" && $8 !~ /^127\./ {
        print "smb " $8 }' | sort -u >> "$NETWORK_CONF" || true
fi
echo "== real network for the guest: $(grep -c '^printer ' "$NETWORK_CONF") printer(s), $(grep -c '^smb ' "$NETWORK_CONF") Samba host(s)"
sed 's/^/   /' "$NETWORK_CONF"

# The desktop load installs Brave and Brutal Chess in the prepare step.
LOAD_ARGS=()
PREPARE_TIMEOUT=420
if [ "$SOAK_DESKTOP_LOAD" = 1 ]; then
    LOAD_ARGS=(--desktop-load "$GUEST_LOAD" --network-conf "$NETWORK_CONF")
    PREPARE_TIMEOUT=2400
fi
set +e
python3 "$SESSION" \
    --serial "$RUN_DIR/serial.sock" \
    --user "$GUEST_USER" --password "$GUEST_PASSWORD" \
    --script "$GUEST_SOAK" --sampler "$GUEST_SAMPLER" \
    ${LOAD_ARGS[@]+"${LOAD_ARGS[@]}"} \
    --minutes "$SOAK_MINUTES" \
    --printer-host 10.0.2.2 --printer-port "$PRINTER_PORT" --printer-name "$PRINTER_NAME" \
    --boot-timeout 420 --prepare-timeout "$PREPARE_TIMEOUT" \
    --soak-timeout "$(( (SOAK_MINUTES + 20) * 60 ))" --pull-timeout 900 \
    --out "$WORK_DIR/pulled"
session_rc=$?
set -e
[ "$session_rc" -eq 0 ] || echo "== the serial session ended with rc=$session_rc"
if kill -0 "$QEMU_PID" 2>/dev/null; then
    kill "$QEMU_PID" 2>/dev/null || true
    QEMU_PID=
fi

# --- phase 3: the verdict -----------------------------------------------------
STAMP=$(date -u +%Y%m%dT%H%M%SZ)
OUT_DIR=$REPORT_ROOT/${STAMP}-${ISO_SHA256:0:8}
mkdir -p "$OUT_DIR"
if [ -d "$WORK_DIR/pulled/spaced-soak" ]; then
    cp -r "$WORK_DIR/pulled/spaced-soak" "$OUT_DIR/guest"
fi
cp "$WORK_DIR/print.log" "$OUT_DIR/host-printer.log" 2>/dev/null || true
cp "$CACHE_DIR/install.log" "$OUT_DIR/install.log" 2>/dev/null || true
ln -sfn "$OUT_DIR" "$REPORT_ROOT/latest"

WORKLOAD_ARGS=()
[ "$SOAK_DESKTOP_LOAD" = 1 ] && WORKLOAD_ARGS=(--workload "$WORKLOAD")
set +e
python3 "$ANALYZE" \
    --guest "$OUT_DIR/guest" --budgets "$BUDGETS" --singletons "$SINGLETONS" \
    --lifecycle "$LIFECYCLE" --report "$OUT_DIR" --out "$OUT_DIR/summary.txt" \
    --soak-minutes "$SOAK_MINUTES" \
    ${WORKLOAD_ARGS[@]+"${WORKLOAD_ARGS[@]}"}
verdict=$?
set -e
if [ ! -s "$OUT_DIR/summary.txt" ]; then
    # The gate's artefact is the summary; a guest that never answered still has
    # to leave one behind, or the release check has nothing to read.
    verdict=1
    {
        echo "Spaced Linux soak gate"
        echo "requested soak: $SOAK_MINUTES minutes"
        echo ""
        echo "== verdict"
        echo "FAIL: the gate produced no analysis"
        [ "$session_rc" -ne 0 ] && echo "  - the serial session ended with rc=$session_rc"
        [ ! -d "$OUT_DIR/guest" ] && echo "  - the guest returned no records"
    } > "$OUT_DIR/summary.txt"
fi
echo "== soak gate verdict: $(if [ "$verdict" -eq 0 ]; then echo PASS; else echo FAIL; fi); records in $OUT_DIR"
exit "$verdict"