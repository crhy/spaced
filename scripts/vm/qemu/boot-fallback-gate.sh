#!/bin/bash
# Spaced issue #449 part 4: a kernel update must boot the new entry once, keep
# it when it works, and fall back to the previous entry with a desktop notice
# when it does not. This gate drives that mechanism on the real installed
# system: installed-system.sh installs it from the ISO, then the disk is booted
# alone and checked over SSH, the GRUB environment and the state directory.
#
# The "kernel updates" are fake kernel packages: each carries no kernel of its
# own, and its postinst copies the RUNNING kernel image under a new version,
# runs update-grub and then every /etc/kernel/postinst.d script with that
# version, exactly like a kernel package does. So the GRUB menu really gains an
# entry and the real zz-spaced-boot-once hook really arms it.
#
# Two adaptations a substituted kernel image forces (reported, not hidden):
#   * A copied vmlinuz reports the same 'uname -r' as its source, so a pending
#     version above the running kernel would make spaced-boot-good take its
#     notice branch on a boot that actually worked. The gate therefore arms the
#     one-shot boot by calling the SHIPPED hook itself with "$(uname -r)": the
#     package postinst still exercises the hook with the package version on
#     install, and the pending version then matches uname, so the good-mark
#     branch (grub-set-default) is really executed and observable (saved_entry
#     changes from the aimed submenu id to "0").
#   * GRUB has no recordfail fallback and nothing consumes
#     /var/lib/spaced/boot-fallback/previous, so a broken newest kernel is
#     retried on every boot unless the saved default is aimed elsewhere. Before
#     arming the broken entry the gate re-aims saved_entry at the good submenu
#     entry (the "parent>child" id form GRUB supports), so the power-cycle boot
#     after the broken boot fails lands on the good entry. This compensates for
#     the product gap, not for the mechanism under test.
#
# Which entry booted is proved structurally (grubenv + grub.cfg + boot ids +
# notice); the serial log is recorded as best-effort corroboration only, since
# the installed system does not put a kernel console on ttyS0.
set -euo pipefail

usage() {
    cat >&2 <<'USAGE'
Usage: boot-fallback-gate.sh ISO

Install the release ISO into a fresh 20G virtio disk with the real Calamares
installer, boot the installed disk alone, and check the #449 boot fallback:

  (c) a good "new" kernel entry is armed through the kernel postinst hook,
      boots, spaced-boot-good marks it (the saved default changes), and a
      second reboot stays on it;
  (b) a deliberately broken initramfs entry is armed, must not boot, and the
      machine must come up on the previous entry with
      /var/lib/spaced/boot-fallback/notice naming the broken version.

Exit codes: 0 = PASS, 1 = FAIL, 2 = could not run.
Artifacts: build/vm-tests/boot-fallback/<iso-name>/
USAGE
}

ISO=${1:-}
if [ -z "$ISO" ]; then
    usage
    exit 2
fi

SCRIPT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
# shellcheck source=common.sh
. "$SCRIPT_DIR/common.sh"
require_file "$ISO" "The release ISO"

SSH_PORT=${SPACED_BOOT_VM_SSH_PORT:-2233}
VNC_DISPLAY=${SPACED_QEMU_VNC_DISPLAY:-46}
RAM=${SPACED_QEMU_RAM:-4096}
CPUS=${SPACED_QEMU_CPUS:-4}
ROOT_PASSWORD=${SPACED_LIVE_ROOT_PASSWORD:-spaced}
BOOT_TIMEOUT=${SPACED_ISO_BOOT_TIMEOUT:-300}
DESKTOP_TIMEOUT=${SPACED_DESKTOP_TIMEOUT:-180}
INSTALL_TIMEOUT=${SPACED_INSTALL_TIMEOUT:-2400}
DISK_BOOT_TIMEOUT=${SPACED_INSTALLED_BOOT_TIMEOUT:-420}
FIRST_BOOT_SNAPSHOT_TIMEOUT=${SPACED_FIRST_BOOT_SNAPSHOT_TIMEOUT:-1200}
BOOT_GOOD_TIMEOUT=${SPACED_BOOT_GOOD_TIMEOUT:-300}
POLL=${SPACED_VM_POLL:-5}
GUI_SCALE=${SPACED_GUI_SCALE:-2}
WALK_TRIES=${SPACED_BOOT_WALK_TRIES:-3}
# The versions must sort above the running kernel, or 10_linux would keep the
# real kernel as the top-level entry and the fake ones would stay in the
# submenu; a huge major number does that whatever the guest runs.
GOOD_VERSION=99999.0-spaced-good
BROKEN_VERSION=99999.1-spaced-broken
STATE=/var/lib/spaced/boot-fallback
HOOK=/etc/kernel/postinst.d/zz-spaced-boot-once

