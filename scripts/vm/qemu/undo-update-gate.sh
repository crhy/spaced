#!/bin/bash
# Spaced issue #449 part 4: "Undo last update" must put a system back exactly
# where the update found it. This gate proves that on the real installed system.
#
# It drives the REAL installer in a VM (scripts/vm/qemu/installed-system.sh:
# QMP screenshots + tesseract OCR + xdotool over SSH), boots the installed disk
# alone, and then:
#   * serves a throwaway package (spaced-gate-probe) from a local file:// APT
#     repository built on the host, so the "update" needs no Devuan mirror,
#   * installs probe 1.0, records the full dpkg-query -W list (the state the
#     update's restore point will capture), runs the shipped Spaced Update
#     helper's upgrade path (spaced-update-helper apt-install), which must take
#     a Timeshift restore point and install probe 1.1,
#   * asks the helper for the newest marked snapshot (undo-plan) and restores
#     it (undo-apply), reboots, and requires probe 1.0 again (dpkg version and
#     the version marker file the probe ships), plus a full dpkg-query -W list
#     identical to the pre-update list,
#   * then arms the probe's slow postinst hook, starts a second update and kills
#     its process group once dpkg reaches the configuring state, requires the
#     interrupted system to still have a restore point taken before the kill,
#     and undoes that interrupted update the same way: undo-plan, undo-apply,
#     reboot, and the same "exactly where the update found it" requirements.
#
# The installed disk has no way in on its own: the installer purges openssh-server
# from it and the Calamares cleanup module (shellprocess@spaced-cleanup.conf)
# locks root. The library's prepare_installed_ssh rebuilds the server and unlocks
# root in the live session before the first boot.
set -euo pipefail

