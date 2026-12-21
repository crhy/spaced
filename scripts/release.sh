#!/bin/bash
# The one release command (issue #450): `make release VERSION=<month.year[.n]>`
# runs this script. It performs every build step and gate the previous release
# ran, in order, for any version: the previous release is derived from the
# newest v* git tag, never hard-coded, and no version literal appears in this
# file. DRY_RUN=1 prints every step without building or touching anything.
# VDI=1 adds the optional try-out VDI image after the gates and rewrites its
# .sha256 to hold the bare file name. Root steps run through the Makefile's
# ROOT_RUN='sudo -A' with an askpass helper that prints $SPACED_SUDO_PW from
# this process's environment (temp file, mode 0700, removed on exit; the
# password is never written anywhere else). Build-step failures (checks, tests,
# lb-build) stop the run; gate failures are counted and the run continues so
# one run reports every gate. Nothing is published here: publication stays a
# separate, manual step.
# The script is sourceable (main runs only when it is executed) so its tests
# can drive setup_askpass/teardown_askpass without running a release.
set -uo pipefail

ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)

DRY=0
VDI_ON=0
LOG=''
ISO=''
PREV=''
STATUS_FILES=''
fails=0

usage() {
    echo "usage: make release VERSION=<month.year[.n]> [DRY_RUN=1] [VDI=1]" >&2
}

die() {
    echo "$@" >&2
    exit 2
}

say() {
    echo "$(date '+%F %T') $*"
    if [ -n "$LOG" ]; then
        echo "$(date '+%F %T') $*" >> "$LOG"
    fi
}

finish() {
    say "release $VERSION: $fails failed"
    exit "$1"
}

# The askpass helper prints $SPACED_SUDO_PW from the environment into sudo -A;
# the temp file is mode 0700 and removed when the run exits. The password is
# never written anywhere else. DRY_RUN never calls this (it runs nothing).
setup_askpass() {
    [ -n "${SPACED_SUDO_PW:-}" ] || { echo 'set SPACED_SUDO_PW for this run' >&2; return 1; }
    ASKPASS_FILE=$(mktemp)
    printf '#!/bin/sh\nprintf "%%s\\n" "$SPACED_SUDO_PW"\n' > "$ASKPASS_FILE"
    chmod 700 "$ASKPASS_FILE"
    export SUDO_ASKPASS="$ASKPASS_FILE" SPACED_SUDO_PW
    trap teardown_askpass EXIT
}

teardown_askpass() {
    if [ -n "${ASKPASS_FILE:-}" ]; then
        rm -f "$ASKPASS_FILE"
    fi
}

# A build step: its failure stops the run (nothing after it can be trusted).
run_build() {
    local desc=$1
    shift
    say "STEP: $desc"
    if [ "$DRY" = 1 ]; then
        say "DRY_RUN: would run: $*"
        return 0
    fi
    if "$@" >> "$LOG" 2>&1; then
        say "PASS: $desc"
    else
        fails=$((fails + 1))
        say "FAIL: $desc"
        finish 1
    fi
}

# A gate: its failure is counted and the run continues, so one run reports
# every gate.
run_gate() {
    local desc=$1
    shift
    say "STEP: $desc"
    if [ "$DRY" = 1 ]; then
        say "DRY_RUN: would run: $*"
        return 0
    fi
    "$@" >> "$LOG" 2>&1
    local rc=$?
    if [ "$rc" -eq 0 ]; then
        say "PASS: $desc"
    else
        fails=$((fails + 1))
        say "FAIL: $desc (exit $rc)"
    fi
}

# vbox-smoke-default exits 3 when Compiz cannot start on VirtualBox's own
# controller (#218): recorded, not counted as a failure, not hidden.
run_vbox_default() {
    say "STEP: vbox-smoke-default"
    if [ "$DRY" = 1 ]; then
        say "DRY_RUN: would run: make vbox-smoke-default ROOT_RUN=sudo -A"
        return 0
    fi
    make vbox-smoke-default ROOT_RUN='sudo -A' >> "$LOG" 2>&1
    local rc=$?
    if [ "$rc" -eq 0 ]; then
        say "PASS: vbox-smoke-default"
    elif [ "$rc" -eq 3 ]; then
        say "RECORDED: vbox-smoke-default exit 3 (Compiz cannot start on VirtualBox's own controller, #218; not a failure)"
    else
        fails=$((fails + 1))
        say "FAIL: vbox-smoke-default (exit $rc)"
    fi
}

