#!/bin/bash
# Prove the desktop wallpaper renders at device resolution on a 4K screen
# (Spaced #460). Boots the live ISO at 3840x2160, builds and installs the
# patched Caja in the guest, forces window-scaling-factor 2, sets a
# fine-detail test wallpaper, screenshots the screen, and compares
# bare-wallpaper patches against the full-resolution image and a 1080p round
# trip. The proof passes when the mean patch RMSE against the full-resolution
# image is below 0.02 and better than the round trip; the unpatched desktop
# fails the same check (its wallpaper is drawn at half resolution).
set -euo pipefail

ISO=${1:-}
SSH_PORT=${SPACED_VM_SSH_PORT:-2222}
VNC_DISPLAY=${SPACED_QEMU_VNC_DISPLAY:-99}
ACCEL=${SPACED_QEMU_ACCEL:-kvm}
RAM=${SPACED_QEMU_RAM:-4096}
CPUS=${SPACED_QEMU_CPUS:-2}
BOOT_TIMEOUT=${SPACED_4K_RMSE_BOOT_TIMEOUT:-300}
ROOT_PASSWORD=${SPACED_LIVE_ROOT_PASSWORD:-spaced}
APT_MIRROR=${SPACED_APT_MIRROR:-http://deb.devuan.org/merged}
APT_SUITE=${SPACED_APT_SUITE:-ceres}
APT_COMPONENTS=${SPACED_APT_COMPONENTS:-"main contrib non-free non-free-firmware"}
SCREEN_W=${SPACED_4K_RMSE_WIDTH:-3840}
SCREEN_H=${SPACED_4K_RMSE_HEIGHT:-2160}
SCALE=${SPACED_4K_RMSE_SCALE:-2}
PROJECT_ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
ARTIFACT_DIR=${SPACED_4K_RMSE_ARTIFACT_DIR:-$PROJECT_ROOT/build/test-artifacts/4k-wallpaper-rmse}
CAJA_DOWNLOADS=$PROJECT_ROOT/build/caja/downloads
CAJA_PATCH_DIR=$PROJECT_ROOT/patches/caja
CAJA_VERSION=1.26.4-3+spaced12.26.1

if [ -z "$ISO" ] || [ ! -f "$ISO" ]; then
    echo "Usage: $0 <live ISO>   (ISO not found: ${ISO:-<empty>})" >&2
    exit 1
fi
for value in "$SSH_PORT" "$BOOT_TIMEOUT" "$VNC_DISPLAY" "$RAM" "$CPUS" "$SCREEN_W" "$SCREEN_H" "$SCALE"; do
    [[ "$value" =~ ^[0-9]+$ ]] || { echo "Invalid numeric setting: $value" >&2; exit 2; }
done
for tool in qemu-system-x86_64 sshpass ssh scp python3; do
    command -v "$tool" >/dev/null || { echo "$tool is required for the 4K wallpaper RMSE proof" >&2; exit 1; }
done
python3 -c 'import PIL, numpy' 2>/dev/null || {
    echo "python3 with PIL and numpy is required on the host" >&2; exit 1; }
for file in caja_1.26.4.orig.tar.xz caja_1.26.4-3.dsc; do
    [ -f "$CAJA_DOWNLOADS/$file" ] || {
        echo "Missing $CAJA_DOWNLOADS/$file. Run scripts/iso/build-caja.sh --prepare-only first." >&2
        exit 1; }
done
mapfile -t PATCH_FILES < <(ls "$CAJA_PATCH_DIR"/0*.patch | sort)
[ "${#PATCH_FILES[@]}" -ge 4 ] || {
    echo "Expected at least four Caja patches in $CAJA_PATCH_DIR" >&2; exit 1; }

case "$ACCEL" in
    kvm) QEMU_ACCEL_ARGS=(-enable-kvm -cpu host) ;;
    tcg) QEMU_ACCEL_ARGS=(-accel "tcg,thread=multi" -cpu max) ;;
    *) echo "Unsupported accelerator: $ACCEL" >&2; exit 2 ;;
esac

mkdir -p "$ARTIFACT_DIR"
ARTIFACT_DIR=$(cd "$ARTIFACT_DIR" && pwd)
WALLPAPER="$ARTIFACT_DIR/test-wallpaper.png"
SCREENSHOT="$ARTIFACT_DIR/screen.ppm"
REPORT="$ARTIFACT_DIR/rmse.json"
RUN_DIR=$(mktemp -d "${TMPDIR:-/tmp}/spaced-4k-rmse.XXXXXX")
QMP_SOCKET="$RUN_DIR/qmp.sock"
QEMU_PID=''
GUEST_DIR=/root/caja-4k-rmse