usage() {
    cat >&2 <<'USAGE'
Usage: undo-update-gate.sh ISO

Install the release ISO into a fresh 25G virtio disk with the real Calamares
installer, boot the installed disk alone, and check that the Spaced Update
"undo last update" path restores the system exactly:

  1. build spaced-gate-probe 1.0 and 1.1 on the host and serve them from a
     file:// APT repository copied into the guest (no mirror access needed),
  2. install probe 1.0 and record the installed dpkg-query -W list,
  3. run /usr/lib/spaced-linux/spaced-update-helper apt-install
     spaced-gate-probe, which must create a restore point and install 1.1,
  4. undo-plan the newest marked snapshot and undo-apply it,
  5. reboot and require probe 1.0 and an unchanged dpkg-query -W list,
  6. arm the probe's slow postinst hook, run a second update and kill it once
     dpkg is configuring, then undo that interrupted update the same way and
     require the same restored state again.

SPACED_UNDO_CYCLES=N repeats steps 2-5 (update, undo, reboot, verify) N times
on the same installed system before step 6 (#660); every cycle also requires
every file under /home to be unchanged (sha256, caches excluded). With N > 1
the first failed cycle ends the run.

Exit codes: 0 = PASS, 1 = FAIL, 2 = could not run.
Artifacts: build/vm-tests/undo-update/<iso-name>/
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

SSH_PORT=${SPACED_UNDO_VM_SSH_PORT:-2234}
VNC_DISPLAY=${SPACED_QEMU_VNC_DISPLAY:-47}
RAM=${SPACED_QEMU_RAM:-4096}
CPUS=${SPACED_QEMU_CPUS:-4}
ROOT_PASSWORD=${SPACED_LIVE_ROOT_PASSWORD:-spaced}
BOOT_TIMEOUT=${SPACED_ISO_BOOT_TIMEOUT:-300}
DESKTOP_TIMEOUT=${SPACED_DESKTOP_TIMEOUT:-180}
INSTALL_TIMEOUT=${SPACED_INSTALL_TIMEOUT:-2400}
DISK_BOOT_TIMEOUT=${SPACED_INSTALLED_BOOT_TIMEOUT:-420}
FIRST_BOOT_SNAPSHOT_TIMEOUT=${SPACED_FIRST_BOOT_SNAPSHOT_TIMEOUT:-1200}
SERVE_TIMEOUT=${SPACED_UNDO_SERVE_TIMEOUT:-600}
UPDATE_TIMEOUT=${SPACED_UNDO_UPDATE_TIMEOUT:-1800}
UNDO_TIMEOUT=${SPACED_UNDO_APPLY_TIMEOUT:-2400}
CYCLES=${SPACED_UNDO_CYCLES:-1}
# The interrupted update must be caught while dpkg is configuring; the wait
# covers the helper's apt-get update, its restore point and the unpack before
# that state is reachable, exactly like UPDATE_TIMEOUT.
INTERRUPT_TIMEOUT=${SPACED_UNDO_INTERRUPT_TIMEOUT:-1800}
POLL=${SPACED_VM_POLL:-5}
GUI_SCALE=${SPACED_GUI_SCALE:-2}
DISK_SIZE=${SPACED_UNDO_DISK_SIZE:-25G}
WALK_TRIES=${SPACED_UNDO_WALK_TRIES:-3}
PROBE_PACKAGE=spaced-gate-probe
PROBE_OLD=1.0
PROBE_NEW=1.1
# The probe's postinst sleeps only while this trigger exists in the guest, so
# the ordinary update configures at once and only the interrupted one stalls.
SLOW_POSTINST_TRIGGER=/var/tmp/spaced-gate-slow-postinst
# The probe ships its version here too; after an undo this file must again read
# the old version, which is direct evidence the restore replaced file contents
# and not only the dpkg database.
PROBE_MARKER=/usr/lib/spaced-linux/spaced-gate-probe-version
# The helper's own success line after take_restore_point (SNAPSHOT_MARKER is
# 'Spaced update:' in the snapshot comment); the gate greps for it to prove the
# restore point really was taken before the upgrade.
RESTORE_POINT_LINE='A restore point was taken before the update.'
HELPER=/usr/lib/spaced-linux/spaced-update-helper
GUEST_REPO=/var/tmp/spaced-gate-probe

ISO_NAME=${ISO##*/}
ISO_NAME=${ISO_NAME%.iso}
OUT=${SPACED_UNDO_DIR:-$PROJECT_ROOT/build/vm-tests/undo-update/$ISO_NAME}

for value in "$SSH_PORT" "$VNC_DISPLAY" "$RAM" "$CPUS" "$BOOT_TIMEOUT" \
             "$DESKTOP_TIMEOUT" "$INSTALL_TIMEOUT" "$DISK_BOOT_TIMEOUT" \
             "$FIRST_BOOT_SNAPSHOT_TIMEOUT" "$SERVE_TIMEOUT" "$UPDATE_TIMEOUT" \
             "$UNDO_TIMEOUT" "$INTERRUPT_TIMEOUT" "$POLL" "$GUI_SCALE" "$WALK_TRIES" "$CYCLES"; do
    [[ "$value" =~ ^[0-9]+$ ]] || { echo "Invalid numeric VM setting: $value" >&2; exit 2; }
done
for tool in qemu-system-x86_64 qemu-img sshpass ssh python3 tesseract \
            dpkg-deb dpkg-scanpackages tar gzip xz; do
    command -v "$tool" >/dev/null || { echo "$tool is required for the undo-update gate" >&2; exit 2; }
done
if [ ! -e /dev/kvm ]; then
    echo "This gate needs KVM (/dev/kvm): a full install and restore must run at real speed" >&2
    exit 2
fi

mkdir -p "$OUT"
OUT=$(cd "$OUT" && pwd)
PAGES="$OUT/pages"
DISK="$OUT/disk.qcow2"
QMP_SOCKET="$OUT/qmp.sock"
WORK="$OUT/probe"
REPO="$WORK/repo"
rm -rf "$WORK" "$DISK" "$QMP_SOCKET" "$OUT/qemu-live.log" "$OUT/qemu-disk.log" \
       "$OUT/session-failed.log" "$OUT/packages-before.txt" \
       "$OUT/packages-after-update.txt" "$OUT/packages-after-undo.txt" \
       "$OUT/packages-after-interrupted-undo.txt" "$OUT/packages.diff" \
       "$OUT/interrupt.log"
mkdir -p "$WORK/pool" "$PAGES" "$OUT/screens"

export SPACED_VM_SSH_PORT="$SSH_PORT"
export SPACED_VM_QMP_SOCKET="$QMP_SOCKET"
export SPACED_LIVE_ROOT_PASSWORD="$ROOT_PASSWORD"
export SPACED_GUI_DIR="$OUT/screens"
export SPACED_GUI_SCALE="$GUI_SCALE"

# shellcheck source=installed-system.sh
. "$SCRIPT_DIR/installed-system.sh"

# ---------------------------------------------------------------------------
# The throwaway update: two versions of one package in a local file:// repo.
# ---------------------------------------------------------------------------

# BEGIN PROBE BUILDER (extracted and run by tests/test_undo_update_gates.py)
build_probe_deb() {
    # build_probe_deb WORK POOLDIR VERSION
    local work=$1 pooldir=$2 version=$3 pkgdir
    pkgdir="$work/pkg-$PROBE_PACKAGE"
    rm -rf "$pkgdir"
    install -d -m 0755 "$pkgdir/DEBIAN" "$pkgdir/usr/lib/spaced-linux"
    cat > "$pkgdir/DEBIAN/control" <<CTRL
Package: spaced-gate-probe
Version: $version
Section: utils
Priority: optional
Architecture: amd64
Maintainer: Spaced Linux <spaced-linux@example.invalid>
Description: Throwaway probe for the installed-system VM gates
 Upgraded and undone by scripts/vm/qemu/undo-update-gate.sh; it ships no
 code and exists only to give APT and dpkg-query a version to compare.
CTRL
    printf '%s\n' "$version" > "$pkgdir/usr/lib/spaced-linux/spaced-gate-probe-version"
    chmod 0644 "$pkgdir/usr/lib/spaced-linux/spaced-gate-probe-version"
    # dpkg keeps a deb member's mtime and the undo restore's rsync quick check
    # skips files whose size and mtime both match, so two probe versions built
    # in the same second would leave the newer marker in place after an undo.
    # Pin each version's marker to its own deterministic mtime so the restore
    # always rewrites it.
    touch -d "@$((1767225600 + 10#${version##*.} * 86400))" \
        "$pkgdir/usr/lib/spaced-linux/spaced-gate-probe-version"
    # The interrupted-update phase arms a slow configure by creating the trigger
    # in the guest before its update; an ordinary update leaves it absent and
    # configures at once. The bounded sleep only has to outlast the gate's kill,
    # which lands within seconds of dpkg reaching the configuring state.
    cat > "$pkgdir/DEBIAN/postinst" <<'POSTINST'
#!/bin/sh
set -e
if [ -e /var/tmp/spaced-gate-slow-postinst ]; then
    sleep 300
fi
exit 0
POSTINST
    chmod 0755 "$pkgdir/DEBIAN/postinst"
    dpkg-deb --build --root-owner-group "$pkgdir" "$pooldir/spaced-gate-probe_${version}_amd64.deb"
}

build_probe_repo() {
    # build_probe_repo WORK POOLDIR REPODIR
    # A flat repository (Packages next to the .debs, referenced as "file://DIR ./")
    # is the one form this APT accepts unsigned with [trusted=yes]; a dists/
    # tree needs a signed Release, which a throwaway gate repository must not
    # carry a key for.
    local work=$1 pooldir=$2 repo=$3
    rm -rf "$repo"
    install -d -m 0755 "$repo"
    cp "$pooldir"/*.deb "$repo/"
    # --multiversion keeps both probe versions in Packages: without it only the
    # newer one is indexed and the guest could not install 1.0 at all.
    ( cd "$repo" && dpkg-scanpackages --multiversion . /dev/null > Packages )
    ( cd "$repo" && gzip -9kf Packages && xz -9kf Packages )
}
# END PROBE BUILDER

# Run a guest script detached and wait for its exit status, so a multi-minute
# Timeshift restore cannot be lost to a dropped SSH connection. The guest's
# output is saved to $OUT/<name>.log and its status to $OUT/<name>.status.
run_guest_job() {
    local name=$1 timeout=$2 script=$3
    local glog="/root/spaced-gate-$name.log" gstatus="/root/spaced-gate-$name.status"
    local code started=$SECONDS
    : > "$OUT/$name.log"
    guest_ssh "cat > /root/spaced-gate-$name.sh" <<< "$script"
    guest_ssh "setsid sh -c 'bash /root/spaced-gate-$name.sh > $glog 2>&1; printf %s \$? > $gstatus' < /dev/null > /dev/null 2>&1 &"
    while (( SECONDS - started < timeout )); do
        code=$(guest_ssh "cat $gstatus 2>/dev/null" 2>/dev/null || true)
        if [[ "$code" =~ ^[0-9]+$ ]]; then
            guest_ssh "cat $glog 2>/dev/null" > "$OUT/$name.log" 2>&1 || true
            printf '%s\n' "$code" > "$OUT/$name.status"
            if [ "$code" -eq 0 ]; then
                return 0
            fi
            echo "$name exited with status $code; see $OUT/$name.log" >&2
            return 1
        fi
        echo "$name running ($((SECONDS - started))s/${timeout}s)"
        sleep "$POLL"
    done
    echo "$name did not finish within ${timeout}s" >&2
    return 124
}

# Timeshift 26.11.1's scripted restore ends in a reboot ("System will reboot
# after files are restored"), so a successful undo kills its own helper before
# the wrapper can record an exit status: the status file run_guest_job waits
# for never appears and the job would burn its whole timeout. The reboot is
# therefore the success signal here; a status file still wins if the helper
# exits on its own (a failed restore, or a timeshift that does not reboot).
# The caller reads $UNDO_APPLY_REBOOTED and skips its own reboot.
run_undo_apply_job() {
    local name=$1 timeout=$2 script=$3
    local glog="/root/spaced-gate-$name.log" gstatus="/root/spaced-gate-$name.status"
    local code boot boot_before started
    : > "$OUT/$name.log"
    boot_before=$(read_boot_id || true)
    guest_ssh "cat > /root/spaced-gate-$name.sh" <<< "$script"
    guest_ssh "setsid sh -c 'bash /root/spaced-gate-$name.sh > $glog 2>&1; printf %s \$? > $gstatus' < /dev/null > /dev/null 2>&1 &"
    started=$SECONDS
    while (( SECONDS - started < timeout )); do
        code=$(guest_ssh "cat $gstatus 2>/dev/null" 2>/dev/null || true)
        if [[ "$code" =~ ^[0-9]+$ ]]; then
            guest_ssh "cat $glog 2>/dev/null" > "$OUT/$name.log" 2>&1 || true
            printf '%s\n' "$code" > "$OUT/$name.status"
            if [ "$code" -eq 0 ]; then
                return 0
            fi
            echo "$name exited with status $code; see $OUT/$name.log" >&2
            return 1
        fi
        boot=$(read_boot_id || true)
        if [ -n "$boot" ] && [ -n "$boot_before" ] && [ "$boot" != "$boot_before" ]; then
            echo "$name rebooted the guest into the restored system"
            guest_ssh "cat $glog 2>/dev/null" > "$OUT/$name.log" 2>&1 || true
            if wait_for_reboot "$boot_before" "$DISK_BOOT_TIMEOUT"; then
                UNDO_APPLY_REBOOTED=yes
                return 0
            fi
            echo "$name rebooted but the guest did not come back" >&2
            return 1
        fi
        echo "$name running ($((SECONDS - started))s/${timeout}s)"
        sleep "$POLL"
    done
    echo "$name did not finish within ${timeout}s" >&2
    return 124
}

packages_list() {
    guest_ssh "dpkg-query -W -f='\${Package} \${Version} \${db:Status-Status}\n'" \
        | LC_ALL=C sort
}

probe_version() {
    guest_ssh "dpkg-query -W -f='\${Version}' $PROBE_PACKAGE" | tr -d '[:space:]'
}

probe_marker() {
    guest_ssh "cat $PROBE_MARKER" 2>/dev/null | tr -d '[:space:]'
}

probe_status() {
    guest_ssh "dpkg-query -W -f='\${db:Status-Status}' $PROBE_PACKAGE 2>/dev/null" \
        | tr -d '[:space:]'
}

echo "Starting the undo-update gate on $ISO ($RAM MiB, $CPUS CPUs, SSH 127.0.0.1:$SSH_PORT)"
echo "Artifacts: $OUT"

# ---------------------------------------------------------------------------
# 1. Install the release ISO into a fresh disk.
# ---------------------------------------------------------------------------
if ! qemu-img create -f qcow2 "$DISK" "$DISK_SIZE" > "$OUT/qemu-img.log" 2>&1; then
    echo "Could not create $DISK; see $OUT/qemu-img.log" >&2
    exit 2
fi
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
# 2. Boot the installed disk and let its first-boot snapshot finish.
# ---------------------------------------------------------------------------
start_disk "$OUT/qemu-disk-serial-1.log"
if ! wait_for_ssh "$DISK_BOOT_TIMEOUT"; then
    echo "The installed system never offered SSH within ${DISK_BOOT_TIMEOUT}s; see $OUT/qemu-disk.log" >&2
    exit 2
fi
echo "Installed system is up: boot_id=$(read_boot_id)"
if ! wait_for_first_boot_snapshot "$FIRST_BOOT_SNAPSHOT_TIMEOUT"; then
    echo "The first-boot snapshot did not finish; its Timeshift lock would race the update's restore point" >&2
    exit 2
fi

# The gate drives the checkout's helper. A release ISO built before the undo
# modes merged ships a helper without them, so when the installed one lacks
# undo-plan, push the file under test (and the APT guard it names, in case the
# ISO predates that too) into the guest. A release ISO already carries the same
# bytes, and then the shipped helper is used untouched. The undo modes stay
# authorized through the same polkit exec path, so no rule change is needed.
HELPER_SOURCE="the ISO's own"
if ! guest_ssh "grep -q 'undo-plan' $HELPER" 2>/dev/null; then
    echo "The installed helper has no undo modes; pushing the checkout's helper into the guest"
    require_file "$PROJECT_ROOT/overlays/usr/lib/spaced-linux/spaced-update-helper" \
        "The checkout's update helper"
    tar -C "$PROJECT_ROOT/overlays/usr/lib/spaced-linux" -cf - \
        spaced-update-helper spaced-update-apt-guard |
        guest_ssh "cat > /root/spaced-gate-push.tar &&
            rm -rf /root/push && mkdir -p /root/push &&
            tar -C /root/push -xf /root/spaced-gate-push.tar &&
            install -m 0755 -o root -g root /root/push/spaced-update-helper $HELPER &&
            install -m 0755 -o root -g root /root/push/spaced-update-apt-guard /usr/lib/spaced-linux/spaced-update-apt-guard &&
            rm -rf /root/push /root/spaced-gate-push.tar"
    if ! guest_ssh "grep -q 'undo-plan' $HELPER" 2>/dev/null; then
        echo "FAIL: the checkout's helper could not be installed into the guest" >&2
        exit 2
    fi
    HELPER_SOURCE="the checkout's, pushed into the guest"
fi
echo "Update helper under test: $HELPER_SOURCE"

# ---------------------------------------------------------------------------
# 3. Serve the probe repository and install probe 1.0.
# ---------------------------------------------------------------------------
build_probe_deb "$WORK" "$WORK/pool" "$PROBE_OLD"
build_probe_deb "$WORK" "$WORK/pool" "$PROBE_NEW"
build_probe_repo "$WORK" "$WORK/pool" "$REPO"
# The archive carries the repository's contents, not its host directory name,
# so it lands in GUEST_REPO whatever the host called the directory.
tar -C "$REPO" -cf - . |
    guest_ssh "rm -rf $GUEST_REPO && install -d -m 0755 $GUEST_REPO &&
        tar -C $GUEST_REPO -xf -"
echo "Probe repository copied into the guest at $GUEST_REPO"

# The installed system must not reach a Devuan mirror: the helper runs
# "apt-get update" with Error-Mode=any before its plan, so every source has to
# resolve. The real sources are moved aside, not deleted.
SERVE=$(cat <<SERVE
set -e
install -d -m 0700 /root/spaced-gate-apt-backup/list.d
if [ -f /etc/apt/sources.list ]; then
    mv /etc/apt/sources.list /root/spaced-gate-apt-backup/sources.list
fi
if [ -d /etc/apt/sources.list.d ]; then
    for entry in /etc/apt/sources.list.d/*; do
        if [ -e "\$entry" ]; then
            mv "\$entry" /root/spaced-gate-apt-backup/list.d/
        fi
    done
fi
install -d -m 0755 /etc/apt/sources.list.d
printf 'deb [trusted=yes] file://$GUEST_REPO ./\n' > /etc/apt/sources.list.d/spaced-gate.list
apt-get update
apt-get install -y --no-install-recommends spaced-gate-probe=$PROBE_OLD
printf 'PROBE_VERSION=%s\n' "\$(dpkg-query -W -f='\${Version}' $PROBE_PACKAGE)"
SERVE
)
if ! run_guest_job serve "$SERVE_TIMEOUT" "$SERVE"; then
    echo "The probe repository could not be served or probe $PROBE_OLD could not be installed" >&2
    exit 2
fi
echo "Probe $PROBE_OLD installed from the local repository"

# The comparison list is captured here, after probe 1.0 is installed and before
# the update runs: this is exactly the state the update's restore point
# captures, so the list must be identical again after the undo. Capturing it
# earlier (before probe 1.0) would leave the probe package itself in the diff.
packages_list > "$OUT/packages-before.txt"
BEFORE_LINES=$(wc -l < "$OUT/packages-before.txt")
echo "Pre-update package list: $BEFORE_LINES packages"

# Steps 4 and 5 run SPACED_UNDO_CYCLES times (#660) on the same installed
# system: every cycle updates through the real helper, undoes, reboots and must
# find the packages, the probe and every home file exactly as before.
home_sums() {
    guest_ssh "cd /home && find . -xdev -type f ! -path '*/.cache/*' ! -path '*/.local/state/*' \
        ! -name '.xsession-errors*' ! -name '.ICEauthority' ! -name '.Xauthority' -print0 2>/dev/null |
        sort -z | xargs -0 -r sha256sum" 2>/dev/null
}
home_sums > "$OUT/home-before.sha256"
: > "$OUT/packages.diff"
for CYCLE in $(seq 1 "$CYCLES"); do
    C=""
    [ "$CYCLE" -eq 1 ] || C="-c$CYCLE"
    [ "$CYCLES" -eq 1 ] || echo "== update/undo cycle $CYCLE of $CYCLES"
    # ---------------------------------------------------------------------------
    # 4. Update through the shipped helper, then undo it.
    # ---------------------------------------------------------------------------
    UPDATE=$(cat <<UPDATE
    set -e
    $HELPER apt-install $PROBE_PACKAGE
    printf 'PROBE_VERSION=%s\n' "\$(dpkg-query -W -f='\${Version}' $PROBE_PACKAGE)"
UPDATE
    )
    if ! run_guest_job "update$C" "$UPDATE_TIMEOUT" "$UPDATE"; then
        echo "FAIL: the Spaced Update helper did not complete the probe upgrade" >&2
        exit 1
    fi
    if ! grep -qF "$RESTORE_POINT_LINE" "$OUT/update$C.log"; then
        echo "FAIL: the update did not take a restore point (see $OUT/update.log)" >&2
        grep -E 'SPACED_STEP|restore point|Timeshift|E:' "$OUT/update$C.log" | tail -20 >&2 || true
        exit 1
    fi
    UPDATED=$(sed -n 's/^PROBE_VERSION=//p' "$OUT/update$C.log" | tail -1)
    if [ "$UPDATED" = "$PROBE_NEW" ]; then
        pass "the update installed probe $PROBE_NEW"
    else
        fail "the update left probe at '$UPDATED', expected $PROBE_NEW"
    fi
    packages_list > "$OUT/packages-after-update$C.txt"

    if ! run_guest_job "undo-plan$C" 120 "$HELPER undo-plan"; then
        echo "FAIL: undo-plan found no marked update snapshot" >&2
        exit 1
    fi
    SNAPSHOT=$(sed -n 's/^UNDO_SNAPSHOT //p' "$OUT/undo-plan$C.log" | tail -1)
    if [ -z "$SNAPSHOT" ]; then
        echo "FAIL: undo-plan printed no snapshot name" >&2
        cat "$OUT/undo-plan$C.log" >&2
        exit 1
    fi
    echo "Undo snapshot: $SNAPSHOT"

    UNDO_APPLY_REBOOTED=no
    if ! run_undo_apply_job "undo-apply$C" "$UNDO_TIMEOUT" "$HELPER undo-apply $SNAPSHOT"; then
        echo "FAIL: undo-apply did not restore $SNAPSHOT" >&2
        exit 1
    fi

    if [ "$UNDO_APPLY_REBOOTED" = yes ]; then
        echo "The undo rebooted into the restored system itself"
    else
        echo "Rebooting into the restored system"
        BOOT_BEFORE=$(read_boot_id)
        guest_ssh 'reboot' >/dev/null 2>&1 || true
        if ! wait_for_reboot "$BOOT_BEFORE" "$DISK_BOOT_TIMEOUT"; then
            echo "The installed system did not come back after the undo reboot" >&2
            exit 2
        fi
    fi
    echo "Restored system is up: boot_id=$(read_boot_id)"

    # ---------------------------------------------------------------------------
    # 5. The system must be exactly where the update found it.
    # ---------------------------------------------------------------------------
    AFTER=$(probe_version || true)
    if [ "$AFTER" = "$PROBE_OLD" ]; then
        pass "probe is back at $PROBE_OLD after the undo"
    else
        fail "probe version after the undo is '$AFTER', expected $PROBE_OLD"
    fi

    MARKER_AFTER=$(probe_marker || true)
    if [ "$MARKER_AFTER" = "$PROBE_OLD" ]; then
        pass "the probe's version marker file is back at $PROBE_OLD after the undo"
    else
        fail "the probe's version marker file reads '$MARKER_AFTER' after the undo, expected $PROBE_OLD"
    fi

    packages_list > "$OUT/packages-after-undo$C.txt"
    if diff -q "$OUT/packages-before.txt" "$OUT/packages-after-undo$C.txt" >> "$OUT/packages.diff" 2>&1; then
        pass "the full dpkg-query -W list is unchanged after the undo"
    else
        fail "the package list changed after the undo (see $OUT/packages.diff)"
        head -20 "$OUT/packages.diff" | sed 's/^/       | /' || true
    fi

    home_sums > "$OUT/home-after$C.sha256"
    if cmp -s "$OUT/home-before.sha256" "$OUT/home-after$C.sha256"; then
        pass "every home file is unchanged after the undo${C:+ (cycle $CYCLE)}"
    else
        fail "home files changed after the undo${C:+ (cycle $CYCLE)} (see $OUT/home-after$C.sha256)"
    fi
    if [ "$CYCLES" -gt 1 ] && [ "$FAILED" -ne 0 ]; then
        echo "RESULT: FAIL at update/undo cycle $CYCLE of $CYCLES"
        exit 1
    fi
done
[ "$CYCLES" -eq 1 ] || echo "== $CYCLES update/undo cycles passed"

# ---------------------------------------------------------------------------
# 6. The interrupted update: kill the helper while dpkg is configuring the
#    probe, require the restore point taken before that update, then prove the
#    same undo path restores the system from it.
# ---------------------------------------------------------------------------
echo "Arming the probe's slow postinst hook for the interrupted update"
guest_ssh "touch $SLOW_POSTINST_TRIGGER"
guest_ssh 'rm -f /root/spaced-gate-interrupt.pid /root/spaced-gate-interrupt.log'
# The helper runs detached in a session of its own so the gate can kill its
# whole process group -- the helper, its flock parent, apt, dpkg and the
# sleeping postinst -- at once. The recorded pid is that group's leader, written
# by the session-starting shell before it execs the helper.
guest_ssh "setsid sh -c 'echo \$\$ > /root/spaced-gate-interrupt.pid; $HELPER apt-install $PROBE_PACKAGE > /root/spaced-gate-interrupt.log 2>&1' < /dev/null > /dev/null 2>&1 &"
INTERRUPT_PGID=''
for _ in 1 2 3 4 5; do
    INTERRUPT_PGID=$(guest_ssh 'cat /root/spaced-gate-interrupt.pid 2>/dev/null' | tr -d '[:space:]')
    [[ "$INTERRUPT_PGID" =~ ^[0-9]+$ ]] && break
    sleep 1
done
if [[ ! "$INTERRUPT_PGID" =~ ^[0-9]+$ ]]; then
    echo "FAIL: the interrupted update never recorded its process id" >&2
    exit 1
fi
echo "Interrupted update running as process group $INTERRUPT_PGID; waiting for dpkg to reach a configuring state"

interrupted=no
INTERRUPT_DEADLINE=$((SECONDS + INTERRUPT_TIMEOUT))
INTERRUPT_STATUS=''
while (( SECONDS < INTERRUPT_DEADLINE )); do
    INTERRUPT_STATUS=$(probe_status || true)
    case "$INTERRUPT_STATUS" in
        unpacked|half-installed|half-configured)
            interrupted=yes
            break
            ;;
    esac
    # If the helper already exited, it finished or failed on its own; there is
    # nothing left to interrupt and the checks below report that.
    if ! guest_ssh "kill -0 $INTERRUPT_PGID" 2>/dev/null; then
        break
    fi
    sleep 2
done

guest_ssh 'cat /root/spaced-gate-interrupt.log 2>/dev/null' > "$OUT/interrupt.log" 2>&1 || true
if [ "$interrupted" != yes ]; then
    echo "FAIL: the interrupted update never reached a configuring state (probe status '${INTERRUPT_STATUS:-unknown}')" >&2
    tail -20 "$OUT/interrupt.log" >&2 || true
    exit 1
fi

echo "Killing the interrupted update (process group $INTERRUPT_PGID, dpkg status $INTERRUPT_STATUS)"
guest_ssh "kill -TERM -$INTERRUPT_PGID 2>/dev/null || kill -TERM $INTERRUPT_PGID 2>/dev/null || true"
sleep 3
guest_ssh "kill -KILL -$INTERRUPT_PGID 2>/dev/null || kill -KILL $INTERRUPT_PGID 2>/dev/null || true"
sleep 2
guest_ssh 'cat /root/spaced-gate-interrupt.log 2>/dev/null' > "$OUT/interrupt.log" 2>&1 || true

if ! grep -qF "$RESTORE_POINT_LINE" "$OUT/interrupt.log"; then
    echo "FAIL: the interrupted update took no restore point before the kill (see $OUT/interrupt.log)" >&2
    exit 1
fi
pass "the interrupted update took its restore point before the kill"

INTERRUPTED_VERSION=$(probe_version || true)
INTERRUPTED_STATUS=$(probe_status || true)
if [ "$INTERRUPTED_STATUS" != installed ]; then
    pass "the interrupted update left probe $INTERRUPTED_VERSION '$INTERRUPTED_STATUS', not a clean install"
else
    fail "the interrupted update completed anyway (probe $INTERRUPTED_VERSION installed); the kill did not interrupt it"
fi
guest_ssh "rm -f $SLOW_POSTINST_TRIGGER"

if ! run_guest_job undo-plan-int 120 "$HELPER undo-plan"; then
    echo "FAIL: undo-plan found no marked update snapshot after the interrupted update" >&2
    exit 1
fi
SNAPSHOT_INT=$(sed -n 's/^UNDO_SNAPSHOT //p' "$OUT/undo-plan-int.log" | tail -1)
if [ -z "$SNAPSHOT_INT" ]; then
    echo "FAIL: undo-plan printed no snapshot name after the interrupted update" >&2
    cat "$OUT/undo-plan-int.log" >&2
    exit 1
fi
echo "Interrupted-update undo snapshot: $SNAPSHOT_INT"
if [ "$SNAPSHOT_INT" = "$SNAPSHOT" ]; then
    fail "the interrupted update took no restore point of its own (undo-plan returned the earlier snapshot $SNAPSHOT_INT)"
else
    pass "the interrupted update's restore point is its own snapshot ($SNAPSHOT_INT)"
fi

UNDO_APPLY_REBOOTED=no
if ! run_undo_apply_job undo-apply-int "$UNDO_TIMEOUT" "$HELPER undo-apply $SNAPSHOT_INT"; then
    echo "FAIL: undo-apply did not restore $SNAPSHOT_INT" >&2
    exit 1
fi

if [ "$UNDO_APPLY_REBOOTED" = yes ]; then
    echo "The undo rebooted into the restored system itself"
else
    echo "Rebooting into the system restored after the interrupted update"
    BOOT_BEFORE=$(read_boot_id)
    guest_ssh 'reboot' >/dev/null 2>&1 || true
    if ! wait_for_reboot "$BOOT_BEFORE" "$DISK_BOOT_TIMEOUT"; then
        echo "The installed system did not come back after the interrupted update's undo reboot" >&2
        exit 2
    fi
fi
echo "System restored after the interrupted update is up: boot_id=$(read_boot_id)"

AFTER_INT=$(probe_version || true)
if [ "$AFTER_INT" = "$PROBE_OLD" ]; then
    pass "probe is back at $PROBE_OLD after undoing the interrupted update"
else
    fail "probe version after undoing the interrupted update is '$AFTER_INT', expected $PROBE_OLD"
fi

MARKER_AFTER_INT=$(probe_marker || true)
if [ "$MARKER_AFTER_INT" = "$PROBE_OLD" ]; then
    pass "the probe's version marker file is back at $PROBE_OLD after undoing the interrupted update"
else
    fail "the probe's version marker file reads '$MARKER_AFTER_INT' after undoing the interrupted update, expected $PROBE_OLD"
fi

packages_list > "$OUT/packages-after-interrupted-undo.txt"
if diff -q "$OUT/packages-before.txt" "$OUT/packages-after-interrupted-undo.txt" >> "$OUT/packages.diff" 2>&1; then
    pass "the full dpkg-query -W list is unchanged after undoing the interrupted update"
else
    fail "the package list changed after undoing the interrupted update (see $OUT/packages.diff)"
    tail -20 "$OUT/packages.diff" | sed 's/^/       | /' || true
fi

if [ "$FAILED" -eq 0 ]; then
    echo "RESULT: PASS packages=$BEFORE_LINES snapshot=$SNAPSHOT interrupted_snapshot=$SNAPSHOT_INT probe=$PROBE_OLD"
    exit 0
fi
echo "RESULT: FAIL packages=$BEFORE_LINES snapshot=$SNAPSHOT interrupted_snapshot=${SNAPSHOT_INT:-none} probe_after_undo=$AFTER"
exit 1