# The optional try-out VDI image (VDI=1), after the gates. Its .sha256 must
# hold the bare file name, not the local path the build recorded.
run_vdi() {
    [ "$VDI_ON" = 1 ] || return 0
    say "STEP: vdi (optional try-out image)"
    if [ "$DRY" = 1 ]; then
        say "DRY_RUN: would run: bash scripts/vm/build-tryout-vdi.sh $ISO"
        say "DRY_RUN: would rewrite its .sha256 with the bare file name"
        return 0
    fi
    if [ ! -f scripts/vm/build-tryout-vdi.sh ]; then
        fails=$((fails + 1))
        say "FAIL: vdi (scripts/vm/build-tryout-vdi.sh is not on this branch; it lives on strata/sp-vdi-spaced-tryout-image)"
        return 0
    fi
    bash scripts/vm/build-tryout-vdi.sh "$ISO" >> "$LOG" 2>&1
    local rc=$?
    if [ "$rc" -ne 0 ]; then
        fails=$((fails + 1))
        say "FAIL: vdi (exit $rc)"
        return 0
    fi
    local out=${SPACED_VDI_WORK:-/media/rhy/data/spaced-vdi}
    local base="spaced-linux-$VERSION-amd64.vdi.xz"
    if [ ! -f "$out/$base.sha256" ]; then
        fails=$((fails + 1))
        say "FAIL: vdi ($out/$base.sha256 was not written)"
        return 0
    fi
    if (cd "$out" && sha256sum "$base" > "$base.sha256"); then
        say "PASS: vdi (.sha256 rewritten with the bare file name)"
    else
        fails=$((fails + 1))
        say "FAIL: vdi (cannot rewrite $out/$base.sha256)"
    fi
}

