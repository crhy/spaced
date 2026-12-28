#!/bin/bash
# Unattended Spaced Linux installation for the footprint benchmark rig (issue
# #487). This runs inside the LIVE session of the tagged ISO, as root, from the
# tools ISO built by scripts/vm/footprint/run-footprint.sh. It replays the
# Calamares exec sequence of overlays/etc/calamares/settings.conf step for
# step against /dev/vda so the measured footprint is the installed system a
# person gets, not a hand-rolled approximation:
#
#   partition (GPT: 300 MiB EFI + ext4 root, no swap - the image's Calamares
#   partition.conf), mount, unpackfs (the whole squashfs, per unpackfs.conf),
#   machine-id, fstab, remove the live account, create the benchmark account,
#   bootloader, the packages module's removals, the postinstall and cleanup
#   hooks verbatim, then a final initramfs pass.
#
# Two additions the real GUI installer does not make, both recorded in
# footprint.json: a serial getty (the measurement console, the way ErdOS's own
# rig samples) and LightDM autologin for the benchmark account (the unattended
# equivalent of signing in).
#
# Progress and the full log are mirrored to /dev/vdb (a raw results disk the
# host reads back): a fixed-width status line in the first 512 bytes, the log
# from 64 KiB on. The run ends with a poweroff either way; the host tells
# success from failure by the status line and the installed system itself.
set -euo pipefail

DISK=${SB2_DISK:-/dev/vda}
RESULTS=${SB2_RESULTS:-/dev/vdb}
TARGET=/mnt/target
LOG=/var/log/spaced-footprint-install.log
USER_NAME=user
USER_PASSWORD=spaced
DONE=0
STRAY=0

disk_size=$(blockdev --getsize64 "$DISK")
if (( disk_size < 25769803776 - 1048576 || disk_size > 25769803776 + 1048576 )); then
    echo "refusing to partition $DISK: size $disk_size is not the rig's 24 GiB" >&2
    exit 1
fi
if [ ! -b "$RESULTS" ]; then
    echo "no results disk at $RESULTS" >&2
    exit 1
fi

LIVE_MEDIUM=''
for candidate in /run/live/medium /lib/live/mount/medium; do
    if [ -f "$candidate/live/filesystem.squashfs" ]; then
        LIVE_MEDIUM=$candidate
        break
    fi
done
if [ -z "$LIVE_MEDIUM" ]; then
    echo "the live medium is not mounted; boot the ISO, not a disk" >&2
    exit 1
fi

write_status() {
    # Fixed width so a later status can never leave part of an earlier one.
    printf '%-64s' "status=$1" | dd of="$RESULTS" bs=1 count=64 conv=notrunc \
        status=none 2>/dev/null || true
}

finish() {
    local rc=$?
    trap - EXIT
    if [ "$STRAY" = 1 ]; then
        exit "$rc"
    fi
    sync
    if [ "$DONE" = 1 ]; then
        write_status ok
    else
        write_status "fail rc=$rc"
    fi
    head -c 7500000 "$LOG" 2>/dev/null \
        | dd of="$RESULTS" bs=64K seek=1 conv=notrunc status=none 2>/dev/null || true
    sync
    if [ -n "${WATCHDOG:-}" ]; then
        kill "$WATCHDOG" 2>/dev/null || true
    fi
    umount -R "$TARGET" 2>/dev/null || true
    echo "== sb2 install finished (done=$DONE rc=$rc); powering off"
    sync
    /sbin/poweroff 2>/dev/null || /sbin/poweroff -f 2>/dev/null \
        || /sbin/shutdown -P now 2>/dev/null \
        || echo o > /proc/sysrq-trigger 2>/dev/null || true
    exit "$rc"
}
trap finish EXIT

# The desktop recipe may type the install command more than once (a second
# terminal can open before the first one's install is noticed). A stray copy
# must exit without repartitioning, overwriting the status, umounting or
# powering the guest off under the install that holds the lock.
exec 9>/run/sb2-install.lock
if ! flock -n 9; then
    echo "== another sb2 install is running; ignoring this copy"
    STRAY=1
    exit 0
fi

# A hung install must not hold the runner forever; the host reads status=timeout.
( sleep 2700; write_status timeout; sync; /sbin/poweroff -f 2>/dev/null || true ) &
WATCHDOG=$!

exec > >(tee -a "$LOG") 2>&1
echo "== sb2 footprint install starting on $DISK from $LIVE_MEDIUM"
write_status running

