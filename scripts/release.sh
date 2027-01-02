#!/bin/bash
# The one release command (issue #450): `make release VERSION=<month.year[.n]>`
# runs this script. It performs every build step and gate the previous release
# ran, in order, for any version: the previous release is derived from the
# newest v* git tag, never hard-coded, and no version literal appears in this
# file. DRY_RUN=1 prints every step without building or touching anything.
# Root steps run through the Makefile's ROOT_RUN='sudo -A' with an askpass
# helper that prints $SPACED_SUDO_PW from this process's environment (temp
# file, mode 0700, removed on exit; the password is never written anywhere
# else). Build-step failures (checks, lb-build, apt-repo) stop the run; the
# release gate runs every test and reports them all. Nothing is published here: publication stays a
# separate, manual step.
# The script is sourceable (main runs only when it is executed) so its tests
# can drive setup_askpass/teardown_askpass without running a release.
set -uo pipefail

ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)

DRY=0
LOG=''
ISO=''
PREV=''
fails=0

usage() {
    echo "usage: make release VERSION=<month.year[.n]> [DRY_RUN=1]" >&2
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
    # shellcheck disable=SC2016  # the generated askpass script expands $SPACED_SUDO_PW itself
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

main() {
    cd "$ROOT" || die "cannot enter $ROOT"

    local requested=${VERSION:-}
    local dry_run=${DRY_RUN:-}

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

    # Issue #601: do not release while a patched source sits behind Devuan
    # ceres for more than 14 days without a recorded reason. A dry run only
    # lists the steps and needs no network.
    if (( ! DRY )); then
        say "checking patched sources against Devuan ceres (issue #601)"
        local upstream=0
        scripts/check-patched-upstream.sh --release-check || upstream=$?
        [ "$upstream" != 3 ] || die "Devuan's package index could not be read; try again later"
        [ "$upstream" = 0 ] ||
            die "a patched source has been behind Devuan ceres for more than 14 days; move the patches over, or record a reason in config/patched-upstream-accepted.txt"
    fi

    ISO="$ROOT/build/iso/spaced-linux-$VERSION-amd64.iso"

    # The previous release is the newest v* git tag, derived, never hard-coded.
    local prev_tag
    prev_tag=$("$ROOT/scripts/calendar-version.sh" "$VERSION" --previous)
    [ -n "$prev_tag" ] || die "no v* git tag found; cannot derive the previous release"
    PREV=${prev_tag#v}
    say "previous release: $PREV"

    if [ "$DRY" = 1 ]; then
        LOG=''
    else
        mkdir -p build || exit 2
        LOG="build/release-$VERSION.log"
        : > "$LOG"
        setup_askpass || exit 1
    fi

    say "release $VERSION start ($(git rev-parse --short HEAD 2>/dev/null) on $(git branch --show-current 2>/dev/null))"

    # Step 1: source checks, which include the test suite.
    run_build "check.sh" bash scripts/check.sh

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

    # Step 3: every test, from the one list in scripts/release-gate.sh. Its report
    # is what publishing asks for, so nothing is gated twice or not at all (#553).
    if [ "$DRY" = 1 ]; then
        DRY_RUN=1 bash scripts/release-gate.sh
    else
        # One step at a time: some lanes share SSH ports, and one test then checks
        # another one's VM (docs/dev/RELEASE-GATE.md).
        run_gate "release-gate" env KEEP_GOING=1 SPACED_GATE_ROOT_RUN='sudo -A' \
            SPACED_GATE_LANES="${SPACED_GATE_LANES:-0}" bash scripts/release-gate.sh
        say "report: build/release-gate/$VERSION/report.md"
    fi

    if [ "$fails" -gt 0 ]; then
        finish 1
    fi
    finish 0
}

if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then
    main "$@"
fi