main() {
    cd "$ROOT" || die "cannot enter $ROOT"

    local requested=${VERSION:-}
    local dry_run=${DRY_RUN:-}
    local vdi=${VDI:-}

    [ -n "$requested" ] || { usage; exit 2; }
    [[ $requested =~ ^([1-9]|1[0-2])\.[0-9]{2}(\.[0-9]+)?$ ]] ||
        die "invalid VERSION '$requested' (expected month.year[.n])"
    [ -r VERSION ] || die "cannot read the VERSION file"
    local file_version
    file_version=$(<VERSION)
    file_version=${file_version//[[:space:]]/}
    [ "$file_version" = "$requested" ] ||
        die "VERSION '$requested' does not match the VERSION file ('$file_version'); bump the release files first"
    VERSION=$requested

    { [ -n "$dry_run" ] && [ "$dry_run" != 0 ]; } && DRY=1
    { [ -n "$vdi" ] && [ "$vdi" != 0 ]; } && VDI_ON=1

    ISO="$ROOT/build/iso/spaced-linux-$VERSION-amd64.iso"

    # The previous release is the newest v* git tag, derived, never hard-coded.
    local prev_tag
    prev_tag=$(git tag --list 'v*' --sort=-v:refname 2>/dev/null | head -1)
    [ -n "$prev_tag" ] || die "no v* git tag found; cannot derive the previous release"
    PREV=${prev_tag#v}

    STATUS_FILES=$(ls build/upgrade-status/*.status 2>/dev/null | tr '\n' ' ')
    STATUS_FILES=${STATUS_FILES% }

    if [ "$DRY" = 1 ]; then
        LOG=''
    else
        mkdir -p build || exit 2
        LOG="build/release-$VERSION.log"
        : > "$LOG"
        setup_askpass || exit 1
    fi

    say "release $VERSION start ($(git rev-parse --short HEAD 2>/dev/null) on $(git branch --show-current 2>/dev/null))"

    # Step 1: source checks and the test suite.
    run_build "check.sh" bash scripts/check.sh
    run_build "tests" env PYTHONDONTWRITEBYTECODE=1 python3 -m pytest -q -p no:cacheprovider tests

    # Step 2: clean and build the ISO and its checksum.
    run_gate "clean" make clean ROOT_RUN='sudo -A'
    run_build "lb-build" make lb-build ROOT_RUN='sudo -A'
    # The APT candidate right after the ISO: a rebuilt package whose bytes differ
    # from the published package of the same version stops the run here, in
    # minutes, not after every VM gate.
    run_build "apt-repo" make apt-repo ROOT_RUN='sudo -A'
    if [ "$DRY" = 0 ]; then
        say "ISO: $(ls -la "$ISO" 2>&1)"
        say "sha256: $(cat "$ISO.sha256" 2>&1)"
    fi

    # The host-level printing regression gate (issue #495, follow-up to #455)
    # runs against a scratch CUPS with simulated driverless printers: no VM, a
    # few minutes, and it skips honestly where CUPS is missing. A printing
    # regression is proved here, in minutes, before the VM gates spend the hour.
    run_gate "printing-gate" bash scripts/printing-gate.sh

    # Step 3: KVM BIOS and UEFI boots, then the two-machine network-services gate.
    run_gate "iso-smoke-kvm" make iso-smoke-kvm ROOT_RUN='sudo -A'
    run_gate "iso-smoke-kvm-efi" make iso-smoke-kvm-efi ROOT_RUN='sudo -A'
    # The live image as the desktop user sees it: versions, leftovers, and
    # (#496) that nothing in the user's home belongs to root and Flatpak runs.
    # A release once shipped with every Flatpak broken because no gate ran
    # flatpak as the user.
    run_gate "live-checks" bash scripts/vm/qemu/live-checks.sh "$ISO"
    run_gate "network-services-gate" make network-services-gate ROOT_RUN='sudo -A'

    # Step 4: VirtualBox smokes on VBoxSVGA and on VirtualBox's own controller.
    run_gate "vbox-smoke" make vbox-smoke ROOT_RUN='sudo -A'
    run_vbox_default

    # Step 5: the published-upgrade network gate from the previous release,
    # against the APT candidate built in step 2. 8192 MiB (6144 ran out writing an initramfs once): the live
    # overlay cannot hold the new kernel's initramfs.
    # The gate script directly: its make target depends on apt-repo again, which
    # refuses the spaced-apt checkout the first apt-repo run just left changed.
    run_gate "published-upgrade-network-gate" env SPACED_NETWORK_VM_RAM=8192 \
        SPACED_UPGRADE_BASE_VERSION="$PREV" \
        scripts/vm/qemu/published-upgrade-network-gate.sh "$ROOT/spaced-apt"

    # Step 6: installed-system gates on the built ISO.
    run_gate "install-encrypted" bash scripts/vm/qemu/install-encrypted.sh "$ISO"
    run_gate "install-reuse-home" bash scripts/vm/qemu/install-reuse-home.sh "$ISO"
    # Desktop mode: the SSH/su probe is not the graphical seat, so polkit rightly
    # refuses it (see the reboot-loop notes in docs/); the gate presses MATE's Restart.
    run_gate "reboot-loop" env SPACED_REBOOT_TRIGGER=desktop bash scripts/vm/qemu/reboot-loop.sh "$ISO" 5
    # Issue #424 / task r1262d: boot the built ISO twice and fail when any
    # singleton daemon in config/singleton-processes.txt runs more than once,
    # so a duplicate background process can never ship again.
    run_gate "idle-duplicates-gate" bash scripts/vm/qemu/idle-duplicates-gate.sh "$ISO"
    # crhy/spaced#449 items 2-3: update -> undo must restore the exact package
    # set, and a kernel that does not boot must fall back on its own.
    run_gate "undo-update-gate" bash scripts/vm/qemu/undo-update-gate.sh "$ISO"
    run_gate "boot-fallback-gate" bash scripts/vm/qemu/boot-fallback-gate.sh "$ISO"

    run_vdi

    if [ "$fails" -gt 0 ]; then
        finish 1
    fi
    finish 0
}

if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then
    main "$@"
fi