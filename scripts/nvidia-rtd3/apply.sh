#!/bin/bash
# Apply NVIDIA's Linux 7.3 runtime D3 fix (open-gpu-kernel-modules #1512, in
# driver 620.85.02) to the installed 620.70.10 source and rebuild it with DKMS.
#   sudo bash apply.sh          apply
#   sudo bash apply.sh --undo   put the original driver back
set -Eeuo pipefail
export PATH=/usr/sbin:/usr/bin:/sbin:/bin LC_ALL=C

VERSION=620.70.10
KERNEL=$(uname -r)
SOURCE=/usr/src/nvidia-$VERSION
PATCH=$(cd "$(dirname "$0")" && pwd)/rtd3-linux-7.3.patch
SAVED=/var/backups/spaced-rtd3
OPTION=/etc/modprobe.d/zz-nvidia-rtd3.conf
MODULE=/lib/modules/$KERNEL/updates/dkms/nvidia.ko.xz
MARK='no usable PCI sysfs config file'
FILES=(kernel-open/nvidia/nv-pci.c kernel-open/nvidia/nvidia.Kbuild)

[ "$(id -u)" = 0 ] || { echo "run this with sudo" >&2; exit 1; }
[ -d "$SOURCE" ] || { echo "NVIDIA $VERSION is not installed; nothing done" >&2; exit 1; }

rebuild() {
    dkms build "nvidia/$VERSION" -k "$KERNEL" --force &&
    dkms install "nvidia/$VERSION" -k "$KERNEL" --force
}
patched() { xz -dc "$MODULE" | grep -ac "$MARK" || true; }
restore_source() {
    local f
    for f in "${FILES[@]}"; do cp -p "$SAVED/$(basename "$f")" "$SOURCE/$f"; done
}

if [ "${1:-}" = --undo ]; then
    [ -d "$SAVED" ] || { echo "nothing to undo" >&2; exit 1; }
    restore_source
    rebuild
    [ "$(patched)" = 0 ] || { echo "FAILED: the patched module is still installed" >&2; exit 1; }
    update-initramfs -u -k "$KERNEL"
    echo "DONE: original driver restored. Reboot to use it."
    exit 0
fi

grep -q "$MARK" "$SOURCE/${FILES[0]}" && { echo "already patched; nothing done"; exit 0; }
patch --dry-run -F0 -p1 -d "$SOURCE" < "$PATCH" > /dev/null ||
    { echo "the patch does not fit this driver source; nothing done" >&2; exit 1; }
install -d -m 700 "$SAVED"
for f in "${FILES[@]}"; do cp -p "$SOURCE/$f" "$SAVED/"; done

failed() {
    trap - ERR
    echo "FAILED. Putting the original driver back..." >&2
    if restore_source && rebuild && [ "$(patched)" = 0 ] && update-initramfs -u -k "$KERNEL"; then
        echo "The original driver is back. Nothing has changed." >&2
    else
        echo "The original driver could NOT be rebuilt. Do not reboot; show Claude this output." >&2
    fi
    exit 1
}
trap failed ERR

patch -F0 -p1 -d "$SOURCE" < "$PATCH"
rebuild
[ "$(patched)" != 0 ] || { echo "the installed module is not the patched one" >&2; failed; }
# The fixed driver enables runtime D3 by itself on this laptop; an explicit
# 0x02 would stop it from allowing the card to sleep.
rm -f "$OPTION"
update-initramfs -u -k "$KERNEL"
trap - ERR
echo "DONE: the patched driver is installed. Reboot to use it."
