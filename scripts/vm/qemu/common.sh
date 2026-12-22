#!/bin/bash
# shellcheck disable=SC2034  # these defaults are read by the scripts that source this file

PROJECT_ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)
SPACED_VERSION=$(<"$PROJECT_ROOT/VERSION")
VM_DISK=${SPACED_VM_DISK:-$PROJECT_ROOT/build/images/spaced-linux.qcow2}
VM_DISK_SIZE=${SPACED_VM_DISK_SIZE:-25G}
VM_ISO=${SPACED_VM_ISO:-$PROJECT_ROOT/build/iso/spaced-linux-$SPACED_VERSION-amd64.iso}
VM_SSH_PORT=${SPACED_VM_SSH_PORT:-2222}
VM_PID_FILE=${SPACED_VM_PID_FILE:-/tmp/spaced-linux-vm.pid}

require_file() {
    local path=$1 label=$2
    if [ ! -f "$path" ]; then
        echo "$label not found: $path" >&2
        exit 1
    fi
}

ensure_disk() {
    if [ ! -f "$VM_DISK" ]; then
        mkdir -p "$(dirname "$VM_DISK")"
        qemu-img create -f qcow2 "$VM_DISK" "$VM_DISK_SIZE"
    fi
}

build_common_args() {
    # The memory and CPU count stay configurable so the cross-OS benchmark
    # (scripts/vm/bench/run-bench.sh) can give every guest the identical,
    # larger machine the comparison needs without touching this default.
    QEMU_COMMON=(
        -enable-kvm -cpu host -m "${SPACED_QEMU_RAM:-4096}" \
        -smp "${SPACED_QEMU_CPUS:-4}"
        -device "qemu-xhci,id=xhci"
        -device "usb-kbd,bus=xhci.0"
        -device "usb-tablet,bus=xhci.0"
        -nic "user,model=virtio-net-pci,hostfwd=tcp:127.0.0.1:$VM_SSH_PORT-:22"
        # Linux expects the hardware clock in UTC. Using local time leaves the
        # guest several hours behind and breaks signed repository metadata.
        -rtc base=utc
    )
# Use QEMU's built-in standard VGA as the single GPU. Adding an explicit
    # virtio-gpu device on top of the default VGA exposes two DRM cards, which
    # makes the guest's Xorg stall and leaves LightDM on a black screen with a
    # blinking cursor. One stable card boots the desktop.
    QEMU_GTK=(
        -vga std
        -display gtk
    )
}