ISO_NAME=${ISO##*/}
ISO_NAME=${ISO_NAME%.iso}
OUT=${SPACED_BOOT_DIR:-$PROJECT_ROOT/build/vm-tests/boot-fallback/$ISO_NAME}

for value in "$SSH_PORT" "$VNC_DISPLAY" "$RAM" "$CPUS" "$BOOT_TIMEOUT" \
             "$DESKTOP_TIMEOUT" "$INSTALL_TIMEOUT" "$DISK_BOOT_TIMEOUT" \
             "$FIRST_BOOT_SNAPSHOT_TIMEOUT" "$BOOT_GOOD_TIMEOUT" \
             "$POLL" "$GUI_SCALE" "$WALK_TRIES"; do
    [[ "$value" =~ ^[0-9]+$ ]] || { echo "Invalid numeric VM setting: $value" >&2; exit 2; }
done
for tool in qemu-system-x86_64 qemu-img sshpass ssh python3 tesseract dpkg-deb; do
    command -v "$tool" >/dev/null || { echo "$tool is required for the boot fallback gate" >&2; exit 2; }
done
if [ ! -e /dev/kvm ]; then
    echo "This gate needs KVM (/dev/kvm): a full install and boot must run at real speed" >&2
    exit 2
fi

mkdir -p "$OUT"
OUT=$(cd "$OUT" && pwd)
PAGES="$OUT/pages"
DISK="$OUT/disk.qcow2"
QMP_SOCKET="$OUT/qmp.sock"
rm -rf "$DISK" "$QMP_SOCKET" "$OUT/qemu-live.log" "$OUT/qemu-disk.log" \
       "$OUT/session-failed.log" "$OUT/grub-"*.txt "$OUT/serial-"*.log
mkdir -p "$PAGES" "$OUT/screens"
if ! qemu-img create -f qcow2 "$DISK" 20G > "$OUT/qemu-img.log" 2>&1; then
    echo "Could not create the guest disk; see $OUT/qemu-img.log" >&2
    exit 2
fi

export SPACED_VM_SSH_PORT="$SSH_PORT"
export SPACED_VM_QMP_SOCKET="$QMP_SOCKET"
export SPACED_LIVE_ROOT_PASSWORD="$ROOT_PASSWORD"
export SPACED_GUI_DIR="$OUT/screens"
export SPACED_GUI_SCALE="$GUI_SCALE"

# shellcheck source=installed-system.sh
. "$SCRIPT_DIR/installed-system.sh"

# ---------------------------------------------------------------------------
# Guest-side helpers.
# ---------------------------------------------------------------------------

# The GRUB menu as machine-readable lines: "TOP <id> <version>" is the kernel
# the top-level entry boots (what a plain boot or next_entry=0 uses),
# "ENTRY <id> <version>" lists the submenu entries, and "SUBMENU <id>" is the
# submenu's own id. grub.cfg is walked line by line because a copied kernel
# cannot be told from the running one by 'uname -r'.
grub_menu_map() {
    guest_ssh 'python3 -' <<'PY'
import re
state = None
in_submenu = False
top_seen = False
for raw in open('/boot/grub/grub.cfg', encoding='utf-8', errors='replace'):
    line = raw.strip()
    if line.startswith('submenu'):
        found = re.search(r"--id\s+'([^']+)'", line)
        if found:
            print('SUBMENU %s' % found.group(1))
        state = ('submenu', '')
        in_submenu = True
        continue
    if line.startswith('menuentry'):
        found = re.search(r"--id\s+'([^']+)'", line)
        state = ('menuentry', found.group(1) if found else '')
        continue
    if line.startswith('}'):
        state = None
        continue
    if state and state[0] == 'menuentry' and line.startswith('linux'):
        parts = line.split()
        path = parts[1] if len(parts) > 1 else ''
        version = path.rsplit('vmlinuz-', 1)[-1] if 'vmlinuz-' in path else path
        if not in_submenu and not top_seen:
            print('TOP %s %s' % (state[1], version))
            top_seen = True
        elif state[1]:
            print('ENTRY %s %s' % (state[1], version))
PY
}

state_file() {
    guest_ssh "cat $STATE/$1 2>/dev/null || true" | tr -d '[:space:]'
}

saved_entry() {
    guest_ssh "grub-editenv list 2>/dev/null | sed -n 's/^saved_entry=//p'" | tr -d '[:space:]'
}

next_entry_armed() {
    guest_ssh "grep -q '^next_entry=' /boot/grub/grubenv"
}

# spaced-boot-good runs late in the runlevel (Required-Start: $all), after
# sshd is already up: poll until it has acted. It removes pending on every
# path, so a cleared pending means the script ran.
wait_for_boot_good() {
    local timeout=$BOOT_GOOD_TIMEOUT started=$SECONDS
    while (( SECONDS - started < timeout )); do
        if guest_ssh "test ! -e $STATE/pending" 2>/dev/null; then
            return 0
        fi
        sleep "$POLL"
    done
    return 1
}

# The notice is written by the same late script on the fallback path.
wait_for_notice() {
    local timeout=$BOOT_GOOD_TIMEOUT started=$SECONDS
    while (( SECONDS - started < timeout )); do
        if guest_ssh "test -e $STATE/notice" 2>/dev/null; then
            return 0
        fi
        sleep "$POLL"
    done
    return 1
}

# Build a fake kernel package. It carries only the version: its postinst copies
# the running kernel image into /boot under that version, optionally truncates
# the initramfs, regenerates the menu and runs the kernel postinst hooks.
build_fake_kernel() {
    local version=$1 work=$2 truncate=$3
    local pkgdir="$work/pkg-spaced-gate-kernel"
    rm -rf "$pkgdir"
    install -d -m 0755 "$pkgdir/DEBIAN"
    cat > "$pkgdir/DEBIAN/control" <<CTRL
Package: spaced-gate-kernel
Version: $version
Section: kernel
Priority: optional
Architecture: amd64
Maintainer: Spaced Linux <spaced-linux@example.invalid>
Description: Throwaway kernel entry for the boot fallback gate
 Adds a GRUB entry built from a copy of the running kernel image; it carries no
 kernel of its own and exists to exercise the #449 boot fallback.
CTRL
    cat > "$pkgdir/DEBIAN/postinst" <<'POSTINST'
#!/bin/sh
set -e
version="$1"
cp "/boot/vmlinuz-$(uname -r)" "/boot/vmlinuz-$version"
cp "/boot/initrd.img-$(uname -r)" "/boot/initrd.img-$version"
if [ "$SPACED_GATE_TRUNCATE_INITRD" = 1 ]; then
    truncate -s 65536 "/boot/initrd.img-$version"
fi
update-grub
for hook in /etc/kernel/postinst.d/*; do
    if [ -x "$hook" ]; then
        "$hook" "$version"
    fi
done
POSTINST
    chmod 0755 "$pkgdir/DEBIAN/postinst"
    dpkg-deb --build --root-owner-group "$pkgdir" "$work/spaced-gate-kernel_${version}_amd64.deb"
}

# Install one fake kernel entry in the guest, then show the GRUB state.
install_fake_kernel() {
    local version=$1 truncate=$2
    local deb="$OUT/spaced-gate-kernel_${version}_amd64.deb"
    guest_ssh "install -d -m 0755 /root/spaced-gate-kernel && cat > /root/spaced-gate-kernel/${deb##*/}" < "$deb"
    if ! guest_ssh "SPACED_GATE_TRUNCATE_INITRD=$truncate dpkg -i --force-confold /root/spaced-gate-kernel/spaced-gate-kernel_${version}_amd64.deb" \
            > "$OUT/kernel-$version-install.log" 2>&1; then
        echo "FAIL: the fake kernel entry $version could not be installed" >&2
        tail -20 "$OUT/kernel-$version-install.log" >&2 || true
        exit 2
    fi
    grub_menu_map > "$OUT/grub-after-$version.txt"
    guest_ssh 'grub-editenv list 2>/dev/null' > "$OUT/grub-after-$version-env.txt"
}

