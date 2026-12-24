#!/bin/bash
# Task rel4-spaced-release-gate: the one release gate for Spaced Linux.
#
# rhY 2026-12-17: "We need to make sure spaced is rock solid and reliable
# moving forward." Past failures this targets: release tasks published straight
# after a 30-minute run, flaky tests that passed once, fixes shipped unreleased.
#
# The one list of release tests: scripts/release.sh builds and then runs this
# script, and publishing reads its report (issue #553). In order:
#   - scripts/check.sh three times: any single failure is a FAIL (catches flakes);
#   - the host gates: printing (every case, none skipped) and screen-fit;
#   - the panel logins: 40 logins with the candidate Compiz and mate-panel on
#     private dummy displays, six applets each, none broken (#601);
#   - the live image: BIOS and UEFI boot to the desktop, live-checks (#496),
#     two live systems sharing files and a printer, duplicate daemons (#424);
#   - the upgrade from the previous published release (the newest v* tag);
#   - the installed system: encrypted install to the login, reinstall that keeps
#     /home, five restarts, undo of an update, fallback after a failed kernel
#     (#449), and the 60-minute soak.
# It stops at the first failure; with KEEP_GOING=1 (scripts/release.sh) it runs
# every step so that one run reports all of them. DRY_RUN=1 only lists them.
#
# The verdict lands in build/release-gate/<version>/report.md with machine-
# readable version:/commit:/verdict: lines. Publication reads that report:
# make apt-repo-publish and scripts/publish-apt-package.sh refuse to publish
# unless it exists for the exact version and commit and says PASS
# (scripts/release-gate-check-report.sh enforces it).
#
# Prerequisites (what `make release` builds before the gates): the ISO for
# VERSION at build/iso/spaced-linux-<version>-amd64.iso and the candidate APT
# repository at ./spaced-apt, both built from exactly this commit (issue #551).
# Missing either fails fast before step 1.
#
# Usage: bash scripts/release-gate.sh
set -uo pipefail

ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
cd "$ROOT" || exit 2

