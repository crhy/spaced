#!/bin/bash
# The one release command (issue #450): `make release VERSION=<month.year[.n]>`
# calls this script as scripts/release.sh VERSION [DRY_RUN=1] [VDI=1]. It runs
# every step and gate the last release ran, in the order recorded in
# docs/release/steps.md, for any version. Version facts (which older releases
# to upgrade from) come only from config/releases.yaml; no version is
# hard-coded here. DRY_RUN=1 prints every step without building anything.
# Root steps run through the Makefile's ROOT_RUN (sudo or pkexec); the driver
# never prompts for a password itself.
set -uo pipefail

ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
cd "$ROOT" || exit 1

usage() {
    echo "usage: make release VERSION=<month.year[.n]> [DRY_RUN=1] [VDI=1]" >&2
}

VERSION=''
DRY_RUN=${DRY_RUN:-}
VDI=${VDI:-}
for arg in "$@"; do
    case $arg in
        DRY_RUN=*) DRY_RUN=${arg#*=} ;;
        DRY_RUN) DRY_RUN=1 ;;
        VDI=*) VDI=${arg#*=} ;;
        VDI) VDI=1 ;;
        -*) usage; exit 2 ;;
        *)
            if [ -n "$VERSION" ]; then usage; exit 2; fi
            VERSION=$arg
            ;;
    esac
done

DRY=0
{ [ -n "$DRY_RUN" ] && [ "$DRY_RUN" != 0 ]; } && DRY=1
VDI_ON=0
{ [ -n "$VDI" ] && [ "$VDI" != 0 ]; } && VDI_ON=1

if [ -z "$VERSION" ]; then usage; exit 2; fi
if ! [[ $VERSION =~ ^([1-9]|1[0-2])\.[0-9]{2}(\.[0-9]+)?$ ]]; then
    echo "invalid version: '$VERSION' (expected month.year or month.year.patch)" >&2
    exit 2
fi

FACTS=$ROOT/config/releases.yaml
[ -r "$FACTS" ] || { echo "missing release facts file: $FACTS" >&2; exit 2; }
UPGRADE_TEXT=$(python3 - "$FACTS" "$VERSION" <<'PY'
import sys, yaml
path, version = sys.argv[1], sys.argv[2]
data = yaml.safe_load(open(path)) or {}
# YAML resolves an unquoted month.year as a number; normalise keys to the
# release name so the lookup works whether the file quotes them or not.
releases = {str(key): value for key, value in (data.get("releases") or {}).items()}
entry = releases.get(version)
if entry is None:
    sys.stderr.write(f"version '{version}' has no facts in {path}; add them there first (issue #450)\n")
    sys.exit(3)
bases = (entry or {}).get("upgrade_from") or []
if not bases:
    sys.stderr.write(f"version '{version}' has no upgrade_from list in {path}\n")
    sys.exit(3)
print("\n".join(str(base) for base in bases))
PY
)
rc=$?
if [ "$rc" -ne 0 ]; then exit "$rc"; fi
mapfile -t UPGRADE_BASES <<< "$UPGRADE_TEXT"

ISO=$ROOT/build/iso/spaced-linux-$VERSION-amd64.iso
LOG=$ROOT/build/release-$VERSION.log
failures=0

if [ "$DRY" != 1 ]; then
    mkdir -p "$ROOT/build"
    : > "$LOG"
fi

say() {
    local stamp; stamp=$(date '+%F %T')
    printf '%s %s\n' "$stamp" "$*"
    [ "$DRY" = 1 ] || printf '%s %s\n' "$stamp" "$*" >> "$LOG"
}

announce() { say "step $1: $2"; }

# run_step <id> <description> <command...>: a build step; aborts on failure.
run_step() {
    local id=$1 desc=$2; shift 2
    announce "$id" "$desc"
    if [ "$DRY" = 1 ]; then
        say "  DRY-RUN: $*"
        return 0
    fi
    if "$@" >> "$LOG" 2>&1; then
        say "PASS: $id"
    else
        say "FAIL: $id"
        exit 1
    fi
}

# gate_step <id> <description> <command...>: a gate; recorded, the run
# continues past a failure so one run reports every gate.
gate_step() {
    local id=$1 desc=$2; shift 2
    announce "$id" "$desc"
    if [ "$DRY" = 1 ]; then
        say "  DRY-RUN: $*"
        return 0
    fi
    if "$@" >> "$LOG" 2>&1; then
        say "PASS: $id"
    else
        say "FAIL($?): $id"
        failures=$((failures + 1))
    fi
}

# vbox-smoke-default: exit 3 means Compiz cannot start on VirtualBox's own
# graphics controller (#218) - recorded, not hidden; any other failure counts.
vbox_default_step() {
    announce "vbox-smoke-default" "VirtualBox smoke with VirtualBox's own graphics (exit 3 = Compiz cannot start, #218: recorded, not hidden)"
    if [ "$DRY" = 1 ]; then
        say "  DRY-RUN: make vbox-smoke-default"
        return 0
    fi
    make vbox-smoke-default >> "$LOG" 2>&1
    local rc=$?
    case $rc in
        0) say "PASS: vbox-smoke-default" ;;
        3) say "RECORDED: vbox-smoke-default exit 3 (Compiz cannot start on VirtualBox's own controller, #218)" ;;
        *) say "FAIL($rc): vbox-smoke-default"; failures=$((failures + 1)) ;;
    esac
}