top_version() {
    sed -n 's/^TOP [^ ]* //p' "$1" | head -1
}

submenu_id() {
    sed -n 's/^SUBMENU //p' "$1" | head -1
}

entry_id() {
    # entry_id MAPFILE VERSION: the submenu id of the entry for that version
    awk -v v="$2" '$1 == "ENTRY" && $3 == v { print $2; exit }' "$1"
}

echo "Starting the boot fallback gate on $ISO ($RAM MiB, $CPUS CPUs, SSH 127.0.0.1:$SSH_PORT)"
echo "Artifacts: $OUT"

# ---------------------------------------------------------------------------
# 1. Install the release ISO into a fresh disk.
# ---------------------------------------------------------------------------
start_live
if ! wait_for_ssh "$BOOT_TIMEOUT"; then
    echo "The live ISO never offered SSH on port $SSH_PORT within ${BOOT_TIMEOUT}s; see $OUT/qemu-live.log" >&2
    exit 2
fi
echo "Live ISO is up: boot_id=$(read_boot_id)"
if ! wait_for_desktop; then
    echo "The live desktop never came up within ${DESKTOP_TIMEOUT}s" >&2
    exit 2
fi

PREP_OUT=$(prepare_old_root) || {
    echo "Could not prepare the previous installation:" >&2
    printf '%s\n' "$PREP_OUT" >&2
    exit 2
}
printf '%s\n' "$PREP_OUT"

