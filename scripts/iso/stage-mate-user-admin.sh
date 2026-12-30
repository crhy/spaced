#!/bin/bash
# Stage the rebuilt mate-user-admin (password strength as advice, #669) for the
# ISO and the APT repository.
set -euo pipefail
ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
ARTIFACTS=${SPACED_MATE_USER_ADMIN_ARTIFACT_DIR:-$ROOT/build/mate-user-admin/artifacts}
OUTPUT=${LOCAL_PACKAGE_OUTPUT:-$ROOT/build/local-packages}
VERSION=1.7.0-2+spaced27.1
file="$ARTIFACTS/mate-user-admin_${VERSION}_amd64.deb"
[[ -f $file ]] || { echo "Missing mate-user-admin rebuild: $file. Run make marco first." >&2; exit 1; }
[[ $(dpkg-deb -f "$file" Package) == mate-user-admin ]]
[[ $(dpkg-deb -f "$file" Version) == "$VERSION" ]]
[[ $(dpkg-deb -f "$file" Architecture) == amd64 ]]
[[ ${1:-} != --check ]] || exit 0
mkdir -p "$OUTPUT"
cp "$file" "$OUTPUT/"
