#!/bin/bash
# installed-system.sh — helpers shared by the installed-system VM gates
# (crhy/spaced#449: undo-update-gate.sh and boot-fallback-gate.sh).
#
# The repository has no scripted (unattended) install path, so both gates
# boot the release ISO headless, drive the REAL Calamares installer over the
# VM screen (QMP screenshots + tesseract OCR + xdotool over SSH, gui.sh),
# then boot the installed disk alone and run the gate's checks over SSH.
# This file is the shared skeleton of that flow; the gates keep their own
# scenario code. It is sourced, never run directly.
#
# The caller must set, before sourcing:
#   ISO              the release ISO to install
#   OUT              artifact directory (created by the caller)
#   DISK PAGES QMP_SOCKET   the guest disk, screenshot pages, QMP socket
#   SSH_PORT VNC_DISPLAY RAM CPUS ROOT_PASSWORD
#   BOOT_TIMEOUT DESKTOP_TIMEOUT INSTALL_TIMEOUT DISK_SIZE WALK_TRIES
#   GUI_SCALE POLL
# and export the gui.sh environment:
#   SPACED_VM_SSH_PORT SPACED_VM_QMP_SOCKET SPACED_LIVE_ROOT_PASSWORD
#   SPACED_GUI_DIR SPACED_GUI_SCALE
#
# Functions provided:
#   kill_vm                      stop the QEMU this library started
#   start_live                   boot ISO + disk + QMP + VNC + serial log
#   start_disk [SERIAL_LOG]      boot the installed disk alone (no CD)
#   guest_ssh CMD...             root SSH into the running guest
#   ssh_is_ready                 the forwarded SSH port answers
#   read_boot_id                 the guest's current boot id
#   wait_for_ssh TIMEOUT [OLD_BOOT_ID]
#   wait_for_reboot OLD_BOOT_ID TIMEOUT
#   wait_for_desktop             the live MATE session is up
#   installed_root_device        the ext4 partition the installer used
#   prepare_installed_ssh [DEV]  make the installed disk reachable over SSH
#   wait_for_first_boot_snapshot [TIMEOUT]
#   serial_offset [LOG]          the serial log's current size, for later tails
#   serial_since LOG OFFSET DEST save what a boot appended to the serial log
#   pass NAME / fail NAME / check NAME SCRIPT   PASS:/FAIL: reporting
#   page_capture NAME            save a screenshot + OCR text as evidence
#   click_next / installer_alive / start_installer / stop_installer
#   prepare_old_root             fake previous root so Calamares offers
#                                "Replace a partition"
#   walk_to_summary              drive the installer pages to the summary
#   run_install                  walk + Alt+I + confirm + wait for "All done"

# shellcheck disable=SC1091  # gui.sh is sourced at runtime; it is checked on its own
. "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/gui.sh"

QEMU_PID=''
PASSED=0
FAILED=0

# shellcheck disable=SC2317,SC2329  # invoked by the EXIT trap
kill_vm() {
    # QEMU is our own direct child; it is killed by that recorded PID only.
    if [ -n "$QEMU_PID" ] && kill -0 "$QEMU_PID" 2>/dev/null; then
        kill "$QEMU_PID" 2>/dev/null || true
        for _ in {1..20}; do
            kill -0 "$QEMU_PID" 2>/dev/null || break
            sleep 0.2
        done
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
    (
        exec 3<>"/dev/tcp/127.0.0.1/$SSH_PORT" || exit 1
        banner=
        IFS= read -r -t 2 banner <&3 || true
        [[ "$banner" == SSH-* ]]
    ) 2>/dev/null
}

read_boot_id() {
    guest_ssh 'cat /proc/sys/kernel/random/boot_id' 2>/dev/null | tr -d '[:space:]'
}