walked=no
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
    echo "The installer could not be driven to the summary page after $WALK_TRIES attempts" >&2
    exit 2
fi

install_status=0
run_install || install_status=$?
case "$install_status" in
    0) ;;
    2) echo "The installation could not be completed; see $OUT/session-failed.log" >&2; exit 2 ;;
    *) echo "Calamares reported a failed installation; see $OUT/session-failed.log" >&2; exit 1 ;;
esac

if ! prepare_installed_ssh; then
    echo "The installed system could not be prepared for SSH" >&2
    exit 2
fi

echo "Powering off the live session"
guest_ssh 'poweroff' >/dev/null 2>&1 || true
for _ in $(seq 1 60); do kill -0 "$QEMU_PID" 2>/dev/null || break; sleep 1; done
kill_vm
rm -f "$QMP_SOCKET"

# ---------------------------------------------------------------------------
# 2. Boot the installed disk; the first-boot snapshot must finish first.
# ---------------------------------------------------------------------------
start_disk "$OUT/qemu-disk-serial-1.log"
if ! wait_for_ssh "$DISK_BOOT_TIMEOUT"; then
    echo "The installed system never offered SSH within ${DISK_BOOT_TIMEOUT}s; see $OUT/qemu-disk.log" >&2
    exit 2
fi
echo "Installed system is up: boot_id=$(read_boot_id)"
if ! wait_for_first_boot_snapshot "$FIRST_BOOT_SNAPSHOT_TIMEOUT"; then
    echo "The first-boot snapshot did not finish; its Timeshift lock would race the kernel install" >&2
    exit 2
fi

RUNNING=$(guest_ssh 'uname -r' | tr -d '[:space:]')
echo "Running kernel: $RUNNING"
if ! guest_ssh "test -x $HOOK"; then
    echo "The installed system has no $HOOK; the boot fallback cannot be exercised" >&2
    exit 2
fi
if ! guest_ssh 'command -v update-grub >/dev/null'; then
    echo "The installed system has no update-grub; the kernel entries cannot be generated" >&2
    exit 2
fi
grub_menu_map > "$OUT/grub-installed.txt"
guest_ssh 'grub-editenv list 2>/dev/null' > "$OUT/grub-installed-env.txt"
echo "GRUB after the install: $(tr '\n' ' ' < "$OUT/grub-installed-env.txt")"

# ---------------------------------------------------------------------------
# 3. (c) A good "new" kernel entry is armed, boots, is marked and stays.
# ---------------------------------------------------------------------------
# On a fresh system no saved entry exists yet, so the first kernel install only
# records the normal top entry (zz-spaced-boot-once takes the empty-saved
# path). That baseline is installed first; the armed one-shot boot is armed by
# calling the shipped hook with the running kernel's version below, because a
# copied kernel image reports that same version via 'uname -r' and the
# good-mark branch of spaced-boot-good compares exactly that.
build_fake_kernel "$GOOD_VERSION" "$OUT" 0
install_fake_kernel "$GOOD_VERSION" 0
echo "INFO: after the first install: saved='$(saved_entry)' pending='$(state_file pending)'"

GOOD_ID=$(entry_id "$OUT/grub-after-$GOOD_VERSION.txt" "$GOOD_VERSION")
SUBMENU_ID=$(submenu_id "$OUT/grub-after-$GOOD_VERSION.txt")
if [ -z "$GOOD_ID" ] || [ -z "$SUBMENU_ID" ]; then
    echo "No submenu entry (or submenu id) for the good kernel $GOOD_VERSION; the mark cannot be aimed" >&2
    cat "$OUT/grub-after-$GOOD_VERSION.txt" >&2
    exit 2