# One run per upgrade_from entry in config/releases.yaml.
upgrade_step() {
    announce "published-upgrade-network-gate" "upgrade the published ISOs of the supported earlier releases and repeat the two-machine network gate"
    local base
    if [ "$DRY" = 1 ]; then
        for base in "${UPGRADE_BASES[@]}"; do
            say "  DRY-RUN: make published-upgrade-network-gate UPGRADE_BASE_VERSION=$base"
        done
        return 0
    fi
    for base in "${UPGRADE_BASES[@]}"; do
        if make published-upgrade-network-gate UPGRADE_BASE_VERSION="$base" >> "$LOG" 2>&1; then
            say "PASS: published-upgrade-network-gate (from $base)"
        else
            say "FAIL($?): published-upgrade-network-gate (from $base)"
            failures=$((failures + 1))
        fi
    done
}

# The image's .sha256 must carry the bare file name, not a build path (issue
# #450); rewriting is idempotent, so a script that already writes bare names
# is untouched in effect.
rewrite_bare_checksums() {
    local out=${SPACED_VDI_OUT:-${SPACED_VDI_WORK:-/media/rhy/data/spaced-vdi}} sha bare
    for sha in "$out"/*.sha256; do
        [ -f "$sha" ] || continue
        bare=${sha##*/}
        (cd "$(dirname "$sha")" && sha256sum "${bare%.sha256}" > "$bare")
    done
    say "checksums written with bare file names in $out"
}

# Optional step (VDI=1): the try-out VirtualBox disk image.
vdi_step() {
    announce "vdi" "optional (VDI=1): the try-out VirtualBox disk image"
    if [ "$DRY" = 1 ]; then
        say "  DRY-RUN: bash scripts/vm/build-tryout-vdi.sh build/iso/spaced-linux-$VERSION-amd64.iso (only with VDI=1)"
        say "  the script lives on branch strata/sp-vdi-spaced-tryout-image; the step skips with a note when it is not in the checkout"
        return 0
    fi
    if [ "$VDI_ON" != 1 ]; then
        say "SKIP: vdi - not requested; run with VDI=1 to build the try-out image"
        return 0
    fi
    local script=$ROOT/scripts/vm/build-tryout-vdi.sh
    if [ ! -f "$script" ]; then
        say "SKIP: vdi - scripts/vm/build-tryout-vdi.sh is not in this checkout; it lives on branch strata/sp-vdi-spaced-tryout-image (fetch it by name)"
        return 0
    fi
    if bash "$script" "$ISO" >> "$LOG" 2>&1; then
        say "PASS: vdi"
        rewrite_bare_checksums
    else
        say "FAIL($?): vdi"
        failures=$((failures + 1))
    fi
}

checksums_step() {
    announce "checksums" "the ISO checksum that ships verifies in the build directory"
    if [ "$DRY" = 1 ]; then
        say "  DRY-RUN: (cd build/iso && sha256sum -c spaced-linux-$VERSION-amd64.iso.sha256)"
        return 0
    fi
    if (cd "$ROOT/build/iso" && sha256sum -c "spaced-linux-$VERSION-amd64.iso.sha256" >> "$LOG" 2>&1); then
        say "PASS: checksums"
    else
        say "FAIL: checksums"
        exit 1
    fi
}

# Drafting the notes stays the release editor's act; the step prints the
# pointers so the draft is never skipped and never automated.
notes_step() {
    announce "release-notes" "draft the release notes"
    if [ "$DRY" = 1 ]; then
        say "  DRY-RUN: print the release-notes pointers (drafting stays the release editor's act)"
        return 0
    fi
    say "release notes: fold the CHANGELOG.md Unreleased sections into the $VERSION section;"
    say "  record only the evidence actually obtained (docs/RELEASE-CHECKLIST.md steps 6-7);"
    say "  publish the website with scripts/website-release.sh once the ISO is tested."
}

if [ "$DRY" = 1 ]; then
    say "release $VERSION: DRY-RUN - printing every step, building nothing"
else
    say "release $VERSION: build and gates (log: build/release-$VERSION.log)"
fi
say "version facts: config/releases.yaml; upgrade from: ${UPGRADE_BASES[*]}"
say "step list: docs/release/steps.md"

run_step preflight "the checks, unit tests and the pinned release inputs" make release-preflight
run_step clean "remove the generated build data for this release" make clean
run_step iso "build the packages and the live ISO, and its .sha256" make lb-build
gate_step iso-smoke-kvm "KVM BIOS boot: live SSH and the complete MATE desktop" make iso-smoke-kvm
gate_step iso-smoke-kvm-efi "KVM UEFI boot of the ISO" make iso-smoke-kvm-efi
gate_step network-services-gate "SMB/GVfs and IPP across two live ISOs (samba-network-gate is the alias)" make network-services-gate
gate_step vbox-smoke "VirtualBox BIOS+EFI boots and the installer launch check" make vbox-smoke
vbox_default_step
gate_step apt-repo "rebuild the signed update repository" make apt-repo
upgrade_step
gate_step install-encrypted "the real installer with an encrypted root (#420)" bash scripts/vm/qemu/install-encrypted.sh "$ISO"
gate_step install-reuse-home "the installer with a reused /home (#413)" bash scripts/vm/qemu/install-reuse-home.sh "$ISO"
gate_step reboot-loop "five elogind reboots (#409)" bash scripts/vm/qemu/reboot-loop.sh "$ISO" 5
vdi_step
checksums_step
notes_step

if [ "$failures" -gt 0 ]; then
    say "release $VERSION done with $failures failed gate(s)"
    exit 1
fi
say "release $VERSION: every step passed"
exit 0