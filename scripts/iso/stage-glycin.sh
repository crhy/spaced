#!/bin/bash
# Stage the rebuilt image loader (issue #610) for the ISO and the APT repository.
set -euo pipefail
ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
ARTIFACTS=${SPACED_GLYCIN_ARTIFACT_DIR:-$ROOT/build/glycin/artifacts}
OUTPUT=${LOCAL_PACKAGE_OUTPUT:-$ROOT/build/local-packages}
VERSION=2.2.6+ds-3+spaced27.1
files=()
# Both carry the corrected thread pool. The development packages, which want
# the library in exactly their own version, go to the APT archive only
# (scripts/build-apt-repo.sh).
for package in libglycin-2-0 glycin-loaders; do
    file="$ARTIFACTS/${package}_${VERSION}_amd64.deb"
    [[ -f "$file" ]] || { echo "Missing glycin rebuild: $file. Run make marco first." >&2; exit 1; }
    [[ $(dpkg-deb -f "$file" Package) == "$package" ]]
    [[ $(dpkg-deb -f "$file" Version) == "$VERSION" ]]
    [[ $(dpkg-deb -f "$file" Architecture) == amd64 ]]
    files+=("$file")
done
[[ "${1:-}" != --check ]] || exit 0
mkdir -p "$OUTPUT"
cp "${files[@]}" "$OUTPUT/"