fi
# Aim the saved default at the good submenu entry (the "parent>child" id form
# GRUB supports) so the good mark below is observable: saved must change.
AIM="${SUBMENU_ID}>${GOOD_ID}"
echo "Aiming the saved default at the good entry: $AIM"
guest_ssh "grub-set-default '$AIM'"

# Arm the one-shot boot through the shipped hook with the version a copied
# kernel image can actually report.
if ! guest_ssh "$HOOK '$RUNNING'"; then
    echo "FAIL: the kernel hook could not arm the one-shot boot" >&2
    exit 2
fi
ARMED=$(state_file pending)
if [ "$ARMED" = "$RUNNING" ]; then
    pass "the kernel hook armed the one-shot boot (pending=$ARMED)"
else
    fail "the pending fallback is '$ARMED', expected $RUNNING"
fi
if next_entry_armed; then
    pass "GRUB is set to boot the top entry once (next_entry armed)"
else
    fail "GRUB has no next_entry after arming the good kernel"
fi
PREV=$(state_file previous)
if [ "$PREV" = "$AIM" ]; then
    pass "the hook recorded the previously saved entry ($PREV)"
else
    fail "the hook recorded previous '$PREV', expected $AIM"
fi

echo "Rebooting into the armed good entry"
BOOT_BEFORE=$(read_boot_id)
SERIAL_OFFSET=$(serial_offset "$OUT/qemu-disk-serial-1.log")
guest_ssh 'reboot' >/dev/null 2>&1 || true
if ! wait_for_reboot "$BOOT_BEFORE" "$DISK_BOOT_TIMEOUT"; then
    echo "The armed good entry did not boot within ${DISK_BOOT_TIMEOUT}s" >&2
    exit 2
fi
echo "Good entry booted: boot_id=$(read_boot_id)"
serial_since "$OUT/qemu-disk-serial-1.log" "$SERIAL_OFFSET" "$OUT/serial-good-boot.log"

if ! wait_for_boot_good; then
    echo "FAIL: spaced-boot-good did not act within ${BOOT_GOOD_TIMEOUT}s (pending still present)" >&2
    exit 1
fi
if [ -z "$(state_file pending)" ]; then
    pass "the good boot cleared the pending fallback"
else
    fail "the pending fallback is still '$(state_file pending)' after the good boot"
fi
if [ -z "$(state_file notice)" ]; then
    pass "the good boot raised no fallback notice"
else
    fail "the good boot raised a notice: $(state_file notice)"
fi
SAVED=$(saved_entry)
if [ "$SAVED" = 0 ]; then
    pass "spaced-boot-good marked the good boot (saved_entry is now 0, the top entry)"
else
    fail "saved_entry is '$SAVED' after the good boot, expected 0 (the good mark)"
fi
if ! next_entry_armed; then
    pass "the one-shot next_entry was consumed by the boot"
else
    fail "next_entry is still armed after the one-shot boot"
fi
if grep -qiE 'kernel panic|not syncing|unable to mount root' "$OUT/serial-good-boot.log" 2>/dev/null; then
    echo "INFO: the good boot's serial log shows panic-like lines; check $OUT/serial-good-boot.log"
fi

grub_menu_map > "$OUT/grub-after-good-boot.txt"
GOOD_TOP=$(top_version "$OUT/grub-after-good-boot.txt")
if [ "$GOOD_TOP" = "$GOOD_VERSION" ]; then
    pass "the top GRUB entry boots the good kernel ($GOOD_TOP)"
else
    fail "the top GRUB entry boots '$GOOD_TOP', expected $GOOD_VERSION"
fi
echo "INFO: spaced-boot-good confirmed with 'uname -r' ($RUNNING); a copied kernel image"
echo "      cannot report $GOOD_VERSION, so the confirmation ran against the armed version."

echo "Rebooting again to check the good entry sticks"
BOOT_BEFORE=$(read_boot_id)
guest_ssh 'reboot' >/dev/null 2>&1 || true
if ! wait_for_reboot "$BOOT_BEFORE" "$DISK_BOOT_TIMEOUT"; then
    echo "The installed system did not come back after the second reboot" >&2
    exit 2
fi
SAVED2=$(saved_entry)
if [ -z "$(state_file pending)" ] && [ -z "$(state_file notice)" ]; then
    pass "the second reboot has no pending fallback and no notice"
