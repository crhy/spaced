#!/bin/bash
# Stage rebuilt mate-media packages for the ISO and the APT repository.
set -euo pipefail
ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
ARTIFACTS=${SPACED_MATE_MEDIA_ARTIFACT_DIR:-$ROOT/build/mate-media/artifacts}
OUTPUT=${LOCAL_PACKAGE_OUTPUT:-$ROOT/build/local-packages}
VERSION=1.26.2-1+spaced27.1
FILE_VERSION=${VERSION#*:}
files=()
# The programs need their common files in exactly their own version.
for package in mate-media mate-media-common; do
    arch=amd64
    [[ $package != mate-media-common ]] || arch=all
    file="$ARTIFACTS/${package}_${FILE_VERSION}_${arch}.deb"
    [[ -f $file ]] || { echo "Missing mate-media rebuild: $file. Run make marco first." >&2; exit 1; }
    [[ $(dpkg-deb -f "$file" Package) == "$package" ]]
    [[ $(dpkg-deb -f "$file" Version) == "$VERSION" ]]
    [[ $(dpkg-deb -f "$file" Architecture) == "$arch" ]]
    files+=("$file")
done
[[ ${1:-} != --check ]] || exit 0
mkdir -p "$OUTPUT"
cp "${files[@]}" "$OUTPUT/"
