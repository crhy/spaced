#!/bin/bash
# Stage rebuilt libmatekbd packages for the ISO and the APT repository.
set -euo pipefail
ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
ARTIFACTS=${SPACED_LIBMATEKBD_ARTIFACT_DIR:-$ROOT/build/libmatekbd/artifacts}
OUTPUT=${LOCAL_PACKAGE_OUTPUT:-$ROOT/build/local-packages}
VERSION=1.26.1-2+spaced27.1
FILE_VERSION=${VERSION#*:}
files=()
# The library needs its common files in exactly its own version. The two
# development packages go to the APT archive only (scripts/build-apt-repo.sh).
for package in libmatekbd4 libmatekbd-common; do
    arch=amd64
    [[ $package != libmatekbd-common ]] || arch=all
    file="$ARTIFACTS/${package}_${FILE_VERSION}_${arch}.deb"
    [[ -f $file ]] || { echo "Missing libmatekbd rebuild: $file. Run make marco first." >&2; exit 1; }
    [[ $(dpkg-deb -f "$file" Package) == "$package" ]]
    [[ $(dpkg-deb -f "$file" Version) == "$VERSION" ]]
    [[ $(dpkg-deb -f "$file" Architecture) == "$arch" ]]
    files+=("$file")
done
[[ ${1:-} != --check ]] || exit 0
mkdir -p "$OUTPUT"
cp "${files[@]}" "$OUTPUT/"
