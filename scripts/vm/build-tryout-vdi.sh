#!/bin/bash
# build-tryout-vdi.sh — build the download-and-try VirtualBox disk image.
#
# Boots the release ISO headless in QEMU (KVM, BIOS, -boot order=d), drives
# Calamares unattended through "Erase disk" with the demo user spaced/spaced
# (shared driver helpers: scripts/vm/qemu/install-drive.sh), then prepares the
# installed system for a first boot on somebody else's machine:
#   * installs and enables openssh-server in the target (the release removes
#     it from installed systems),
#   * forces a password change for the demo user (chage -d 0),
#   * adds a sysvinit first-boot script that regenerates the machine identity
#     and the ssh host keys and then removes itself,
#   * empties /etc/machine-id and /var/lib/dbus/machine-id, deletes
#     /etc/ssh/ssh_host_*, runs apt clean and zero-fills the free space so the
#     disk image compacts.
# The disk is then converted to a dynamic VDI and xz-compressed into the work
# directory next to its sha256.
#
# The disk is attached with detect-zeroes=unmap: the zero-fill writes are
# recognised as zeros and unmap their clusters, so the qcow2 stays small
# (verified with qemu-io on QEMU 11.1.3).
#
# Usage: build-tryout-vdi.sh ISO
#
# Environment: SPACED_VDI_WORK (work and artifact directory, default
# /media/rhy/data/spaced-vdi), SPACED_VDI_MIN_FREE_GB (free-space guard for
# that directory's filesystem, default 16), SPACED_VDI_SSH_PORT (default
# 2234), SPACED_VDI_USER / SPACED_VDI_PASSWORD (demo account, default
# spaced/spaced), SPACED_VDI_WALK_TRIES (installer walk retries, default 3)
# and the usual SPACED_ISO_BOOT_TIMEOUT, SPACED_DESKTOP_TIMEOUT,
# SPACED_INSTALL_TIMEOUT, SPACED_VM_POLL, SPACED_QEMU_RAM, SPACED_QEMU_CPUS,
# SPACED_QEMU_VNC_DISPLAY, SPACED_GUI_SCALE and SPACED_LIVE_ROOT_PASSWORD.
#
# Exit codes: 0 = image built, 1 = the installation failed, 2 = could not run.
# Artifacts: $SPACED_VDI_WORK/spaced-linux-<version>-amd64.vdi{,.xz,.xz.sha256}
set -euo pipefail

usage() {
    cat >&2 <<'USAGE'
Usage: build-tryout-vdi.sh ISO

Boot the live ISO headless in QEMU (KVM, BIOS, -boot order=d) with a fresh 20G
virtio disk, drive Calamares over the VM screen (QMP screenshots, tesseract
OCR, xdotool over SSH) through "Erase disk" with the demo user, prepare the
installed system for a first tryout boot, convert the disk to a dynamic VDI
and xz-compress it into the work directory with a sha256.
USAGE
}

ISO=${1:-}
if [ -z "$ISO" ]; then
    usage
    exit 2
fi
if [ ! -f "$ISO" ]; then
    echo "ISO not found: $ISO" >&2
    exit 2
fi

