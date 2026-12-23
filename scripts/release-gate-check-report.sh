#!/bin/bash
# Task rel4-spaced-release-gate: the publication token check.
#
# make apt-repo-publish and scripts/publish-apt-package.sh call this before
# publishing. It exits 0 only when build/release-gate/<version>/report.md
# exists for the exact version being published and the current commit, and its
# verdict line says PASS - i.e. the candidate passed scripts/release-gate.sh
# at this very commit. No report, a stale commit, or a FAIL verdict refuses.
#
# The ISO and the Packages index must also be the very files that were tested
# (issue #551).
#
# Usage: scripts/release-gate-check-report.sh [VERSION] [COMMIT]
# VERSION defaults to the VERSION file; COMMIT defaults to HEAD.
set -euo pipefail

ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)

die() {
    printf 'release-gate-check-report: %s\n' "$*" >&2
    exit 1
}

VERSION=${1:-$(<"$ROOT/VERSION")}
VERSION=${VERSION//[[:space:]]/}
[[ -n $VERSION ]] || die "no version given and VERSION file is unreadable"
COMMIT=${2:-$(git -C "$ROOT" rev-parse HEAD)}
[[ -n $COMMIT ]] || die "cannot resolve the commit to publish"

# SPACED_RELEASE_GATE_REPORT_DIR overrides where the report is looked for (the
# tests point it at a throwaway directory); the default is the repository's
# build/release-gate/<version>/report.md written by scripts/release-gate.sh.
GATE_DIR=${SPACED_RELEASE_GATE_REPORT_DIR:-$ROOT/build/release-gate}
REPORT="$GATE_DIR/$VERSION/report.md"
[[ -f $REPORT ]] || die "no release gate report for $VERSION: run scripts/release-gate.sh first (expected $REPORT)"
grep -qxF "version: $VERSION" "$REPORT" || die "the report at $REPORT is not for version $VERSION"
grep -qxF "commit: $COMMIT" "$REPORT" || die "the report at $REPORT is not for commit $COMMIT; re-run scripts/release-gate.sh on this commit"
check_file() {
    local key=$1 file=$2
    [[ -f $file ]] || die "the tested file is missing: $file"
    grep -qxF "$key: $(sha256sum "$file" | cut -d' ' -f1)" "$REPORT" ||
        die "$file is not the one the release gate has tested"
}
check_file iso_sha256 "${SPACED_RELEASE_ISO:-$ROOT/build/iso/spaced-linux-$VERSION-amd64.iso}"
check_file packages_sha256 "${SPACED_APT_REPO_DIR:-$ROOT/spaced-apt}/dists/spaced/main/binary-amd64/Packages"
grep -qxF "verdict: PASS" "$REPORT" || die "the release gate report for $VERSION does not say PASS"

echo "Release gate report for $VERSION at $COMMIT: PASS"