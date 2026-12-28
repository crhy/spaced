#!/bin/bash
# Build libmatekbd with a keyboard indicator that shows up at its full size (#605).
set -euo pipefail
ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
MODE=${1:---build}
case "$MODE" in
    --build|--prepare-only) ;;
    *) echo "Usage: $0 [--build|--prepare-only] [output-directory]" >&2; exit 2 ;;
esac
OUTPUT=${2:-$ROOT/build/libmatekbd}
mkdir -p "$OUTPUT"
OUTPUT=$(cd "$OUTPUT" && pwd)
PATCHES="$ROOT/patches/libmatekbd"
VERSION=1.26.1-2+spaced27.1
for tool in curl sha256sum dpkg-source patch; do
    command -v "$tool" >/dev/null || { echo "Missing build tool: $tool" >&2; exit 1; }
done

mkdir -p "$OUTPUT/downloads"
while read -r digest filename || [[ -n ${filename:-} ]]; do
    [[ -n $filename ]] || continue
    target="$OUTPUT/downloads/$filename"
    if ! { [[ -f $target ]] && printf '%s  %s\n' "$digest" "$target" | sha256sum --check --status; }; then
        curl --fail --silent --show-error --location --retry 3 --connect-timeout 30 --max-time 600 \
            "https://pkgmaster.devuan.org/merged/pool/DEBIAN/main/libm/libmatekbd/$filename" \
            -o "$target.part"
        printf '%s  %s\n' "$digest" "$target.part" | sha256sum --check --status
        mv "$target.part" "$target"
    fi
done < "$PATCHES/sources.sha256"

build_dir=$(mktemp -d "$OUTPUT/source.XXXXXXXX")
trap '[ "$MODE" = --build ] && rm -rf "$build_dir"' EXIT
cp "$OUTPUT/downloads/libmatekbd_1.26.1.orig.tar.xz" "$build_dir/"
dpkg-source --no-check -x "$OUTPUT/downloads/libmatekbd_1.26.1-2.dsc" \
    "$build_dir/libmatekbd-1.26.1"
source_dir="$build_dir/libmatekbd-1.26.1"
mkdir -p "$source_dir/debian/patches"
for patch_file in "$PATCHES"/*.patch; do
    name="spaced-$(basename "$patch_file")"
    cp "$patch_file" "$source_dir/debian/patches/$name"
    printf '%s\n' "$name" >> "$source_dir/debian/patches/series"
done
dpkg-source --before-build "$source_dir"
cat > "$build_dir/changelog" <<EOF
libmatekbd ($VERSION) unstable; urgency=medium

  * Redraw the keyboard layout indicator after the tray has set its size, so
    it no longer starts 1 pixel wide or tiny (Spaced #605).

 -- Spaced Linux Developers <dev@spacedlinux.com>  Sun, 27 Dec 2026 00:00:00 +0000

EOF
cat "$source_dir/debian/changelog" >> "$build_dir/changelog"
mv "$build_dir/changelog" "$source_dir/debian/changelog"
printf '%s\n' "$source_dir" > "$OUTPUT/prepared-source"
echo "Prepared libmatekbd source: $source_dir"
[[ $MODE == --prepare-only ]] && exit 0

cd "$source_dir"
command -v dpkg-buildpackage >/dev/null || { echo 'Missing dpkg-buildpackage' >&2; exit 1; }
dpkg-checkbuilddeps
dpkg-source -b .
dpkg-buildpackage -us -uc -b
mkdir -p "$OUTPUT/artifacts"
for artifact in "$build_dir"/*.deb "$build_dir"/*.dsc "$build_dir"/*.tar.* \
                "$build_dir"/*.changes "$build_dir"/*.buildinfo; do
    [[ -f $artifact ]] || continue
    cp "$artifact" "$OUTPUT/artifacts/"
done
echo "libmatekbd packages and source: $OUTPUT/artifacts"
