#!/bin/bash
# Stage rebuilt mate-panel packages for the ISO and the APT repository.
set -euo pipefail
ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
ARTIFACTS=${SPACED_MATE_PANEL_ARTIFACT_DIR:-$ROOT/build/mate-panel/artifacts}
OUTPUT=${LOCAL_PACKAGE_OUTPUT:-$ROOT/build/local-packages}
VERSION=1.27.1-6+spaced12.26.4.1
FILE_VERSION=${VERSION#*:}
files=()
# The binary packages depend on each other by exact version, so all of them ship together.
for package in mate-panel mate-panel-common libmate-panel-applet-4-1 gir1.2-matepanelapplet-4.0; do
    arch=amd64
    [[ $package != mate-panel-common ]] || arch=all
    file="$ARTIFACTS/${package}_${FILE_VERSION}_${arch}.deb"
    [[ -f $file ]] || { echo "Missing mate-panel rebuild: $file. Run make marco first." >&2; exit 1; }
    [[ $(dpkg-deb -f "$file" Package) == "$package" ]]
    [[ $(dpkg-deb -f "$file" Version) == "$VERSION" ]]
    [[ $(dpkg-deb -f "$file" Architecture) == "$arch" ]]
    files+=("$file")
done
[[ ${1:-} != --check ]] || exit 0
mkdir -p "$OUTPUT"
cp "${files[@]}" "$OUTPUT/"