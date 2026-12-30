#!/bin/bash
# Stage the rebuilt Brisk Menu for the ISO and APT repository.
set -euo pipefail
ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
ARTIFACTS=${SPACED_BRISK_MENU_ARTIFACT_DIR:-$ROOT/build/brisk-menu/artifacts}
OUTPUT=${LOCAL_PACKAGE_OUTPUT:-$ROOT/build/local-packages}
VERSION=0.7.0-1+spaced$("$ROOT/scripts/calendar-version.sh" "$(<"$ROOT/VERSION")")
file="$ARTIFACTS/mate-applet-brisk-menu_${VERSION}_amd64.deb"
[[ -f $file ]] || { echo "Missing Brisk Menu rebuild: $file. Run make marco first." >&2; exit 1; }
[[ $(dpkg-deb -f "$file" Package) == mate-applet-brisk-menu ]]
[[ $(dpkg-deb -f "$file" Version) == "$VERSION" ]]
[[ $(dpkg-deb -f "$file" Architecture) == amd64 ]]
# The library dependencies came through: dpkg-shlibdeps may fail quietly on a
# plain-host build, and a package without them breaks the menu (review 2026-12-30).
dpkg-deb -f "$file" Depends | grep -q 'libgtk-3-0' || {
    echo "Brisk Menu package declares no library dependencies (dpkg-shlibdeps failed?): $file" >&2
    exit 1
}
# Built from the pinned fork commit, not a leftover build of an older pin.
pinned=$(sed -n 's/^FORK_COMMIT=//p' "$ROOT/scripts/iso/build-brisk-menu.sh")
built=$(dpkg-deb -f "$file" Spaced-Fork-Commit 2>/dev/null || true)
[[ $built == "$pinned" ]] || {
    echo "Brisk Menu rebuild is from ${built:-an unknown commit}, not the pinned $pinned. Run make marco." >&2
    exit 1
}
[[ ${1:-} != --check ]] || exit 0
mkdir -p "$OUTPUT"
cp "$file" "$OUTPUT/"