# Wait until the guest answers SSH. With OLD_BOOT_ID, the answer must come
# from a different kernel boot: that is what proves the guest rebooted.
wait_for_ssh() {
    local timeout=$1 old_boot=${2:-} started=$SECONDS id=
    while (( SECONDS - started < timeout )); do
        if ssh_is_ready; then
            id=$(read_boot_id || true)
            if [ -n "$id" ] && { [ -z "$old_boot" ] || [ "$id" != "$old_boot" ]; }; then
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

wait_for_reboot() {
    local old_boot=$1 timeout=$2
    wait_for_ssh "$timeout" "$old_boot"
}

wait_for_desktop() {
    local started=$SECONDS
    while (( SECONDS - started < DESKTOP_TIMEOUT )); do
        if guest_ssh 'pgrep -x mate-panel >/dev/null && pgrep -x compiz >/dev/null' >/dev/null 2>&1; then
            return 0
        fi
        echo "Waiting for the live desktop ($((SECONDS - started))s/${DESKTOP_TIMEOUT}s)"
        sleep "$POLL"
    done
    return 1
}

# The ext4 partition the installer used. "Replace a partition" on a
# single-partition disk installs to the first ext4 partition, /dev/vda1.
installed_root_device() {
    guest_ssh 'lsblk -rn -o NAME,FSTYPE /dev/vda 2>/dev/null' 2>/dev/null \
        | awk '$2 == "ext4" { print "/dev/" $1; exit }'
}

# Make the installed system reachable over SSH, run in the LIVE session after
# the install and before the first disk boot.
#
# A freshly installed disk has no way in: the installer's packages module
# purges openssh-server (a live-only package, config/packages.yaml) from the
# installed root, the Calamares cleanup module
# (overlays/etc/calamares/modules/shellprocess@spaced-cleanup.conf) deletes
# the SSH host keys and the root-login drop-in and locks root (passwd -l
# root), and Calamares' users module never sets a root password
# (setRootPassword: false). The gates therefore rebuild openssh-server and the
# packages the installer autoremoved along with it from the live system's own
# copy, unlock root, regenerate the host keys, enable sshd and allow password
# root login, exactly the way the live image is configured before it is cleaned
# up.
prepare_installed_ssh() {
    local dev=${1:-$(installed_root_device)}
    if [ -z "$dev" ]; then
        echo "No ext4 partition on /dev/vda to prepare" >&2
        return 1
    fi
    echo "Preparing the installed system on $dev for SSH"
    guest_ssh "ROOT_DEV='$dev' GATE_PASSWORD='$ROOT_PASSWORD' bash -s" <<'PREP'
set -e
# The restore below pipes a source tar into a destination tar; without
# pipefail a missing source list would pass silently.
set -o pipefail
dev="$ROOT_DEV"
umount --recursive /mnt/installed 2>/dev/null || true
mkdir -p /mnt/installed
mount "$dev" /mnt/installed
# The installed root's /dev is an empty mount point (devtmpfs is populated at
# boot, not by the installer), so chrooted tools fail to open /dev/null; give
# the chroot the live /dev the way the other Calamares-target chroots do.
mkdir -p /mnt/installed/dev
mount --rbind /dev /mnt/installed/dev
mount --make-rslave /mnt/installed/dev

# The installer purges openssh-server from the installed root (it is a live-only
# package) and its APT backend autoremoves the rest of the dependency closure
# with it, so the installed root also loses openssh-sftp-server — the
# sshd_config Subsystem — and libwtmpdb0, which sshd-session and sshd-auth link
# against. Without libwtmpdb.so.0 the listener starts and every connection dies
# before the version banner, so all three have to come back. The gates must not
# depend on a mirror here — the installed system's real apt sources are moved
# aside before the probe repository is served — so rebuild them offline from the
# live system's own copy: the files dpkg lists for each package, plus the
# ucf-generated sshd_config the live postinst wrote (it is not a package file).
# The sshd privilege-separation user ships with the rootfs copy; add it only if
# this rootfs lacks it.
for package in openssh-server openssh-sftp-server libwtmpdb0; do
    # scripts/iso/99-cleanup.chroot prunes the package changelogs out of the
    # image without touching the dpkg lists, so some listed entries are no
    # longer on the live system; skip those rather than fail the restore.
    tar --no-recursion --ignore-failed-read -C / -cf - \
        -T "/var/lib/dpkg/info/$package.list" |
        tar -C /mnt/installed -xf -
done
# The copied libraries are not in the installed root's loader cache yet, which
# is what dpkg's trigger would have done for a real install.
chroot /mnt/installed ldconfig
if [ ! -e /mnt/installed/etc/ssh/sshd_config ]; then
    install -D -m 0644 /etc/ssh/sshd_config \
        /mnt/installed/etc/ssh/sshd_config
fi
if ! grep -q '^sshd:' /mnt/installed/etc/passwd; then
    grep '^sshd:' /etc/passwd >> /mnt/installed/etc/passwd
fi
# Fail here, with the reason, rather than minutes later as an SSH timeout: the
# listener only serves a connection if sshd-session and sshd-auth can load.
unresolved=$(chroot /mnt/installed ldd /usr/lib/openssh/sshd-session 2>/dev/null |
    grep 'not found' || true)
if [ -n "$unresolved" ]; then
    echo "The rebuilt sshd-session still has unresolved libraries:" >&2
    printf '%s\n' "$unresolved" >&2
    exit 1
fi

printf 'root:%s\n' "$GATE_PASSWORD" | chroot /mnt/installed chpasswd
chroot /mnt/installed sh -c 'ssh-keygen -A'
# The purged package left no rc symlinks behind, so "enable" (which only
# toggles existing links) has nothing to work on; "defaults" is what the
# package postinst itself uses to register the service.
chroot /mnt/installed update-rc.d ssh defaults

install -d -m 0755 /mnt/installed/etc/ssh/sshd_config.d
printf 'PasswordAuthentication yes\nPermitRootLogin yes\n' \
    > /mnt/installed/etc/ssh/sshd_config.d/10-spaced.conf
chmod 0644 /mnt/installed/etc/ssh/sshd_config.d/10-spaced.conf

# The installed system gets no network configuration the gate can rely on, so
# ask for DHCP on the wired NIC the way the desktop does.
if chroot /mnt/installed dpkg -s network-manager >/dev/null 2>&1; then
    install -d -m 0700 /mnt/installed/etc/NetworkManager/system-connections
    cat > /mnt/installed/etc/NetworkManager/system-connections/spaced-gate-wired.nmconnection <<'NM'
[connection]
id=spaced-gate-wired
type=802-3-ethernet
autoconnect=true

[ipv4]
method=auto

[ipv6]
method=ignore
NM
    chmod 0600 /mnt/installed/etc/NetworkManager/system-connections/spaced-gate-wired.nmconnection
elif [ -f /mnt/installed/etc/network/interfaces ]; then
    printf 'auto eth0\niface eth0 inet dhcp\n' >> /mnt/installed/etc/network/interfaces
fi

sync
umount -R /mnt/installed
lsblk -o NAME,FSTYPE,MOUNTPOINT /dev/vda
PREP
}

# The installed system takes its own restore point on the first boot
# (spaced-first-boot-snapshot sleeps 120s, then rsyncs). A gate that creates a
# timeshift restore point of its own must not race it for the timeshift lock,
# so both gates wait here before the first scenario.
wait_for_first_boot_snapshot() {
    local timeout=${1:-${FIRST_BOOT_SNAPSHOT_TIMEOUT:-1200}} started=$SECONDS state
    state=/var/lib/spaced-linux/first-boot-snapshot
    while (( SECONDS - started < timeout )); do
        if ssh_is_ready; then
            if guest_ssh "test -e $state/complete"; then
                echo "First-boot snapshot finished after $((SECONDS - started))s"
                return 0
            fi
            if ! guest_ssh "test -e $state/pending"; then
                echo "No first-boot snapshot is pending; nothing to wait for"
                return 0
            fi
        fi
        echo "Waiting for the first-boot snapshot ($((SECONDS - started))s/${timeout}s)"
        sleep "$POLL"
    done
    echo "The first-boot snapshot did not finish within ${timeout}s" >&2
    guest_ssh 'tail -30 /var/log/spaced-first-boot-snapshot.log 2>/dev/null' >&2 || true
    return 1
}

# Serial-log evidence: a boot's console output is what a gate can show about a
# kernel that never reaches userspace. serial_offset records the log's size
# before a boot; serial_since saves only what that boot appended, so each boot
# keeps its own evidence in one shared log file.
serial_offset() {
    local log=${1:-$OUT/qemu-disk-serial.log}
    if [ -f "$log" ]; then
        stat -c %s "$log"
    else
        printf '0\n'
    fi
}

serial_since() {
    local log=$1 offset=$2 dest=$3 size
    size=$(stat -c %s "$log" 2>/dev/null || printf '0\n')
    if [ "$size" -gt "$offset" ]; then
        tail -c "+$((offset + 1))" "$log" > "$dest" 2>/dev/null || : > "$dest"
    else
        : > "$dest"
    fi
}

pass() {
    echo "PASS: $1"
    PASSED=$((PASSED + 1))
}

fail() {
    echo "FAIL: $1"
    FAILED=$((FAILED + 1))
}

# Run a guest shell script as one check: PASS on exit 0, FAIL otherwise, with
# the guest's output indented under the FAIL line (like upgrade-test.sh).
check() {
    local name=$1 script=$2 out='' status=0 line shown=0
    # 'if out=$(...)' would lose the guest status: an if without else returns 0.
    if out=$(guest_ssh 'bash -s' <<<"$script" 2>&1); then
        status=0
    else
        status=$?
    fi
    if [ "$status" -eq 0 ]; then
        pass "$name"
        return 0
    fi
    fail "$name (guest status $status)"
    while IFS= read -r line; do
        [ -n "$line" ] || continue
        echo "       | $line"
        shown=$((shown + 1))
        [ "$shown" -ge 8 ] && break
    done <<< "$out"
    return 0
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
    echo "QEMU PID $QEMU_PID (live log: $OUT/qemu-live.log)"
}

# Boot the installed disk alone (no CD), so the installed system's own GRUB
# runs. SERIAL_LOG defaults to the first disk boot; a gate that power-cycles
# passes a fresh log so each boot has its own evidence.
start_disk() {
    local serial=${1:-$OUT/qemu-disk-serial.log}
    qemu-system-x86_64 -enable-kvm -cpu host -m "$RAM" -smp "$CPUS" \
        -device qemu-xhci,id=xhci \
        -device usb-kbd,bus=xhci.0 -device usb-tablet,bus=xhci.0 \
        -nic "user,model=virtio-net-pci,hostfwd=tcp:127.0.0.1:$SSH_PORT-:22" \
        -rtc base=utc -vga std -global VGA.vgamem_mb=64 \
        -display none \
        -serial "file:$serial" \
        -drive "if=virtio,file=$DISK" -boot order=c > "$OUT/qemu-disk.log" 2>&1 &
    QEMU_PID=$!
    echo "QEMU PID $QEMU_PID (disk boot serial: $serial)"
}

# ---------------------------------------------------------------------------
# OCR install helpers (the proven walk from install-reuse-home.sh, minus the
# home-reuse check box these gates do not need).
# ---------------------------------------------------------------------------

page_capture() {
    local name=$1 png="$PAGES/$1.png" text
    gui_shot "$png" >/dev/null || true
    text=$(tesseract "$png" - --psm 11 2>/dev/null || true)
    printf '%s\n' "$text" > "$PAGES/$name.txt"
}

click_next() {
    if gui_click "Next" 2>/dev/null; then
        return 0
    fi
    echo "  Next is not readable by OCR, pressing Alt+N"
    gui_key alt+n
}

installer_alive() {
    guest_ssh 'pgrep -x calamares >/dev/null'
}

start_installer() {
    guest_ssh "su - user -c 'DISPLAY=:0 XAUTHORITY=/home/user/.Xauthority setsid /usr/local/bin/install-spaced-linux >/dev/null 2>&1 &'" || true
}

stop_installer() {
    # shellcheck disable=SC2016  # the $() runs in the guest, not here
    guest_ssh 'for p in $(pgrep -x calamares); do kill "$p" 2>/dev/null; done; sleep 2;
               for p in $(pgrep -x calamares); do kill -KILL "$p" 2>/dev/null; done' || true
    sleep 2
}

# A minimal fake previous root on /dev/vda1 so the installer offers "Replace a
# partition" (Calamares needs something to replace). One partition, no /home.
prepare_old_root() {
    guest_ssh 'bash -s' <<'PREP'
set -e
for part in /dev/vda1 /dev/vda; do
    umount --recursive "$part" 2>/dev/null || true
done
wipefs -a /dev/vda >/dev/null 2>&1 || true
parted -s /dev/vda mklabel msdos
parted -s /dev/vda mkpart primary ext4 1MiB 100%
partprobe /dev/vda >/dev/null 2>&1 || true
udevadm settle >/dev/null 2>&1 || true
mkfs.ext4 -F -L oldroot /dev/vda1 >/dev/null
mkdir -p /mnt/oldroot
mount /dev/vda1 /mnt/oldroot
mkdir -p /mnt/oldroot/etc /mnt/oldroot/lib64
cp /etc/os-release /mnt/oldroot/etc/os-release
sed -i 's/^NAME=.*/NAME="Old Linux"/; s/^PRETTY_NAME=.*/PRETTY_NAME="Old Linux"/' \
    /mnt/oldroot/etc/os-release
cp /lib64/ld-linux-x86-64.so.2 /mnt/oldroot/lib64/ 2>/dev/null || true
printf 'UUID=%s / ext4 defaults 0 1\n' "$(blkid -s UUID -o value /dev/vda1)" \
    > /mnt/oldroot/etc/fstab
sync
umount /mnt/oldroot
lsblk -o NAME,SIZE,LABEL,TYPE /dev/vda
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
    page_capture 4-partition-replace

    # Calamares 3.4.3 draws no partition names in the replace view: the
    # "Current:" bar is the partition view, and its leftmost segment is the
    # first partition (/dev/vda1, the fake oldroot).
    local label selected=no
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

    # The first text field sits just below the "What is your name?" label; the
    # rest of the page is filled with Tab (Calamares pre-fills the login name,
    # so select-all before typing it).
    local name_xy name_x name_y
    name_xy=$(gui_find "your name") || { echo "No full name field found"; return 1; }
    read -r name_x name_y <<< "$name_xy"
    echo "Full name label at $name_x,$name_y; clicking the field at $name_x,$((name_y + 30))"
    gui_click_xy "$name_x" "$((name_y + 30))"
    sleep 1
    gui_type "Test User"
    gui_key Tab
    gui_key ctrl+a
    gui_type "tester"
    gui_key Tab
    gui_key ctrl+a
    gui_type "spacedtest"
    gui_key Tab
    gui_type "spacedtest1"
    gui_key Tab
    gui_type "spacedtest1"
    sleep 1
    page_capture 8-users-filled

    click_next
    # The summary page is the only page that talks about mount points and the
    # boot loader. OCR reads "boot loader" as two words, so match on words.
    if ! gui_wait "mount point" 60 && ! gui_wait "boot loader" 60; then
        page_capture 9-summary-missing
        echo "The summary page did not appear"
        return 1
    fi
    page_capture 9-summary
    return 0
}

capture_session_logs() {
    # shellcheck disable=SC2016  # the $f loop runs in the guest
    guest_ssh 'for f in /root/.cache/calamares/session.log /home/user/.cache/calamares/session.log; do
        if [ -f "$f" ]; then echo "== $f =="; tail -200 "$f"; fi
    done' > "$OUT/session-failed.log" 2>&1 || true
}

# Walk the installer (with retries), start it with Alt+I, confirm the dialog
# and wait for the finished page. Returns 0 on success, 1 on a failed install,
# 2 when the installer could not be driven or did not finish in time.
run_install() {
    # The install takes many minutes; a blank or DPMS-blanked screen would
    # blind the OCR.
    gui_x xset s off -dpms >/dev/null 2>&1 || true
    echo "Screen geometry: $(gui_x xdotool getdisplaygeometry 2>/dev/null || echo unknown)"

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
        echo "The installer could not be driven to the summary page after $WALK_TRIES attempts" >&2
        return 2
    fi

    # The summary page's Install button is Alt+I: the sidebar also contains the
    # word "Install", so clicking the first OCR match would hit the sidebar.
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
            capture_session_logs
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
        # Fallback if the finished page heading is not readable: the exec page
        # has a "Toggle log" button, the finished page has a restart button.
        if ! gui_find "Toggle log" >/dev/null 2>&1 && gui_find "Restart" >/dev/null 2>&1; then
            finished=yes
            break
        fi
        echo "Installing ($((SECONDS - started))s/${INSTALL_TIMEOUT}s)"
        sleep 15
    done
    page_capture 11-finished
    if [ "$failed" = yes ]; then
        capture_session_logs
        echo "Calamares reported a failed installation; see $OUT/session-failed.log" >&2
        return 1
    fi
    if [ "$finished" != yes ]; then
        echo "The installer did not finish within ${INSTALL_TIMEOUT}s" >&2
        return 2
    fi
    return 0
}