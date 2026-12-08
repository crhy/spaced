#!/bin/bash
# Spaced issue #449 part 2 release gate: a kernel update that fails to boot must
# come back on the previous kernel by itself, with no keypress, and tell the user
# once on the desktop.
#
# This gate boots the candidate ISO headless in QEMU, installs it to a fresh
# virtio disk by driving the real Calamares installer over the VM screen (QMP
# screenshots + tesseract OCR + xdotool over SSH, scripts/vm/qemu/gui.sh), then
# reboots into the installed system and proves the boot fallback:
#
#   Scenario B (a normal update stays on the new kernel): the delivered kernel
#     postinst hook arms a one-shot trial of the running kernel's own GRUB entry
#     (documented substitution: uname -r cannot be faked on a copied vmlinuz, so
#     the trial is the current kernel). After the reboot the machine is on that
#     kernel, spaced-boot-ok made it the permanent default, and no notice flag
#     was left.
#
#   Scenario A (a failed update falls back): a deliberately broken kernel entry
#     is created (the current kernel copied to a new version with its initramfs
#     corrupted) and armed with the same hook. The trial boot never comes up; on
#     the next start GRUB uses the saved previous-good entry with no keypress,
#     the machine is back on the previous kernel, and spaced-boot-ok leaves the
#     one-shot desktop notice.
#
# The install drives the real installer because the repository has no scripted
# (unattended) install path. Root SSH on the installed system relies on the root
# password carried over from the live image (SPACED_LIVE_ROOT_PASSWORD).
#
# Exit codes: 0 = PASS, 1 = regression, 2 = could not run.
# Artifacts: build/vm-tests/boot-fallback/<iso-name>/
set -euo pipefail

usage() {
    cat >&2 <<'USAGE'
Usage: boot-fallback-gate.sh ISO

Boot the candidate ISO headless, install it to a fresh virtio disk by driving
Calamares over the VM screen (OCR), reboot into the installed system, and prove
the #449 boot fallback: a deliberately broken kernel update falls back to the
previous kernel with no keypress and leaves the one-shot desktop notice, while a
normal (successful) trial stays on the new kernel with no notice.

Requires KVM, qemu-system-x86_64, qemu-img, sshpass, ssh and tesseract.
Exit codes: 0 = PASS, 1 = regression, 2 = could not run.
Artifacts: build/vm-tests/boot-fallback/<iso-name>/
USAGE
}