cleanup() {
    # QEMU is our direct child, never a PID obtained from a shared file/port.
    if [ -n "$QEMU_PID" ] && kill -0 "$QEMU_PID" 2>/dev/null; then
        kill "$QEMU_PID" 2>/dev/null || true
        for _ in {1..20}; do kill -0 "$QEMU_PID" 2>/dev/null || break; sleep 0.1; done
        kill -KILL "$QEMU_PID" 2>/dev/null || true
    fi
    [ -z "$QEMU_PID" ] || wait "$QEMU_PID" 2>/dev/null || true
    rm -r -- "$RUN_DIR"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

ssh_opts() {
    # Options shared by ssh and scp. The port is NOT part of these: ssh takes
    # -p and scp takes -P (scp's own -p preserves timestamps), so each caller
    # adds its own port flag.
    printf '%s\n' -o ConnectTimeout=10 -o StrictHostKeyChecking=no \
        -o UserKnownHostsFile="$RUN_DIR/known_hosts" \
        -o ServerAliveInterval=15 -o ServerAliveCountMax=8
}

guest() {
    local -a opts
    mapfile -t opts < <(ssh_opts)
    SSHPASS="$ROOT_PASSWORD" sshpass -e ssh -p "$SSH_PORT" "${opts[@]}" root@127.0.0.1 "$@"
}

guest_script() {
    local -a opts
    mapfile -t opts < <(ssh_opts)
    SSHPASS="$ROOT_PASSWORD" sshpass -e ssh -p "$SSH_PORT" "${opts[@]}" root@127.0.0.1 'bash -s' < "$1"
}

guest_file() {
    local -a opts
    mapfile -t opts < <(ssh_opts)
    SSHPASS="$ROOT_PASSWORD" sshpass -e scp -P "$SSH_PORT" "${opts[@]}" "$1" "root@127.0.0.1:$2"
}

ssh_is_ready() {
    local banner=
    if ! exec 3<>"/dev/tcp/127.0.0.1/$SSH_PORT"; then
        return 1
    fi
    IFS= read -r -t 2 banner <&3 || true
    exec 3<&-
    exec 3>&-
    [[ "$banner" == SSH-* ]]
}

capture_screen() {
    python3 - "$QMP_SOCKET" "$SCREENSHOT" <<'PY'
import json
import socket
import sys
with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
    sock.settimeout(10)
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

echo "Phase 1/6: generating the ${SCREEN_W}x${SCREEN_H} fine-detail test wallpaper"
python3 - "$WALLPAPER" "$SCREEN_W" "$SCREEN_H" <<'PY'
import sys
import numpy as np
from PIL import Image

path, width, height = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
y, x = np.mgrid[0:height, 0:width].astype(np.float64)
rng = np.random.default_rng(460)
image = np.zeros((height, width, 3), dtype=np.float64)
# Smooth base: the 1080p round trip keeps the colors but loses the detail.
image[:, :, 0] = (x / width) * 170 + (y / height) * 50
image[:, :, 1] = (y / height) * 190 + 40
image[:, :, 2] = ((x + y) / (width + height)) * 230
# Fine detail: ~2-4 px features a half-resolution render cannot represent.
detail = np.sin(x / 2.7) * 55 + np.sin(y / 2.3) * 55
image += detail[:, :, None] * 0.5
checker = ((x // 4 + y // 4) % 2) * 70
image[:, :, 1] += checker
image[:, :, 2] += checker * 0.5
image += rng.integers(-6, 7, (height, width, 3))
image = np.clip(image, 0, 255).astype(np.uint8)
Image.fromarray(image, 'RGB').save(path)
print(f"Wallpaper: {path} ({width}x{height})")
PY

echo "Phase 2/6: booting the live ISO at ${SCREEN_W}x${SCREEN_H} ($ACCEL, ${RAM} MiB, $CPUS CPUs)"
rm -f "$SCREENSHOT" "$REPORT"
: > "$ARTIFACT_DIR/guest.log"
qemu-system-x86_64 "${QEMU_ACCEL_ARGS[@]}" -m "$RAM" -smp "$CPUS" \
    -device qemu-xhci,id=xhci \
    -device usb-kbd,bus=xhci.0 -device usb-tablet,bus=xhci.0 \
    -nic "user,model=virtio-net-pci,hostfwd=tcp:127.0.0.1:$SSH_PORT-:22" \
    -rtc base=utc \
    -vga std -global VGA.vgamem_mb=64 \
    -global "VGA.xres=$SCREEN_W" -global "VGA.yres=$SCREEN_H" \
    -display "vnc=127.0.0.1:$VNC_DISPLAY" \
    -serial "file:$ARTIFACT_DIR/qemu-serial.log" \
    -qmp "unix:$QMP_SOCKET,server=on,wait=off" \
    -cdrom "$ISO" -boot order=d > "$ARTIFACT_DIR/qemu.log" 2>&1 &
QEMU_PID=$!

started=$SECONDS
desktop_ready=0
while (( SECONDS - started < BOOT_TIMEOUT )); do
    if ! kill -0 "$QEMU_PID" 2>/dev/null; then
        echo "VM exited early; see $ARTIFACT_DIR/qemu.log" >&2
        exit 1
    fi
    if ssh_is_ready 2>/dev/null && guest "pgrep -u user -x mate-session >/dev/null && pgrep -u user -x compiz >/dev/null" >> "$ARTIFACT_DIR/guest.log" 2>&1; then
        desktop_ready=1
        break
    fi
    echo "Waiting for the live desktop ($((SECONDS - started))s/${BOOT_TIMEOUT}s)"
    sleep 5
done
if [ "$desktop_ready" != 1 ]; then
    echo "Live desktop did not come up within ${BOOT_TIMEOUT}s. Evidence: $ARTIFACT_DIR" >&2
    exit 1
fi
# Let the desktop finish painting and the session settle.
sleep 15
echo "Desktop ready after $((SECONDS - started))s"

echo "Phase 3/6: shipping the test wallpaper and the Caja $CAJA_VERSION source into the guest"
guest "mkdir -p $GUEST_DIR/src $GUEST_DIR/patches" >> "$ARTIFACT_DIR/guest.log" 2>&1
guest_file "$WALLPAPER" "$GUEST_DIR/test-wallpaper.png" >> "$ARTIFACT_DIR/guest.log" 2>&1
guest_file "$CAJA_DOWNLOADS/caja_1.26.4.orig.tar.xz" "$GUEST_DIR/src/" >> "$ARTIFACT_DIR/guest.log" 2>&1
guest_file "$CAJA_DOWNLOADS/caja_1.26.4-3.debian.tar.xz" "$GUEST_DIR/src/" >> "$ARTIFACT_DIR/guest.log" 2>&1
guest_file "$CAJA_DOWNLOADS/caja_1.26.4-3.dsc" "$GUEST_DIR/src/" >> "$ARTIFACT_DIR/guest.log" 2>&1
for patch_file in "${PATCH_FILES[@]}"; do
    guest_file "$patch_file" "$GUEST_DIR/patches/" >> "$ARTIFACT_DIR/guest.log" 2>&1
done
guest "mv -f $GUEST_DIR/test-wallpaper.png /home/user/test-wallpaper.png && chown user:user /home/user/test-wallpaper.png && ls -l /home/user/test-wallpaper.png" >> "$ARTIFACT_DIR/guest.log" 2>&1

echo "Phase 4/6: building Caja $CAJA_VERSION in the guest (this takes several minutes)"
cat > "$RUN_DIR/build-guest.sh" <<GUEST_EOF
set -euo pipefail
export DEB_BUILD_OPTIONS="parallel=$CPUS"
GUEST_DIR='$GUEST_DIR'
CAJA_VERSION='$CAJA_VERSION'
APT_OPTS="-o Acquire::http::Timeout=60 -o Acquire::Retries=2"

# Network APT sources (the live image may ship none or cdrom-only ones).
# A cdrom source that cannot be mounted makes apt-get update fail, so the
# cdrom lines are commented out before the network sources are added.
sed -i 's/^deb cdrom/# deb cdrom/' /etc/apt/sources.list /etc/apt/sources.list.d/*.list 2>/dev/null || true
if ! grep -rq '^deb http' /etc/apt/sources.list /etc/apt/sources.list.d/ 2>/dev/null; then
    printf 'deb %s %s %s\n' "$APT_MIRROR" "$APT_SUITE" "$APT_COMPONENTS" > /etc/apt/sources.list
fi
if ! grep -rq '^deb-src http' /etc/apt/sources.list /etc/apt/sources.list.d/ 2>/dev/null; then
    printf 'deb-src %s %s %s\n' "$APT_MIRROR" "$APT_SUITE" "$APT_COMPONENTS" >> /etc/apt/sources.list
fi
apt-get \$APT_OPTS update
apt-get \$APT_OPTS install -y --no-install-recommends build-essential dpkg-dev patch quilt xz-utils
apt-get \$APT_OPTS build-dep -y caja

cd "\$GUEST_DIR/src"
dpkg-source --no-check -x caja_1.26.4-3.dsc
cd caja-1.26.4
for p in "\$GUEST_DIR"/patches/0*.patch; do
    echo "Applying \$p"
    patch -p1 -N < "\$p"
done
cat > /tmp/changelog-new <<CHANGELOG_EOF
caja (\$CAJA_VERSION) unstable; urgency=medium

  * Render the desktop wallpaper at device resolution on scaled screens
    (Spaced #460).

 -- Spaced Linux Developers <dev@spacedlinux.com>  Sat, 12 Dec 2026 00:00:00 +0000

CHANGELOG_EOF
cat debian/changelog >> /tmp/changelog-new
mv /tmp/changelog-new debian/changelog
dpkg-buildpackage -us -uc -b
cd "\$GUEST_DIR/src"
dpkg -i caja_"\$CAJA_VERSION"_amd64.deb caja-common_"\$CAJA_VERSION"_all.deb \\
    libcaja-extension1_"\$CAJA_VERSION"_amd64.deb gir1.2-caja-2.0_"\$CAJA_VERSION"_amd64.deb
dpkg -l caja caja-common libcaja-extension1 | tail -n +6
GUEST_EOF
if ! guest_script "$RUN_DIR/build-guest.sh" >> "$ARTIFACT_DIR/guest.log" 2>&1; then
    echo "Caja build failed in the guest. Evidence: $ARTIFACT_DIR/guest.log" >&2
    exit 1
fi
echo "Caja $CAJA_VERSION installed in the guest after $((SECONDS - started))s"

echo "Phase 5/6: forcing scale $SCALE, setting the test wallpaper, restarting Caja"
cat > "$RUN_DIR/configure-guest.sh" <<CONFIG_EOF
set -euo pipefail
SCALE='$SCALE'
USER_HOME=/home/user
MATE_PID=\$(pgrep -u user -x mate-session | head -1)
[ -n "\$MATE_PID" ] || { echo "mate-session is not running" >&2; exit 1; }
# KEY=value lines from the session environment; su does not drop the root
# environment, so the guest command runs under env -i with an explicit set.
SESSION_ENV=\$(tr '\\0' '\\n' < /proc/\$MATE_PID/environ | grep -E '^(DISPLAY|XAUTHORITY|DBUS_SESSION_BUS_ADDRESS|XDG_RUNTIME_DIR)=')
env_value() {
    printf '%s\n' "\$SESSION_ENV" | awk -v key="\$1" 'index(\$0, key "=") == 1 {sub("^[^=]*=", ""); print; exit}'
}
run_as_user() {
    local display xauthority dbus runtime env_args
    display=\$(env_value DISPLAY)
    xauthority=\$(env_value XAUTHORITY)
    dbus=\$(env_value DBUS_SESSION_BUS_ADDRESS)
    runtime=\$(env_value XDG_RUNTIME_DIR)
    [ -n "\$display" ] || { echo "no DISPLAY in the mate-session environment" >&2; exit 1; }
    [ -n "\$xauthority" ] || xauthority=\$USER_HOME/.Xauthority
    env_args="HOME=\$USER_HOME PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin DISPLAY='\$display' XAUTHORITY='\$xauthority' DBUS_SESSION_BUS_ADDRESS='\$dbus'"
    if [ -n "\$runtime" ]; then
        env_args="\$env_args XDG_RUNTIME_DIR='\$runtime'"
    fi
    su user -c "env -i \$env_args \$1"
}
current=\$(run_as_user "gsettings get org.mate.interface window-scaling-factor")
echo "window-scaling-factor before: \$current"
if [ "\$current" != "\$SCALE" ]; then
    run_as_user "gsettings set org.mate.interface window-scaling-factor \$SCALE"
fi
# MATE stores the wallpaper as a plain path under picture-filename.
run_as_user "gsettings set org.mate.background picture-filename '\$USER_HOME/test-wallpaper.png'"
run_as_user "gsettings set org.mate.background picture-options 'zoom'"
run_as_user "gsettings set org.mate.background picture-opacity 100"
# show-desktop-icons exists in current MATE schemas; tolerate its absence so
# the proof does not hinge on the schema version.
run_as_user "gsettings set org.mate.background show-desktop-icons true" ||
    echo "show-desktop-icons key not present; caja desktop icons are on by default"
pkill -u user -x caja || true
sleep 4
if pgrep -u user -x caja >/dev/null; then
    echo "caja survived SIGTERM; sending SIGKILL"
    pkill -9 -u user -x caja || true
    sleep 2
fi
# Start the desktop; --force-desktop manages it regardless of the preference
# and the (minimal) su environment.
run_as_user "setsid caja --force-desktop >/dev/null 2>&1 &"
sleep 8
echo "window-scaling-factor after: \$(run_as_user "gsettings get org.mate.interface window-scaling-factor")"
echo "picture-filename: \$(run_as_user "gsettings get org.mate.background picture-filename")"
pgrep -u user -x caja >/dev/null && echo "caja running" || { echo "caja not running" >&2; exit 1; }
CONFIG_EOF
if ! guest_script "$RUN_DIR/configure-guest.sh" >> "$ARTIFACT_DIR/guest.log" 2>&1; then
    echo "Guest configuration failed. Evidence: $ARTIFACT_DIR/guest.log" >&2
    exit 1
fi
tail -6 "$ARTIFACT_DIR/guest.log"
# Give compiz and the desktop window time to paint the new wallpaper.
sleep 10

echo "Phase 6/6: screenshot and RMSE"
capture_screen
python3 - "$SCREENSHOT" "$WALLPAPER" "$REPORT" "$SCREEN_W" "$SCREEN_H" <<'PY'
import json
import sys
import numpy as np
from PIL import Image

screenshot_path, wallpaper_path, report_path = sys.argv[1], sys.argv[2], sys.argv[3]
width, height = int(sys.argv[4]), int(sys.argv[5])

shot = Image.open(screenshot_path).convert('RGB')
original = Image.open(wallpaper_path).convert('RGB')
if shot.size != (width, height):
    raise SystemExit(f'Screenshot is {shot.size}, expected {(width, height)}')
if original.size != (width, height):
    raise SystemExit(f'Wallpaper is {original.size}, expected {(width, height)}')
round_trip = original.resize((width // 2, height // 2), Image.LANCZOS) \
                      .resize((width, height), Image.LANCZOS)

# Bare-wallpaper patches: right of the desktop icon grid, above the panel.
patch = 256
if (width, height) == (3840, 2160):
    positions = [(2560, 200), (3200, 600), (2600, 1100), (3300, 1300), (2800, 1700)]
else:
    positions = [(int(width * fx), int(height * fy)) for fx, fy in
                 ((0.66, 0.09), (0.83, 0.28), (0.68, 0.51), (0.86, 0.60), (0.73, 0.79))]

def rmse(reference, box):
    x, y = box
    a = np.asarray(shot.crop((x, y, x + patch, y + patch)), dtype=np.float64)
    b = np.asarray(reference.crop((x, y, x + patch, y + patch)), dtype=np.float64)
    return float(np.sqrt(((a - b) ** 2).mean()) / 255.0)

per_patch_full = [rmse(original, p) for p in positions]
per_patch_round = [rmse(round_trip, p) for p in positions]
mean_full = sum(per_patch_full) / len(per_patch_full)
mean_round = sum(per_patch_round) / len(per_patch_round)
passed = mean_full < 0.02 and mean_full < mean_round

report = {
    'screenshot': screenshot_path,
    'wallpaper': wallpaper_path,
    'screen': [width, height],
    'patch': patch,
    'positions': positions,
    'rmse_per_patch_full_resolution': per_patch_full,
    'rmse_per_patch_1080p_round_trip': per_patch_round,
    'rmse_mean_full_resolution': mean_full,
    'rmse_mean_1080p_round_trip': mean_round,
    'threshold': 0.02,
    'passed': passed,
}
with open(report_path, 'w') as handle:
    json.dump(report, handle, indent=2)
    handle.write('\n')
print(f"RMSE vs full-resolution image: {mean_full:.4f} (per patch: "
      + ', '.join(f'{v:.4f}' for v in per_patch_full) + ')')
print(f"RMSE vs 1080p round trip:      {mean_round:.4f}")
print(f"{'PASS' if passed else 'FAIL'}: mean full-resolution RMSE "
      f"{'<' if passed else '>='} 0.02 and better than the round trip")
sys.exit(0 if passed else 1)
PY

echo "Proof complete: $REPORT"
echo "Artifacts: $ARTIFACT_DIR"