# --- partition + mount (Calamares: partition, mount) -------------------------
# The image's Calamares partition.conf: 300 MiB EFI at /boot/efi, ext4 root
# over the rest, no swap (initialSwapChoice: none), GPT because the rig is UEFI.
wipefs -a "$DISK" >/dev/null 2>&1 || true
sfdisk "$DISK" <<'EOF'
label: gpt
start=2048, size=614400, type=C12A7328-F81F-11D2-BA4B-00A0C93EC93B
start=616448, type=0FC63DAF-8483-4772-8E79-3D69D8477DE4
EOF
partprobe "$DISK" 2>/dev/null || sleep 3
EFI_PART="${DISK}1"
ROOT_PART="${DISK}2"
mkfs.fat -F32 -n EFI "$EFI_PART" >/dev/null
# virtio disks report as non-rotational, and Calamares then adds discard to the
# ext4 mount options (fstab.conf: ssdExtraMountOptions). Mirror that decision.
ROOT_MOUNT_OPTIONS=defaults,noatime
rotational_file="/sys/block/$(basename "$DISK")/queue/rotational"
if [ "$(cat "$rotational_file" 2>/dev/null || echo 0)" = 0 ]; then
    ROOT_MOUNT_OPTIONS=$ROOT_MOUNT_OPTIONS,discard
fi
mkfs.ext4 -F -L rootfs "$ROOT_PART" >/dev/null

mkdir -p "$TARGET"
mount "$ROOT_PART" "$TARGET"
# The root mount hides the boot/efi directory made on the live rootfs, so the
# EFI mount point is created on the mounted target, as Calamares' mount module
# effectively does for a fresh unpack.
mkdir -p "$TARGET/boot/efi"
mount "$EFI_PART" "$TARGET/boot/efi"

# The mount module's extraMounts, so chrooted tools behave like the installer.
# Calamares' mount module creates each mount point on the target before mounting
# it; a fresh ext4 root has none of them yet.
mkdir -p "$TARGET/proc" "$TARGET/sys" "$TARGET/dev" "$TARGET/run"
mount -t proc proc "$TARGET/proc"
mount -t sysfs sys "$TARGET/sys"
mount --rbind /dev "$TARGET/dev"
mount --make-rslave "$TARGET/dev"
mount -t tmpfs tmpfs "$TARGET/run"
mkdir -p "$TARGET/run/udev"
mount --rbind /run/udev "$TARGET/run/udev" 2>/dev/null || true
if [ -d /sys/firmware/efi ]; then
    mount -t efivarfs efivarfs "$TARGET/sys/firmware/efi/efivars"
fi

# --- unpackfs (the whole squashfs; unpackfs.conf has no exclusions) ---------
echo "== unpackfs $LIVE_MEDIUM/live/filesystem.squashfs"
unsquashfs -f -d "$TARGET" "$LIVE_MEDIUM/live/filesystem.squashfs" >/dev/null

chroot_target() {
    chroot "$TARGET" /bin/bash -c "$1"
}

# --- machineid hook ----------------------------------------------------------
chroot_target 'mkdir -p /var/lib/dbus
rm -f /var/lib/dbus/machine-id /etc/machine-id
dbus-uuidgen --ensure=/var/lib/dbus/machine-id
ln -s /var/lib/dbus/machine-id /etc/machine-id'

# --- fstab module: UUID entries; options per fstab.conf ----------------------
EFI_UUID=$(blkid -s UUID -o value "$EFI_PART")
ROOT_UUID=$(blkid -s UUID -o value "$ROOT_PART")
cat > "$TARGET/etc/fstab" <<EOF
UUID=$EFI_UUID	/boot/efi	vfat	defaults,noatime	0	1
UUID=$ROOT_UUID	/	ext4	$ROOT_MOUNT_OPTIONS	0	1
EOF

# The locale, keyboard, networkcfg and hwclock modules have no GUI here: the
# image's own UTC/Etc settings stay exactly as the ISO ships them, and the rig
# has no network adapter for networkcfg to configure.

# --- remove-live-user hook, then the users module ----------------------------
# shellcheck disable=SC2016  # the script runs in the chroot, where $(stat) is the target's
chroot_target 'if id user >/dev/null 2>&1; then
    if [ "$(stat -c %d /)" = "$(stat -c %d /home)" ]; then userdel -r user; else userdel user; fi
fi
if getent group user >/dev/null 2>&1; then groupdel user; fi'

# The benchmark account stands in for whatever name a person would type into
# the installer: uid 1000 from /etc/skel, the users group plus the default
# groups that exist on the target (users.conf; must_exist:false ones skipped).
USER_GROUPS=$(for group in cdrom floppy sudo audio dip video plugdev; do
    if chroot_target "getent group $group >/dev/null"; then
        printf '%s,' "$group" || true
    fi
done)
USER_GROUPS=${USER_GROUPS%,}
if [ -n "$USER_GROUPS" ]; then
    chroot_target "useradd -m -u 1000 -g users -G '$USER_GROUPS' -s /bin/bash $USER_NAME"
else
    chroot_target "useradd -m -u 1000 -g users -s /bin/bash $USER_NAME"
