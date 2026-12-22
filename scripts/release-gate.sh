#!/bin/bash
# Task rel4-spaced-release-gate: the one release gate for Spaced Linux.
#
# rhY 2026-12-17: "We need to make sure spaced is rock solid and reliable
# moving forward." Past failures this targets: release tasks published straight
# after a 30-minute run, flaky tests that passed once, fixes shipped unreleased.
#
# Runs, in order, failing fast at the first failure and printing a summary
# table:
#   1-3. scripts/check.sh x3 - any single failure is a FAIL (catches flakes);
#   4.   scripts/printing-gate.sh (issue #495/#455, scratch CUPS);
#   5.   scripts/screen-fit-gate.sh (task rel3, every GUI app at three sizes);
#   6.   scripts/vm/soak-gate.sh at full length (task rel2, 60-minute soak);
#   7.   a fresh install from the built ISO in a VM to the desktop login
#        (scripts/vm/qemu/install-encrypted.sh: the real Calamares walk, then
#        the installed system boots to the login screen);
#   8.   an upgrade from the PREVIOUS published release to the candidate in a
#        VM (scripts/vm/qemu/published-upgrade-network-gate.sh; the previous
#        release is the newest v* tag, derived, never hard-coded);
#   9.   the live-USB boot smoke (scripts/vm/qemu/smoke-iso.sh: the live image
#        boots and the desktop session comes up).
#
# The verdict lands in build/release-gate/<version>/report.md with machine-
# readable version:/commit:/verdict: lines. Publication reads that report:
# make apt-repo-publish and scripts/publish-apt-package.sh refuse to publish
# unless it exists for the exact version and commit and says PASS
# (scripts/release-gate-check-report.sh enforces it).
#
# Prerequisites (what `make release` builds before the gates): the ISO for
# VERSION at build/iso/spaced-linux-<version>-amd64.iso and the candidate APT
# repository at ./spaced-apt. Missing either fails fast before step 1.
#
# Usage: bash scripts/release-gate.sh
set -uo pipefail

ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
cd "$ROOT" || exit 2

VERSION=$(<VERSION)
VERSION=${VERSION//[[:space:]]/}
[[ -n $VERSION ]] || { echo "cannot read VERSION" >&2; exit 2; }
COMMIT=$(git rev-parse HEAD 2>/dev/null) || { echo "not a git checkout" >&2; exit 2; }

# The report names one commit and must describe exactly that commit, so a dirty
# working tree would gate something that is not what gets built or published.
if [[ -n $(git status --porcelain 2>/dev/null) ]]; then
    echo "release gate: the working tree is not clean; commit or stash first" >&2
    git status --porcelain | head -20 >&2
    exit 2
fi

# The previous release is the newest v* tag that is not the candidate itself:
# tagging the candidate first would otherwise compare the release with itself.
PREV=$(git tag --list 'v*' --sort=-v:refname 2>/dev/null | grep -Fxv "v$VERSION" | head -1)
PREV=${PREV#v}
[[ -n $PREV ]] || { echo "no v* git tag other than v$VERSION; cannot derive the previous release" >&2; exit 2; }

ISO="$ROOT/build/iso/spaced-linux-$VERSION-amd64.iso"
REPO_DIR="$ROOT/spaced-apt"
REPORT_DIR="$ROOT/build/release-gate/$VERSION"
REPORT="$REPORT_DIR/report.md"
LOG="$REPORT_DIR/run.log"

if [[ ! -f $ISO ]]; then
    echo "release gate: the release ISO is missing: $ISO" >&2
    echo "build it first (make lb-build), as make release does." >&2
    exit 2
fi
if [[ ! -s $REPO_DIR/dists/spaced/InRelease ]]; then
    echo "release gate: the candidate APT repository is missing: $REPO_DIR" >&2
    echo "build it first (make apt-repo), as make release does." >&2
    exit 2
fi

mkdir -p "$REPORT_DIR"
: > "$LOG"

ISO_SHA256=$(sha256sum "$ISO" | awk '{print $1}')

STEP_NAMES=()
STEP_DESCS=()
STEP_RCS=()
FAILED=0

# run_step <name> <command...>: one gate step. Output goes to run.log and the
# console; the rc is recorded for the summary table. The first failure stops
# the run (fail fast); later steps are NOT RUN.
run_step() {
    local name=$1
    shift
    STEP_NAMES+=("$name")
    local rc=0
    if (( FAILED )); then
        STEP_DESCS+=("not run")
        STEP_RCS+=("")
        return 0
    fi
    echo "== release gate step: $name ($(date '+%F %T'))" | tee -a "$LOG"
    "$@" >> "$LOG" 2>&1
    rc=$?
    STEP_RCS+=("$rc")
    if (( rc == 0 )); then
        STEP_DESCS+=("PASS")
        echo "== PASS: $name" | tee -a "$LOG"
    else
        STEP_DESCS+=("FAIL (exit $rc)")
        FAILED=1
        echo "== FAIL: $name (exit $rc); see $LOG" | tee -a "$LOG"
    fi
}

run_step "check.sh (run 1)" bash scripts/check.sh
run_step "check.sh (run 2)" bash scripts/check.sh
run_step "check.sh (run 3)" bash scripts/check.sh
run_step "printing-gate" bash scripts/printing-gate.sh
run_step "screen-fit-gate" env PYTHONDONTWRITEBYTECODE=1 bash scripts/screen-fit-gate.sh
run_step "soak-gate (full length)" env SOAK_MINUTES=60 bash scripts/vm/soak-gate.sh
run_step "fresh-install-desktop-login" bash scripts/vm/qemu/install-encrypted.sh "$ISO"
run_step "published-upgrade" env SPACED_NETWORK_VM_RAM=8192 SPACED_UPGRADE_BASE_VERSION="$PREV" \
    bash scripts/vm/qemu/published-upgrade-network-gate.sh "$REPO_DIR"
run_step "live-usb-boot-smoke" bash scripts/vm/qemu/smoke-iso.sh "$ISO"

VERDICT=FAIL
(( FAILED == 0 )) && VERDICT=PASS

{
    echo "# Spaced Linux release gate report"
    echo
    echo "version: $VERSION"
    echo "commit: $COMMIT"
    echo "previous release: $PREV"
    echo "iso: spaced-linux-$VERSION-amd64.iso"
    echo "iso_sha256: $ISO_SHA256"
    echo "verdict: $VERDICT"
    echo "generated: $(date -u +%Y-%m-%dT%H:%M:%SZ)"
    echo
    echo "| step | result |"
    echo "|------|--------|"
    for i in "${!STEP_NAMES[@]}"; do
        echo "| ${STEP_NAMES[$i]} | ${STEP_DESCS[$i]} |"
    done
    echo
    echo "Full step output: build/release-gate/$VERSION/run.log"
} > "$REPORT"

echo
echo "release gate summary for Spaced Linux $VERSION ($COMMIT):"
for i in "${!STEP_NAMES[@]}"; do
    printf '  %-32s %s\n' "${STEP_NAMES[$i]}" "${STEP_DESCS[$i]}"
done
echo "report: $REPORT"

exit $(( FAILED ))