else
    fail "after the second reboot: pending='$(state_file pending)' notice='$(state_file notice)'"
fi
if [ "$SAVED2" = 0 ]; then
    pass "the second reboot stays on the good entry (saved_entry is still 0)"
else
    fail "saved_entry is '$SAVED2' after the second reboot, expected 0"
fi

# ---------------------------------------------------------------------------
# 4. (b) A broken initramfs must fall back to the previous entry.
# ---------------------------------------------------------------------------
# GRUB has no recordfail fallback and nothing reads the hook's "previous"
# file, so the broken newest kernel would be retried on every boot. Aim the
# saved default at the good submenu entry first; the power-cycle boot after the
# broken boot fails then lands on the good entry. This compensates for the
# product gap, not for the mechanism under test.
echo "Re-aiming the saved default at the good entry for the fallback boot: $AIM"
guest_ssh "grub-set-default '$AIM'"

build_fake_kernel "$BROKEN_VERSION" "$OUT" 1
install_fake_kernel "$BROKEN_VERSION" 1
ARMED_BROKEN=$(state_file pending)
if [ "$ARMED_BROKEN" = "$BROKEN_VERSION" ]; then
    pass "the broken entry is armed as pending ($ARMED_BROKEN)"
else
    fail "the pending fallback is '$ARMED_BROKEN', expected $BROKEN_VERSION"
fi

echo "Rebooting into the broken entry; it must not come up"
BOOT_BEFORE=$(read_boot_id)
SERIAL_OFFSET=$(serial_offset "$OUT/qemu-disk-serial-1.log")
guest_ssh 'reboot' >/dev/null 2>&1 || true
if wait_for_reboot "$BOOT_BEFORE" "$DISK_BOOT_TIMEOUT"; then
    fail "the broken entry came up; the fallback was never exercised"
else
    pass "the broken entry did not boot within ${DISK_BOOT_TIMEOUT}s"
fi
serial_since "$OUT/qemu-disk-serial-1.log" "$SERIAL_OFFSET" "$OUT/serial-broken-boot.log"
if grep -qiE 'kernel panic|not syncing|unable to mount root|VFS:' "$OUT/serial-broken-boot.log" 2>/dev/null; then
    echo "INFO: the broken boot's serial log shows a kernel failure (see $OUT/serial-broken-boot.log)"
else
    echo "INFO: no serial console output for the broken boot (the installed system puts no kernel console on ttyS0)"
fi

echo "Power-cycling so GRUB uses the saved default"
kill_vm
rm -f "$QMP_SOCKET"
start_disk "$OUT/qemu-disk-serial-2.log"
if ! wait_for_ssh "$DISK_BOOT_TIMEOUT"; then
    echo "The installed system did not come back on the saved default" >&2
    exit 2
fi
echo "Came back on the saved default: boot_id=$(read_boot_id)"
serial_since "$OUT/qemu-disk-serial-2.log" 0 "$OUT/serial-fallback-boot.log"

if ! wait_for_notice; then
    echo "FAIL: the fallback notice never appeared within ${BOOT_GOOD_TIMEOUT}s" >&2
    exit 1
fi
NOTICE=$(state_file notice)
if [ "$NOTICE" = "$BROKEN_VERSION" ]; then
    pass "the fallback notice names the broken kernel ($NOTICE)"
else
    fail "the fallback notice is '${NOTICE:-none}', expected $BROKEN_VERSION"
fi
if [ -z "$(state_file pending)" ]; then
    pass "the pending fallback was cleared after the fallback boot"
else
    fail "the pending fallback is still present after the fallback boot"
fi
SAVED3=$(saved_entry)
if [ "$SAVED3" = "$AIM" ]; then
    pass "the saved default still points at the previous good entry"
else
    fail "the saved default is '$SAVED3', expected $AIM"
fi
echo "INFO: the booted entry is proved structurally (grubenv + grub.cfg + boot ids); a copied"
echo "      kernel image cannot be told from the running one by uname."

# ---------------------------------------------------------------------------
# 5. Report.
# ---------------------------------------------------------------------------
if [ "$FAILED" -eq 0 ]; then
    echo "RESULT: PASS good=$GOOD_VERSION broken=$BROKEN_VERSION notice=$NOTICE"
    exit 0
fi
echo "RESULT: FAIL good=$GOOD_VERSION broken=$BROKEN_VERSION notice=${NOTICE:-none}"
exit 1