SCRIPT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
WORK=${SPACED_VDI_WORK:-/media/rhy/data/spaced-vdi}
MIN_FREE_GB=${SPACED_VDI_MIN_FREE_GB:-16}
SSH_PORT=${SPACED_VDI_SSH_PORT:-2234}
VNC_DISPLAY=${SPACED_QEMU_VNC_DISPLAY:-44}
RAM=${SPACED_QEMU_RAM:-4096}
CPUS=${SPACED_QEMU_CPUS:-4}
ROOT_PASSWORD=${SPACED_LIVE_ROOT_PASSWORD:-spaced}
BOOT_TIMEOUT=${SPACED_ISO_BOOT_TIMEOUT:-300}
DESKTOP_TIMEOUT=${SPACED_DESKTOP_TIMEOUT:-180}
INSTALL_TIMEOUT=${SPACED_INSTALL_TIMEOUT:-2400}
POLL=${SPACED_VM_POLL:-5}
GUI_SCALE=${SPACED_GUI_SCALE:-2}
DISK_SIZE=${SPACED_VDI_DISK_SIZE:-20G}
WALK_TRIES=${SPACED_VDI_WALK_TRIES:-3}
DEMO_USER=${SPACED_VDI_USER:-spaced}
DEMO_PASSWORD=${SPACED_VDI_PASSWORD:-spaced}
ISO_NAME=${ISO##*/}
ISO_NAME=${ISO_NAME%.iso}
OUT=${SPACED_VDI_OUT:-$WORK}

for value in "$SSH_PORT" "$VNC_DISPLAY" "$RAM" "$CPUS" "$BOOT_TIMEOUT" \
             "$DESKTOP_TIMEOUT" "$INSTALL_TIMEOUT" "$POLL" "$GUI_SCALE" \
             "$WALK_TRIES" "$MIN_FREE_GB"; do
    [[ "$value" =~ ^[0-9]+$ ]] || { echo "Invalid numeric setting: $value" >&2; exit 2; }
done

# The ISO must be the verified release image: its checksum ships next to it.
if [ ! -f "$ISO.sha256" ]; then
    echo "Checksum file not found: $ISO.sha256" >&2
    exit 2
fi
if ! ( cd "$(dirname "$ISO")" && sha256sum -c --quiet "$(basename "$ISO").sha256" ); then
    echo "ISO checksum does not match $ISO.sha256" >&2
    exit 2
fi
echo "ISO checksum OK: $ISO"

# Free-space guard for the work directory's filesystem. The build needs the
# qcow2 and the converted VDI on disk at the same time; 16 GiB is the task's
# number, overridable because the 2026-12-06 disk had 14 GiB free (measured
# with df --output=avail -B1G) and the conversion peak is ~12 GiB.
mkdir -p "$WORK"
WORK_PARENT=$(cd "$WORK/.." && pwd)
AVAIL_GB=$(df --output=avail -B1G "$WORK_PARENT" | tail -1 | tr -d ' ')
if ! [[ "$AVAIL_GB" =~ ^[0-9]+$ ]] || [ "$AVAIL_GB" -lt "$MIN_FREE_GB" ]; then
    echo "Need at least ${MIN_FREE_GB} GiB free on $WORK_PARENT (have ${AVAIL_GB:-unknown} GiB); refusing to start. Set SPACED_VDI_MIN_FREE_GB to override." >&2
    exit 2
fi
echo "Free space on $WORK_PARENT: ${AVAIL_GB} GiB (minimum ${MIN_FREE_GB} GiB)"

if [ ! -e /dev/kvm ]; then
    echo "This test needs KVM (/dev/kvm): a full Calamares install must run at real speed" >&2
    exit 2
fi
# A leftover VM from an earlier run would answer on the SSH port and this test
# would drive the wrong machine.
if ( exec 3<>"/dev/tcp/127.0.0.1/$SSH_PORT" ) 2>/dev/null; then
    exec 3<&-
    exec 3>&-
    echo "Something already listens on 127.0.0.1:$SSH_PORT; stop that VM first" >&2
    exit 2
fi

mkdir -p "$OUT/pages" "$OUT/screens"
OUT=$(cd "$OUT" && pwd)
PAGES="$OUT/pages"
DISK="$OUT/disk.qcow2"
QMP_SOCKET="$OUT/qmp.sock"
VDI="$OUT/$ISO_NAME.vdi"
rm -f "$OUT/qemu.log" "$OUT/qemu-serial.log" "$OUT/qemu-img.log" "$OUT/session.log" \
    "$OUT/session-failed.log" "$OUT/verify.txt" \
    "$PAGES"/* "$OUT/screens"/* "$DISK" "$VDI" "$VDI.xz" "$VDI.xz.sha256"

export SPACED_VM_SSH_PORT="$SSH_PORT"
export SPACED_VM_QMP_SOCKET="$QMP_SOCKET"
export SPACED_LIVE_ROOT_PASSWORD="$ROOT_PASSWORD"
export SPACED_GUI_DIR="$OUT/screens"
export SPACED_GUI_SCALE="$GUI_SCALE"

QEMU_PID=''

# shellcheck disable=SC1091  # gui.sh and install-drive.sh are sourced at runtime
. "$SCRIPT_DIR/qemu/gui.sh"
# shellcheck disable=SC1091  # install-drive.sh is sourced at runtime; it is checked on its own
. "$SCRIPT_DIR/qemu/install-drive.sh"

require_tools "the tryout image build" qemu-system-x86_64 qemu-img sshpass ssh python3 tesseract xz sha256sum split

trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

echo "Building the tryout image from $ISO ($RAM MiB, $CPUS CPUs, KVM/BIOS, SSH 127.0.0.1:$SSH_PORT)"
echo "Demo account: $DEMO_USER / $DEMO_PASSWORD, password change forced at first login"
echo "Artifacts: $OUT"
if ! qemu-img create -f qcow2 "$DISK" "$DISK_SIZE" > "$OUT/qemu-img.log" 2>&1; then
    echo "Could not create $DISK; see $OUT/qemu-img.log" >&2
    exit 2
fi
qemu-system-x86_64 -enable-kvm -cpu host -m "$RAM" -smp "$CPUS" \
    -device qemu-xhci,id=xhci \
    -device usb-kbd,bus=xhci.0 -device usb-tablet,bus=xhci.0 \
    -nic "user,model=virtio-net-pci,hostfwd=tcp:127.0.0.1:$SSH_PORT-:22" \
    -rtc base=utc -vga std -global VGA.vgamem_mb=64 \
    -display none -vnc "127.0.0.1:$VNC_DISPLAY" \
    -serial "file:$OUT/qemu-serial.log" \
    -qmp "unix:$QMP_SOCKET,server=on,wait=off" \
    -drive "if=virtio,file=$DISK,detect-zeroes=unmap" \
    -cdrom "$ISO" -boot order=d > "$OUT/qemu.log" 2>&1 &
QEMU_PID=$!
echo "QEMU PID $QEMU_PID (log: $OUT/qemu.log)"

if ! wait_for_ssh "$BOOT_TIMEOUT"; then
    echo "The live ISO never offered SSH on port $SSH_PORT within ${BOOT_TIMEOUT}s; see $OUT/qemu.log" >&2
    exit 2
fi
echo "Live ISO is up after ${SECONDS}s"

DESKTOP_READY=no
started=$SECONDS
while (( SECONDS - started < DESKTOP_TIMEOUT )); do
    if guest_ssh 'pgrep -x mate-panel >/dev/null && pgrep -x compiz >/dev/null' >/dev/null 2>&1; then
        DESKTOP_READY=yes
        break
    fi
    echo "Waiting for the live desktop ($((SECONDS - started))s/${DESKTOP_TIMEOUT}s)"
    sleep "$POLL"
done
if [ "$DESKTOP_READY" != yes ]; then
    echo "The live desktop did not start within ${DESKTOP_TIMEOUT}s" >&2
    exit 2
fi
echo "Live desktop is up after $((SECONDS - started))s"
# The install takes many minutes; a blank or DPMS-blanked screen would blind the OCR.
gui_x xset s off -dpms >/dev/null 2>&1 || true
echo "Screen geometry: $(gui_x xdotool getdisplaygeometry 2>/dev/null || echo unknown)"

walked=no
for attempt in $(seq 1 "$WALK_TRIES"); do
    echo "Installer walk attempt $attempt of $WALK_TRIES"
    start_installer
    if walk_tryout; then
        walked=yes
        break
    fi
    echo "Walk attempt $attempt failed; restarting the installer"
    stop_installer
done
if [ "$walked" != yes ]; then
    echo "The installer could not be driven to the summary page after $WALK_TRIES attempts" >&2
    exit 2
fi

if ! start_installation; then
    exit 2
fi

if ! wait_for_install; then
    if [ "$INSTALL_RESULT" = failed ]; then
        echo "Calamares reported a failed installation; see $OUT/session-failed.log" >&2
    fi
    if [ "$INSTALL_RESULT" = timeout ]; then
        echo "The installer did not finish within ${INSTALL_TIMEOUT}s" >&2
        exit 2
    fi
    exit 1
fi

echo "Copying the Calamares session log"
save_session_log "$OUT/session.log" full

# ---------------------------------------------------------------------------
# Prepare the installed system for a first boot on somebody else's machine.
# Everything happens in the live session: mount the installed root, chroot
# into it, and leave it ready for its very first boot anywhere.
# ---------------------------------------------------------------------------
echo "Preparing the installed system (openssh-server, demo account, first-boot script)"
if ! guest_ssh 'bash -s' "$DEMO_USER" <<'PREP'
set -eu
demo_user=$1
ROOTDEV=
for part in /dev/vda1 /dev/vda2 /dev/vda3 /dev/vda5; do
    [ -b "$part" ] || continue
    [ "$(blkid -s TYPE -o value "$part" 2>/dev/null || true)" = ext4 ] || continue
    mkdir -p /mnt/tryout
    mount -o ro "$part" /mnt/tryout 2>/dev/null || continue
    if [ -f /mnt/tryout/etc/os-release ] && [ -d /mnt/tryout/etc/init.d ]; then
        ROOTDEV=$part
        umount /mnt/tryout
        break
    fi
    umount /mnt/tryout
done
if [ -z "$ROOTDEV" ]; then
    echo "PREP: could not find the installed root partition" >&2
    exit 1
fi
echo "PREP: installed root is $ROOTDEV"
mount "$ROOTDEV" /mnt/tryout
mount -t proc proc /mnt/tryout/proc
mount --rbind /dev /mnt/tryout/dev
mount --rbind /sys /mnt/tryout/sys

# The installed /etc/resolv.conf comes from the live skeleton and is empty;
# give the chroot a resolver that works on the guest's network.
if grep -qs '^nameserver' /etc/resolv.conf; then
    cp /etc/resolv.conf /mnt/tryout/etc/resolv.conf
fi
grep -qs '^nameserver' /mnt/tryout/etc/resolv.conf || printf 'nameserver 10.0.2.3\n' > /mnt/tryout/etc/resolv.conf

# The release removes openssh-server from installed systems; the tryout image
# needs it so the demo account can be reached over SSH.
chroot /mnt/tryout /bin/bash -s "$demo_user" <<'CHROOT'
set -eu
demo=$1
export DEBIAN_FRONTEND=noninteractive
apt-get update
apt-get install -y --no-install-recommends openssh-server
update-rc.d ssh defaults
chage -d 0 "$demo"
apt-get clean
CHROOT

# The first-boot script: sysvinit, run once from rcS before sshd starts. It
# gives this copy of the image its own machine identity and ssh host keys,
# then removes itself so no later boot ever runs it again.
cat > /mnt/tryout/etc/init.d/spaced-tryout-first-boot <<'INITSCRIPT'
#!/bin/sh
### BEGIN INIT INFO
# Provides:          spaced-tryout-first-boot
# Required-Start:    $local_fs
# Required-Stop:
# Default-Start:     S
# Default-Stop:
# Short-Description: One-time preparation of the tryout disk image
### END INIT INFO
case "${1:-}" in
    start)
        mount -o remount,rw / 2>/dev/null || true
        mkdir -p /var/lib/dbus /etc/ssh
        id=$(dbus-uuidgen 2>/dev/null || tr -d '-' 2>/dev/null </proc/sys/kernel/random/uuid || hostname 2>/dev/null | md5sum | cut -c1-32)
        printf '%s' "$id" >/var/lib/dbus/machine-id
        printf '%s' "$id" >/etc/machine-id
        rm -f /etc/ssh/ssh_host_*
        ssh-keygen -q -A
        rm -f /etc/rc?.d/*spaced-tryout-first-boot
        rm -f /etc/init.d/spaced-tryout-first-boot
        ;;
esac
exit 0
INITSCRIPT
chmod 0755 /mnt/tryout/etc/init.d/spaced-tryout-first-boot
chroot /mnt/tryout update-rc.d spaced-tryout-first-boot defaults

# Every downloaded copy must boot with its own identity: empty the machine-id
# files and drop the ssh host keys the installer's openssh-server reinstall
# just created; the first-boot script regenerates them on the first boot.
rm -f /mnt/tryout/etc/machine-id /mnt/tryout/var/lib/dbus/machine-id
: > /mnt/tryout/etc/machine-id
: > /mnt/tryout/var/lib/dbus/machine-id
rm -f /mnt/tryout/etc/ssh/ssh_host_*

# Zero-fill the free space so the disk image compacts. The disk is attached
# with detect-zeroes=unmap, so these writes unmap their clusters and the qcow2
# stays the size of the real data. dd ends with ENOSPC when the disk is full.
echo "PREP: zero-filling the free space"
dd if=/dev/zero of=/mnt/tryout/tryout-zero-fill bs=1M status=none || true
rm -f /mnt/tryout/tryout-zero-fill
sync
umount --recursive /mnt/tryout
echo "PREP: done"
PREP
then
    echo "The installed system could not be prepared; see the output above" >&2
    exit 2
fi

echo "Powering off the guest"
guest_ssh 'poweroff' >/dev/null 2>&1 || true
for _ in $(seq 1 60); do kill -0 "$QEMU_PID" 2>/dev/null || break; sleep 1; done
cleanup; QEMU_PID=''; rm -f "$QMP_SOCKET"

# The qcow2 was only a staging area; the VDI is the artifact. Freeing it here
# keeps the peak disk use of this build to qcow2 + VDI during the conversion.
echo "Converting to $VDI"
if ! qemu-img convert -f qcow2 -O vdi "$DISK" "$VDI"; then
    rm -f "$VDI"
    echo "The conversion failed; see the qemu-img output above (disk full?)" >&2
    exit 2
fi
rm -f "$DISK"

echo "Compressing to $VDI.xz"
xz -T0 -9 -k "$VDI"
sha256sum "$VDI.xz" > "$VDI.xz.sha256"

# GitHub release assets are capped at 2 GiB per file: split an oversized
# archive so it can be uploaded in parts and re-joined with cat.
XZ_SIZE=$(stat -c %s "$VDI.xz")
if [ "$XZ_SIZE" -gt 2147483648 ]; then
    echo "The .xz is larger than the 2 GiB release-asset limit; splitting it into 1900M parts"
    split -b 1900M "$VDI.xz" "$VDI.xz.part-"
fi

echo "Artifacts in $OUT:"
ls -l "$VDI" "$VDI.xz" "$VDI.xz.sha256" "$VDI.xz.part-"* 2>/dev/null || true
echo "Sizes: VDI=$(du -h "$VDI" | cut -f1) xz=$(du -h "$VDI.xz" | cut -f1)"
echo "RESULT: PASS tryout image built"
exit 0