fi
chroot_target "echo '$USER_NAME:$USER_PASSWORD' | chpasswd"

# --- displaymanager: the image already enables lightdm (rc2.d/S05lightdm) ---
# --- bootloader (grubcfg inherits the image's /etc/default/grub) ------------
# The image's Calamares bootloader module is the Python one: the bootloader id
# is branding's "Spaced Linux" run through its " /()" -> "_-__" sanitizer
# (Spaced_Linux), the x86_64-efi binary names are grubx64.efi/bootx64.efi, and
# installEFIFallback: true copies the binary to the removable-media fallback
# path (its main.py: run_grub_install + install_grub).
chroot_target "/usr/sbin/grub-install --target=x86_64-efi --efi-directory=/boot/efi \
    --bootloader-id=Spaced_Linux --force"
mkdir -p "$TARGET/boot/efi/EFI/boot"
cp "$TARGET/boot/efi/EFI/Spaced_Linux/grubx64.efi" "$TARGET/boot/efi/EFI/boot/bootx64.efi"

# --- packages module: the lean installed system's removals ------------------
chroot_target "DEBIAN_FRONTEND=noninteractive apt-get remove -y \
    live-boot live-config live-config-sysvinit openssh-server \
    calamares calamares-settings-debian squashfs-tools \
    gddrescue exfatprogs smartmontools testdisk photorec gparted"

# --- firmware prune hook (verbatim) -------------------------------------------
chroot_target '/usr/lib/spaced-linux/spaced-firmware-prune || true'

# --- postinstall hook (verbatim) ---------------------------------------------
chroot_target 'find /etc/skel -type d -exec chmod 0755 {} +
find /etc/skel -type f -exec chmod u+rw,go+r {} +
/usr/lib/spaced-linux/spaced-remove-lvm2 || true
update-rc.d spaced-peers defaults
update-rc.d chrony defaults || true
update-rc.d chrony enable || true
/usr/local/sbin/spaced-finalize-timezone
/usr/lib/spaced-linux/spaced-home-traverse
/usr/lib/spaced-linux/spaced-testpage-select || true
update-initramfs -c -k all || true
update-grub || true'

# --- cleanup hook (verbatim) --------------------------------------------------
chroot_target 'rm -f /etc/sudoers.d/spaced-live /etc/polkit-1/rules.d/49-spaced-live-gparted.rules /etc/lightdm/lightdm.conf.d/50-spaced.conf /etc/ssh/sshd_config.d/10-spaced.conf
rm -f /etc/modprobe.d/spaced-live-nvidia.conf
rm -f /etc/ssh/ssh_host_*
rm -f /etc/xdg/autostart/spaced-live-session.desktop
rm -f /etc/skel/Desktop/install-spaced-linux.desktop /home/*/Desktop/install-spaced-linux.desktop
rm -f /home/*/Desktop/'"'"'Live session passwords.txt'"'"'
rm -f /usr/share/spaced-themes/cairo-dock/launchers/04-install.desktop /etc/skel/.config/cairo-dock/current_theme/launchers/04-install.desktop /home/*/.config/cairo-dock/current_theme/launchers/04-install.desktop /home/*/.config/cairo-dock-*/current_theme/launchers/04-install.desktop
rm -f /usr/local/bin/install-spaced-linux
rm -f /usr/local/bin/spaced-reboot-after-install
install -d -m 0755 /var/lib/spaced-linux/first-boot-snapshot && touch /var/lib/spaced-linux/first-boot-snapshot/pending
test ! -x /usr/bin/calamares
passwd -l root
sed -i '"'"'/^S0:.*ttyS0/d'"'"' /etc/inittab 2>/dev/null || true
update-rc.d ssh disable 2>/dev/null || true'

# --- initramfs module ---------------------------------------------------------
chroot_target "update-initramfs -u -k all"

# --- benchmark-rig additions (recorded deviations) ---------------------------
# The measurement console: ErdOS's own rig samples over a serial console.
if ! grep -q '^S0:23:respawn:/sbin/getty -L ttyS0' "$TARGET/etc/inittab"; then
    echo 'S0:23:respawn:/sbin/getty -L ttyS0 115200 vt100' >> "$TARGET/etc/inittab"
fi
# The sampler ships with the tools ISO and is installed like any other part of
# the rig, so the installed system can be re-measured by hand from any console.
if [ -f /mnt/t/measure-footprint.sh ]; then
    install -m 0755 /mnt/t/measure-footprint.sh "$TARGET/usr/local/sbin/measure-footprint.sh"
fi
# The unattended equivalent of signing in: LightDM autologin for the account.
cat > "$TARGET/etc/lightdm/lightdm.conf.d/70-spaced-footprint.conf" <<'EOF'
[Seat:*]
autologin-user=user
autologin-user-timeout=0
EOF

DONE=1
echo "== sb2 footprint install complete"