VERSION=$(<VERSION)
VERSION=${VERSION//[[:space:]]/}
[[ -n $VERSION ]] || { echo "cannot read VERSION" >&2; exit 2; }
COMMIT=$(git rev-parse HEAD 2>/dev/null) || { echo "not a git checkout" >&2; exit 2; }

KEEP_GOING=${KEEP_GOING:-0}
DRY=0
[[ ${DRY_RUN:-0} == 0 ]] || DRY=1
# The network gate needs no root of its own, but make passes this through.
ROOT_RUN=${SPACED_GATE_ROOT_RUN:-sudo}

# The soak runs once per release line (month.year): the first published tag of
# the line soaks it, later patch releases skip it. SPACED_SOAK=1 forces it.
MONTH_YEAR=$(printf '%s' "$VERSION" | cut -d. -f1,2)
SOAK_RUN=1
SOAK_SKIPPED_WITH=
if [[ ${SPACED_SOAK:-0} != 1 ]]; then
    _other_tag=$(git tag --list "v${MONTH_YEAR}*" --sort=v:refname 2>/dev/null \
                 | grep -Fxv "v$VERSION" | head -1)
    if [[ -n $_other_tag ]]; then
        SOAK_RUN=0
        SOAK_SKIPPED_WITH=$_other_tag
    fi
fi

STEP_NAMES=()
STEP_DESCS=()
STEP_RCS=()
FAILED=0
LOG=/dev/null

# run_step <name> <command...>: one gate step. Output goes to run.log and the
# console; the rc is recorded for the summary table. The first failure stops
# the run (later steps are NOT RUN) unless KEEP_GOING=1.
run_step() {
    local name=$1
    shift
    STEP_NAMES+=("$name")
    local rc=0
    if (( DRY )); then
        echo "STEP: $name"
        echo "DRY_RUN: would run: $*"
        return 0
    fi
    if (( FAILED && ! KEEP_GOING )); then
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

run_all_steps() {
    local vm=scripts/vm/qemu
    run_step "check.sh (run 1)" bash scripts/check.sh
    run_step "check.sh (run 2)" bash scripts/check.sh
    run_step "check.sh (run 3)" bash scripts/check.sh
    run_step "printing-gate" env REQUIRE_ALL=1 bash scripts/printing-gate.sh
    run_step "screen-fit-gate" env PYTHONDONTWRITEBYTECODE=1 bash scripts/screen-fit-gate.sh
    # The candidate desktop packages as a user sees them: 40 logins on private
    # dummy displays, six applets each, none broken, candidate Compiz proven (#601).
    run_step "panel-logins" bash scripts/tests/panel-logins.sh "$REPO_DIR"
    run_step "iso-smoke-kvm" make iso-smoke-kvm ROOT_RUN="$ROOT_RUN"
    run_step "iso-smoke-kvm-efi" make iso-smoke-kvm-efi ROOT_RUN="$ROOT_RUN"
    # The live image as the desktop user sees it. A release once shipped with
    # every Flatpak broken because no gate ran flatpak as the user (#496).
    run_step "live-checks" bash $vm/live-checks.sh "$ISO"
    run_step "network-services-gate" make network-services-gate ROOT_RUN="$ROOT_RUN"
    # 8192 MiB: the live overlay cannot hold the new kernel's initramfs in 6144.
    run_step "published-upgrade-network-gate" env SPACED_NETWORK_VM_RAM=8192 \
        SPACED_UPGRADE_BASE_VERSION="$PREV" \
        bash $vm/published-upgrade-network-gate.sh "$REPO_DIR"
    run_step "install-encrypted" bash $vm/install-encrypted.sh "$ISO"
    run_step "install-reuse-home" bash $vm/install-reuse-home.sh "$ISO"
    # Desktop mode: the SSH/su probe is not the graphical seat, so polkit rightly
    # refuses it; the gate presses MATE's Restart.
    run_step "reboot-loop" env SPACED_REBOOT_TRIGGER=desktop bash $vm/reboot-loop.sh "$ISO" 5
    run_step "idle-duplicates-gate" bash $vm/idle-duplicates-gate.sh "$ISO"
    run_step "undo-update-gate" bash $vm/undo-update-gate.sh "$ISO"
    run_step "boot-fallback-gate" bash $vm/boot-fallback-gate.sh "$ISO"
    if (( SOAK_RUN )); then
        run_step "soak-gate (full length)" env SOAK_MINUTES=60 bash scripts/vm/soak-gate.sh
    else
        STEP_NAMES+=("soak-gate")
        STEP_DESCS+=("SKIPPED ($MONTH_YEAR was soaked with $SOAK_SKIPPED_WITH)")
        STEP_RCS+=("")
        if (( DRY )); then
            echo "STEP: soak-gate"
            echo "DRY_RUN: SKIPPED ($MONTH_YEAR was soaked with $SOAK_SKIPPED_WITH)"
        fi
    fi
}

if (( DRY )); then
    PREV='<previous release>'
    ISO="$ROOT/build/iso/spaced-linux-$VERSION-amd64.iso"
    REPO_DIR="$ROOT/spaced-apt"
    run_all_steps
    exit 0
fi

# The report names one commit and must describe exactly that commit, so a dirty
# working tree would gate something that is not what gets built or published.
if [[ -n $(git status --porcelain 2>/dev/null) ]]; then
    echo "release gate: the working tree is not clean; commit or stash first" >&2
    git status --porcelain | head -20 >&2
    exit 2
fi

# The soak needs 20 GB of free disk for its VM rig. Check it at the very start,
# before two hours of other gates run, so a full disk fails fast (23 December
# the disk filled up and the soak never started).
if (( SOAK_RUN )); then
    FREE_MIN_GB=${SOAK_FREE_MIN_GB:-20}
    work_candidates=()
    [ -n "${SOAK_WORK_DIR:-}" ] && work_candidates+=("$SOAK_WORK_DIR")
    work_candidates+=(/media/rhy/data/spaced-soak-gate "$ROOT/build/soak/work")
    disk_ok=0
    for candidate in "${work_candidates[@]}"; do
        mkdir -p "$candidate" 2>/dev/null || continue
        available_gb=$(df -BG --output=avail "$candidate" 2>/dev/null | tail -n 1 | tr -dc '0-9')
        if [ -n "$available_gb" ] && (( available_gb >= FREE_MIN_GB )); then
            disk_ok=1
            break
        fi
    done
    if (( ! disk_ok )); then
        echo "release gate: the soak will run but no work directory has ${FREE_MIN_GB} GB free" >&2
        echo "  tried: ${work_candidates[*]}" >&2
        echo "  free space for the soak VM rig; clear disk or set SOAK_WORK_DIR" >&2
        exit 2
    fi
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

# A PASS from an earlier run must not outlive the start of this one (#551).
rm -f "$REPORT"

# Both files are written by the build, from the commit it built.
PACKAGES="$REPO_DIR/dists/spaced/main/binary-amd64/Packages"
for built in "$ISO.commit" "$ROOT/build/apt-repo.commit"; do
    if [[ $(cat "$built" 2>/dev/null) != "$COMMIT" ]]; then
        echo "release gate: $built says '$(cat "$built" 2>/dev/null)', but this is $COMMIT;" >&2
        echo "build the ISO and the APT repository from this commit first (make iso-build apt-repo)." >&2
        exit 2
    fi
done

mkdir -p "$REPORT_DIR"
: > "$LOG"

ISO_SHA256=$(sha256sum "$ISO" | awk '{print $1}')
PACKAGES_SHA256=$(sha256sum "$PACKAGES" | awk '{print $1}')

run_all_steps

# What was tested must still be what is there.
[[ $(sha256sum "$ISO" | awk '{print $1}') == "$ISO_SHA256" &&
   $(sha256sum "$PACKAGES" | awk '{print $1}') == "$PACKAGES_SHA256" ]] || {
    echo "release gate: the ISO or the APT repository changed during the run" | tee -a "$LOG" >&2
    FAILED=1
}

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
    echo "packages_sha256: $PACKAGES_SHA256"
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