#!/bin/bash
# Build glycin, the image loader behind gdk-pixbuf, without its waking threads (#610).
set -euo pipefail
ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
MODE=${1:---build}
case "$MODE" in
    --build|--prepare-only) ;;
    *) echo "Usage: $0 [--build|--prepare-only] [output-directory]" >&2; exit 2 ;;
esac
OUTPUT=${2:-$ROOT/build/glycin}
mkdir -p "$OUTPUT"
OUTPUT=$(cd "$OUTPUT" && pwd)
PATCHES="$ROOT/patches/glycin"
VERSION=2.2.6+ds-3+spaced27.1
for tool in curl sha256sum dpkg-source patch; do
    command -v "$tool" >/dev/null || { echo "Missing build tool: $tool" >&2; exit 1; }
done

mkdir -p "$OUTPUT/downloads"
while read -r digest filename; do
    [ -n "$filename" ] || continue
    target="$OUTPUT/downloads/$filename"
    if ! { [ -f "$target" ] && printf '%s  %s\n' "$digest" "$target" | sha256sum --check --status; }; then
        curl --fail --silent --show-error --location --retry 3 --connect-timeout 30 --max-time 600 \
            "https://pkgmaster.devuan.org/merged/pool/DEBIAN/main/g/glycin/$filename" -o "$target.part"
        printf '%s  %s\n' "$digest" "$target.part" | sha256sum --check --status
        mv "$target.part" "$target"
    fi
done < "$PATCHES/sources.sha256"

build_dir=$(mktemp -d "$OUTPUT/source.XXXXXXXX")
trap '[ "$MODE" = --build ] && rm -rf "$build_dir"' EXIT
cp "$OUTPUT/downloads/glycin_2.2.6+ds.orig.tar.xz" "$build_dir/"
# The descriptor and every archive were verified against the tracked hashes.
dpkg-source --no-check -x "$OUTPUT/downloads/glycin_2.2.6+ds-3.dsc" "$build_dir/glycin-2.2.6+ds"
source_dir="$build_dir/glycin-2.2.6+ds"
# These are Debian packaging changes, not quilt patches of glycin itself.
for patch_file in "$PATCHES"/*.patch; do
    patch --batch --forward -d "$source_dir" -p1 < "$patch_file"
done
cat > "$build_dir/changelog" <<EOF
glycin ($VERSION) unstable; urgency=medium

  * Let idle worker threads exit: build against blocking 1.7.0 with upstream
    commit bbb3773a (Debian #1153687, Spaced #610).

 -- Spaced Linux Developers <dev@spacedlinux.com>  Sun, 27 Dec 2026 00:00:00 +0000

EOF
cat "$source_dir/debian/changelog" >> "$build_dir/changelog"
mv "$build_dir/changelog" "$source_dir/debian/changelog"
printf '%s\n' "$source_dir" > "$OUTPUT/prepared-source"
echo "Prepared glycin source: $source_dir"
[ "$MODE" = --prepare-only ] && exit 0

cd "$source_dir"
command -v dpkg-buildpackage >/dev/null || { echo 'Missing dpkg-buildpackage' >&2; exit 1; }
dpkg-checkbuilddeps
dpkg-source -b .
# The image reftests need the loaders installed and a working sandbox, which a
# build chroot does not give them.
DEB_BUILD_OPTIONS="${DEB_BUILD_OPTIONS:+$DEB_BUILD_OPTIONS }nocheck" \
    dpkg-buildpackage -us -uc -b
mkdir -p "$OUTPUT/artifacts"
for artifact in "$build_dir"/*.deb "$build_dir"/*.dsc "$build_dir"/*.tar.* \
                "$build_dir"/*.changes "$build_dir"/*.buildinfo; do
    [ -f "$artifact" ] || continue
    cp "$artifact" "$OUTPUT/artifacts/"
done
echo "glycin packages and source: $OUTPUT/artifacts"