ISO=${1:-}
if [ -z "$ISO" ]; then usage; exit 2; fi
if [ ! -f "$ISO" ]; then echo "ISO not found: $ISO" >&2; exit 2; fi
ISO=$(cd "$(dirname "$ISO")" && pwd)/${ISO##*/}

SCRIPT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
PROJECT_ROOT=$(cd "$SCRIPT_DIR/../../.." && pwd)
SSH_PORT=${SPACED_VM_SSH_PORT:-2232}
VNC_DISPLAY=${SPACED_QEMU_VNC_DISPLAY:-46}
RAM=${SPACED_QEMU_RAM:-4096}
CPUS=${SPACED_QEMU_CPUS:-4}
ROOT_PASSWORD=${SPACED_LIVE_ROOT_PASSWORD:-spaced}
BOOT_TIMEOUT=${SPACED_ISO_BOOT_TIMEOUT:-300}
DESKTOP_TIMEOUT=${SPACED_DESKTOP_TIMEOUT:-180}
INSTALL_TIMEOUT=${SPACED_INSTALL_TIMEOUT:-2400}
SCENARIO_BOOT_TIMEOUT=${SPACED_BOOT_FALLBACK_TIMEOUT:-240}
POLL=${SPACED_VM_POLL:-5}
GUI_SCALE=${SPACED_GUI_SCALE:-2}
DISK_SIZE=${SPACED_BOOT_FALLBACK_DISK_SIZE:-20G}
WALK_TRIES=${SPACED_BOOT_FALLBACK_WALK_TRIES:-3}
BROKEN_KERNEL=${SPACED_BOOT_FALLBACK_BROKEN_KERNEL:-6.99.0-spaced-broken}
STATE_DIR=/var/lib/spaced-linux/boot-fallback
ISO_NAME=${ISO##*/}
ISO_NAME=${ISO_NAME%.iso}
OUT=${SPACED_BOOT_FALLBACK_DIR:-$PROJECT_ROOT/build/vm-tests/boot-fallback/$ISO_NAME}

for value in "$SSH_PORT" "$VNC_DISPLAY" "$RAM" "$CPUS" "$BOOT_TIMEOUT" \
             "$DESKTOP_TIMEOUT" "$INSTALL_TIMEOUT" "$SCENARIO_BOOT_TIMEOUT" \
             "$POLL" "$GUI_SCALE" "$WALK_TRIES"; do
    [[ "$value" =~ ^[0-9]+$ ]] || { echo "Invalid numeric VM setting: $value" >&2; exit 2; }
done
for tool in qemu-system-x86_64 qemu-img sshpass ssh tesseract; do
    command -v "$tool" >/dev/null || { echo "$tool is required for the boot fallback gate" >&2; exit 2; }
done
if [ ! -e /dev/kvm ]; then
    echo "This gate needs KVM (/dev/kvm): a full Calamares install must run at real speed" >&2
    exit 2
fi

mkdir -p "$OUT/pages" "$OUT/screens"
OUT=$(cd "$OUT" && pwd)
PAGES="$OUT/pages"
DISK="$OUT/disk.qcow2"
QMP_SOCKET="$OUT/qmp.sock"
rm -f "$OUT"/*.log "$DISK" "$QMP_SOCKET" "$PAGES"/* "$OUT/screens"/* 2>/dev/null || true

export SPACED_VM_SSH_PORT="$SSH_PORT"
export SPACED_VM_QMP_SOCKET="$QMP_SOCKET"
export SPACED_LIVE_ROOT_PASSWORD="$ROOT_PASSWORD"
export SPACED_GUI_DIR="$OUT/screens"
export SPACED_GUI_SCALE="$GUI_SCALE"

# shellcheck disable=SC1091  # gui.sh is sourced at runtime; it is checked on its own
. "$SCRIPT_DIR/gui.sh"

QEMU_PID=''
kill_vm() {
    if [ -n "$QEMU_PID" ] && kill -0 "$QEMU_PID" 2>/dev/null; then
        kill "$QEMU_PID" 2>/dev/null || true
        for _ in {1..20}; do kill -0 "$QEMU_PID" 2>/dev/null || break; sleep 0.2; done
        kill -KILL "$QEMU_PID" 2>/dev/null || true
    fi
    [ -z "$QEMU_PID" ] || wait "$QEMU_PID" 2>/dev/null || true
    QEMU_PID=''
}
cleanup() { kill_vm; }
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

guest_ssh() {
    SSHPASS="$ROOT_PASSWORD" sshpass -e ssh -p "$SSH_PORT" \
        -o ConnectTimeout=10 -o StrictHostKeyChecking=no \
        -o UserKnownHostsFile=/dev/null root@127.0.0.1 "$@"
}

ssh_is_ready() {
    local banner=
    if ! exec 3<>"/dev/tcp/127.0.0.1/$SSH_PORT" 2>/dev/null; then
        return 1
    fi
    IFS= read -r -t 2 banner <&3 || true
    exec 3<&-
    exec 3>&-
    [[ "$banner" == SSH-* ]]
}

wait_for_ssh() {
    local timeout=$1 started=$SECONDS
    while (( SECONDS - started < timeout )); do
        if ssh_is_ready && guest_ssh 'printf ok' >/dev/null 2>&1; then
            return 0
        fi
        if [ -n "$QEMU_PID" ] && ! kill -0 "$QEMU_PID" 2>/dev/null; then
            return 1
        fi
        sleep "$POLL"
    done
    return 1
}

# Wait for a reboot to complete: SSH answers again with a different boot id.
wait_for_reboot() {
    local old_boot=$1 timeout=$2 started=$SECONDS
    while (( SECONDS - started < timeout )); do
        if ssh_is_ready; then
            local new_boot
            new_boot=$(guest_ssh 'cat /proc/sys/kernel/random/boot_id' 2>/dev/null || true)
            if [ -n "$new_boot" ] && [ "$new_boot" != "$old_boot" ]; then
                # spaced-boot-ok runs late in boot (start 99); give it a moment.
                sleep 5
                return 0
            fi
        fi
        if [ -n "$QEMU_PID" ] && ! kill -0 "$QEMU_PID" 2>/dev/null; then
            return 1
        fi
        sleep "$POLL"
    done
    return 1
}

start_live() {
    qemu-system-x86_64 -enable-kvm -cpu host -m "$RAM" -smp "$CPUS" \
        -device qemu-xhci,id=xhci \
        -device usb-kbd,bus=xhci.0 -device usb-tablet,bus=xhci.0 \
        -nic "user,model=virtio-net-pci,hostfwd=tcp:127.0.0.1:$SSH_PORT-:22" \
        -rtc base=utc -vga std -global VGA.vgamem_mb=64 \
        -display none -vnc "127.0.0.1:$VNC_DISPLAY" \
        -serial "file:$OUT/qemu-live-serial.log" \
        -qmp "unix:$QMP_SOCKET,server=on,wait=off" \
        -drive "if=virtio,file=$DISK" \
        -cdrom "$ISO" -boot order=d > "$OUT/qemu-live.log" 2>&1 &
    QEMU_PID=$!
}

# Boot the installed disk only (no CD), so the installed system's GRUB runs.
start_disk() {
    qemu-system-x86_64 -enable-kvm -cpu host -m "$RAM" -smp "$CPUS" \
        -device qemu-xhci,id=xhci \
        -device usb-kbd,bus=xhci.0 -device usb-tablet,bus=xhci.0 \
        -nic "user,model=virtio-net-pci,hostfwd=tcp:127.0.0.1:$SSH_PORT-:22" \
        -rtc base=utc -vga std -global VGA.vgamem_mb=64 \
        -display none \
        -serial "file:$OUT/qemu-disk-serial.log" \
        -drive "if=virtio,file=$DISK" -boot order=c > "$OUT/qemu-disk.log" 2>&1 &
    QEMU_PID=$!
}

# ---------------------------------------------------------------------------
# OCR install helpers (the proven walk from install-reuse-home.sh, minus the
# home-reuse check box this gate does not need).
# ---------------------------------------------------------------------------
page_capture() {
    local name=$1 png="$PAGES/$1.png" text
    gui_shot "$png" >/dev/null 2>&1 || true
    text=$(tesseract "$png" - --psm 11 2>/dev/null || true)
    printf '%s\n' "$text" > "$PAGES/$name.txt"
}

click_next() {
    if gui_click "Next" 2>/dev/null; then
        return 0
    fi
    gui_key alt+n
}

installer_alive() {
    guest_ssh 'pgrep -x calamares >/dev/null'
}

start_installer() {
    guest_ssh "su - user -c 'DISPLAY=:0 XAUTHORITY=/home/user/.Xauthority setsid /usr/local/bin/install-spaced-linux >/dev/null 2>&1 &'" || true
}

stop_installer() {
    guest_ssh 'for p in $(pgrep -x calamares); do kill "$p" 2>/dev/null; done; sleep 2;
               for p in $(pgrep -x calamares); do kill -KILL "$p" 2>/dev/null; done' || true
    sleep 2
}

# A minimal fake previous root on /dev/vda1 so the installer offers "Replace a
# partition" (Calamares needs something to replace). One partition, no /home.
prepare_old_root() {
    guest_ssh 'bash -s' <<'PREP'
set -e
umount --recursive /dev/vda1 2>/dev/null || true
wipefs -a /dev/vda >/dev/null 2>&1 || true
parted -s /dev/vda mklabel msdos
parted -s /dev/vda mkpart primary ext4 1MiB 100%
partprobe /dev/vda >/dev/null 2>&1 || true
udevadm settle >/dev/null 2>&1 || true
mkfs.ext4 -F -L oldroot /dev/vda1 >/dev/null
mkdir -p /mnt/oldroot/etc /mnt/oldroot/lib64
cp /etc/os-release /mnt/oldroot/etc/os-release
sed -i 's/^NAME=.*/NAME="Old Linux"/; s/^PRETTY_NAME=.*/PRETTY_NAME="Old Linux"/' \
    /mnt/oldroot/etc/os-release
cp /lib64/ld-linux-x86-64.so.2 /mnt/oldroot/lib64/ 2>/dev/null || true
printf 'UUID=%s / ext4 defaults 0 1\n' "$(blkid -s UUID -o value /dev/vda1)" \
    > /mnt/oldroot/etc/fstab
sync
umount /mnt/oldroot
PREP
}

walk_to_summary() {
    if ! gui_wait "Welcome" 180; then
        page_capture welcome-timeout
        echo "The installer welcome page never appeared"
        return 1
    fi
    page_capture 1-welcome
    click_next
    page_capture 2-locale
    click_next
    page_capture 3-keyboard
    click_next

    if ! gui_wait "Replace a partition" 60; then
        page_capture 4-partition-no-replace
        echo "The partition page does not offer 'Replace a partition'"
        return 1
    fi
    gui_click "Replace a partition"
    sleep 2
    local selected=no label
    for label in oldroot "/dev/vda1" ext4; do
        if gui_click "$label" 2>/dev/null; then
            selected=yes
            echo "Selected the previous root partition by clicking '$label'"
            break
        fi
    done
    if [ "$selected" != yes ]; then
        page_capture 4-partition-noselection
        echo "Could not select the previous root partition"
        return 1
    fi
    sleep 2
    if ! installer_alive; then
        page_capture 4-partition-crashed
        echo "Calamares died after selecting the partition"
        return 1
    fi
    page_capture 5-partition-selected

    click_next
    if ! gui_wait "your name" 60; then
        page_capture 7-users-missing
        echo "The users page did not appear"
        return 1
    fi
    page_capture 7-users
    local name_xy name_x name_y
    name_xy=$(gui_find "your name") || { echo "No full name field found"; return 1; }
    read -r name_x name_y <<< "$name_xy"
    gui_click_xy "$name_x" "$((name_y + 30))"
    sleep 1
    gui_type "Test User"
    gui_key Tab
    gui_key ctrl+a; gui_type "tester"
    gui_key Tab
    gui_key ctrl+a; gui_type "spacedtest"
    gui_key Tab
    gui_type "spacedtest1"
    gui_key Tab
    gui_type "spacedtest1"
    sleep 1
    page_capture 8-users-filled

    click_next
    if ! gui_wait "mount point" 60 && ! gui_wait "boot loader" 60; then
        page_capture 9-summary-missing
        echo "The summary page did not appear"
        return 1
    fi
    page_capture 9-summary
    return 0
}

run_install() {
    gui_x xset s off -dpms >/dev/null 2>&1 || true
    local walked=no attempt
    for attempt in $(seq 1 "$WALK_TRIES"); do
        echo "Installer walk attempt $attempt of $WALK_TRIES"
        start_installer
        if walk_to_summary; then
            walked=yes
            break
        fi
        echo "Walk attempt $attempt failed; restarting the installer"
        stop_installer
    done
    if [ "$walked" != yes ]; then
        echo "The installer could not be driven to the summary page" >&2
        return 2
    fi

    echo "Starting the installation (Alt+I)"
    gui_key alt+i
    sleep 3
    page_capture 10-after-install-key
    if gui_find "Start installing" >/dev/null 2>&1; then
        echo "Confirming the install dialog"
        gui_click "Start installing"
    elif gui_find "Cancel Installation" >/dev/null 2>&1; then
        echo "A cancel dialog is in the way" >&2
        return 2
    fi

    local finished=no failed=no started=$SECONDS
    while (( SECONDS - started < INSTALL_TIMEOUT )); do
        if ! installer_alive; then
            echo "Calamares is no longer running $((SECONDS - started))s into the installation" >&2
            page_capture 11-installer-gone
            return 1
        fi
        if gui_find "All done" >/dev/null 2>&1; then
            finished=yes
            break
        fi
        if gui_find "Installation Failed" >/dev/null 2>&1; then
            failed=yes
            break
        fi
        if ! gui_find "Toggle log" >/dev/null 2>&1 && gui_find "Restart" >/dev/null 2>&1; then
            finished=yes
            break
        fi
        echo "Installing ($((SECONDS - started))s/${INSTALL_TIMEOUT}s)"
        sleep 15
    done
    page_capture 11-finished
    if [ "$failed" = yes ]; then
        echo "Calamares reported a failed installation" >&2
        return 1
    fi
    if [ "$finished" != yes ]; then
        echo "The installer did not finish within ${INSTALL_TIMEOUT}s" >&2
        return 2
    fi
    return 0
}

# ---------------------------------------------------------------------------
# Boot-fallback helpers (run on the installed system over SSH).
# ---------------------------------------------------------------------------

# Full GRUB entry path (submenu>entry when the entry sits in a submenu) for one
# kernel version, read from the grub.cfg actually on disk.
grub_entry_for() {
    local ver=$1
    guest_ssh "bash -s" -- "$ver" <<'GENT'
set -e
ver=$1
id=$(grep -o -- "gnulinux-${ver}-advanced-[A-Za-z0-9._-]*" /boot/grub/grub.cfg | head -1)
[ -n "$id" ] || { echo "no GRUB entry for $ver" >&2; exit 1; }
boot_device_id=${id#"gnulinux-${ver}-advanced-"}
submenu="gnulinux-advanced-${boot_device_id}"
if grep -qF -- "$submenu" /boot/grub/grub.cfg; then
    printf '%s>%s\n' "$submenu" "$id"
else
    printf '%s\n' "$id"
fi
GENT
}

saved_entry() {
    guest_ssh 'grub-editenv list' | sed -n 's/^saved_entry=//p' | head -1
}

next_entry() {
    guest_ssh 'grub-editenv list' | sed -n 's/^next_entry=//p' | head -1
}

# Arm a one-shot trial of <version> through the delivered kernel postinst hook,
# then assert the trial and the saved previous-good default were recorded.
arm_trial() {
    local version=$1 expected_prev=$2
    guest_ssh "DEB_MAINT_PARAMS=configure /etc/kernel/postinst.d/zz-spaced-boot-once '$version'"
    local ne se
    ne=$(next_entry)
    se=$(saved_entry)
    if [ "$ne" != "$version" ] && [ "${ne##*>}" != "$version" ]; then
        echo "arm: next_entry '$ne' does not name the trial kernel '$version'" >&2
        return 1
    fi
    if [ "$se" != "$expected_prev" ]; then
        echo "arm: saved_entry '$se' is not the previous-good entry '$expected_prev'" >&2
        return 1
    fi
    if ! guest_ssh "test -f $STATE_DIR/pending"; then
        echo "arm: no pending trial was recorded" >&2
        return 1
    fi
    return 0
}

# Scenario B: a successful trial stays on the (new) kernel, no notice.
run_scenario_b() {
    echo "Scenario B: a normal update stays on the new kernel"
    local k0 entry0
    k0=$(guest_ssh 'uname -r')
    entry0=$(grub_entry_for "$k0")
    echo "  running kernel $k0 (entry $entry0)"
    # Documented substitution: the trial is the running kernel's own entry,
    # because uname -r cannot be faked on a copied vmlinuz.
    arm_trial "$k0" "$entry0" || return 1

    local old_boot
    old_boot=$(guest_ssh 'cat /proc/sys/kernel/random/boot_id')
    guest_ssh 'reboot' >/dev/null 2>&1 || true
    if ! wait_for_reboot "$old_boot" "$SCENARIO_BOOT_TIMEOUT"; then
        echo "B: the installed system did not come back after the trial reboot" >&2
        return 1
    fi

    local rk se
    rk=$(guest_ssh 'uname -r')
    se=$(saved_entry)
    if [ "$rk" != "$k0" ]; then
        echo "B: booted kernel '$rk', expected '$k0'" >&2
        return 1
    fi
    if [ "$se" != "$entry0" ]; then
        echo "B: saved_entry '$se' is not the confirmed entry '$entry0'" >&2
        return 1
    fi
    if guest_ssh "test -f $STATE_DIR/pending"; then
        echo "B: the pending trial was not cleared" >&2
        return 1
    fi
    if guest_ssh "test -f $STATE_DIR/notice"; then
        echo "B: a notice flag was left after a successful boot" >&2
        return 1
    fi
    echo "PASS: B confirmed $k0 as the permanent default, no notice"
    return 0
}

# Scenario A: a broken trial falls back to the previous kernel, notice left.
run_scenario_a() {
    echo "Scenario A: a failed update falls back to the previous kernel"
    local k0 entry0 entry_kb
    k0=$(guest_ssh 'uname -r')
    entry0=$(grub_entry_for "$k0")
    echo "  running kernel $k0 (entry $entry0)"

    # A deliberately broken kernel: copy the current kernel to a new version and
    # corrupt the copy's initramfs so the trial boot never comes up.
    guest_ssh "bash -s" -- "$k0" "$BROKEN_KERNEL" <<'BREAK'
set -e
k0=$1; kb=$2
cp "/boot/vmlinuz-$k0" "/boot/vmlinuz-$kb"
cp "/boot/initrd.img-$k0" "/boot/initrd.img-$kb"
printf 'spaced-boot-fallback-gate-corrupted\n' > "/boot/initrd.img-$kb"
update-grub >/dev/null
BREAK
    entry_kb=$(grub_entry_for "$BROKEN_KERNEL")
    echo "  broken trial kernel $BROKEN_KERNEL (entry $entry_kb)"

    arm_trial "$BROKEN_KERNEL" "$entry0" || return 1

    # Reboot into the broken trial. It never comes up; the machine is stuck.
    local old_boot
    old_boot=$(guest_ssh 'cat /proc/sys/kernel/random/boot_id')
    guest_ssh 'reboot' >/dev/null 2>&1 || true
    if wait_for_ssh "$SCENARIO_BOOT_TIMEOUT"; then
        echo "A: the broken trial kernel unexpectedly booted" >&2
        return 1
    fi
    echo "  the trial boot never came up (as intended); power-cycling the machine"

    # Power-cycle: on the next start GRUB uses the saved previous-good entry,
    # with no keypress (next_entry was already consumed by the trial boot).
    kill_vm
    start_disk
    if ! wait_for_ssh "$SCENARIO_BOOT_TIMEOUT"; then
        echo "A: the machine did not come back on the previous kernel" >&2
        return 1
    fi

    local rk se
    rk=$(guest_ssh 'uname -r')
    se=$(saved_entry)
    if [ "$rk" != "$k0" ]; then
        echo "A: booted kernel '$rk', expected the previous good '$k0'" >&2
        return 1
    fi
    if [ "$se" != "$entry0" ]; then
        echo "A: saved_entry '$se' is not the previous-good entry '$entry0'" >&2
        return 1
    fi
    if ! guest_ssh "test -f $STATE_DIR/notice"; then
        echo "A: the one-shot desktop notice flag was not left" >&2
        return 1
    fi
    if guest_ssh "test -f $STATE_DIR/pending"; then
        echo "A: the pending trial was not cleared" >&2
        return 1
    fi
    echo "PASS: A fell back to $k0 with no keypress and left the desktop notice"
    return 0
}

# ---------------------------------------------------------------------------
# Run.
# ---------------------------------------------------------------------------
if ( exec 3<>"/dev/tcp/127.0.0.1/$SSH_PORT" ) 2>/dev/null; then
    exec 3<&-
    exec 3>&-
    echo "Something already listens on 127.0.0.1:$SSH_PORT; stop that VM first" >&2
    exit 2
fi
echo "Artifacts: $OUT"

if ! qemu-img create -f qcow2 "$DISK" "$DISK_SIZE" > "$OUT/qemu-img.log" 2>&1; then
    echo "Could not create $DISK; see $OUT/qemu-img.log" >&2
    exit 2
fi

echo "Booting the live ISO for the install ($RAM MiB, $CPUS CPUs, KVM/BIOS, SSH 127.0.0.1:$SSH_PORT)"
start_live
if ! wait_for_ssh "$BOOT_TIMEOUT"; then
    echo "The live ISO never offered SSH on port $SSH_PORT within ${BOOT_TIMEOUT}s" >&2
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
echo "Live desktop is up after ${SECONDS}s"

echo "Preparing the previous installation on /dev/vda"
prepare_old_root || { echo "Could not prepare the disk" >&2; exit 2; }

if ! run_install; then
    echo "The installation did not complete; see $OUT" >&2
    exit 2
fi
echo "Installation finished after ${SECONDS}s"

# Boot the installed system from the disk (no CD) so its own GRUB runs.
kill_vm
start_disk
if ! wait_for_ssh "$SCENARIO_BOOT_TIMEOUT"; then
    echo "The installed system never offered SSH on port $SSH_PORT" >&2
    exit 2
fi
echo "Installed system is up after ${SECONDS}s"

# Scenario B first (a fresh system has no notice flag), then scenario A.
if ! run_scenario_b; then
    echo "RESULT: FAIL scenario B (a normal update must stay on the new kernel)"
    exit 1
fi
if ! run_scenario_a; then
    echo "RESULT: FAIL scenario A (a failed update must fall back and notify)"
    exit 1
fi

echo "RESULT: PASS boot fallback fell back with no keypress and notified once; a normal trial stayed"
echo "Artifacts: $OUT"
exit 0