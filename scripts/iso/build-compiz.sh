#!/bin/bash
# Build a tracked source package; never byte-patch installed MATE libraries.
set -euo pipefail
ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
MODE=${1:---build}
case "$MODE" in
    --build|--prepare-only) ;;
    *) echo "Usage: $0 [--build|--prepare-only] [output-directory]" >&2; exit 2 ;;
esac
OUTPUT=${2:-$ROOT/build/compiz}
mkdir -p "$OUTPUT"
OUTPUT=$(cd "$OUTPUT" && pwd)
PATCHES="$ROOT/patches/compiz"
VERSION=2:0.8.18-9+spaced27.2
for tool in curl sha256sum dpkg-source patch; do
    command -v "$tool" >/dev/null || { echo "Missing build tool: $tool" >&2; exit 1; }
done

mkdir -p "$OUTPUT/downloads"
while read -r digest filename; do
    [ -n "$filename" ] || continue
    target="$OUTPUT/downloads/$filename"
    if ! { [ -f "$target" ] && printf '%s  %s\n' "$digest" "$target" | sha256sum --check --status; }; then
        curl --fail --silent --show-error --location --retry 3 --connect-timeout 30 --max-time 600 \
            "https://pkgmaster.devuan.org/merged/pool/DEBIAN/main/c/compiz/$filename" -o "$target.part"
        printf '%s  %s\n' "$digest" "$target.part" | sha256sum --check --status
        mv "$target.part" "$target"
    fi
done < "$PATCHES/sources.sha256"

build_dir=$(mktemp -d "$OUTPUT/source.XXXXXXXX")
trap '[ "$MODE" = --build ] && rm -rf "$build_dir"' EXIT
cp "$OUTPUT/downloads/compiz_0.8.18.orig.tar.xz" "$build_dir/"
# The descriptor and every archive were verified against the tracked hashes.
dpkg-source --no-check -x "$OUTPUT/downloads/compiz_0.8.18-9.dsc" "$build_dir/compiz-0.8.18"
source_dir="$build_dir/compiz-0.8.18"
for patch_file in "$PATCHES"/*.patch; do
    name="spaced-$(basename "$patch_file")"
    cp "$patch_file" "$source_dir/debian/patches/$name"
    printf '%s\n' "$name" >> "$source_dir/debian/patches/series"
done
dpkg-source --before-build "$source_dir"
cat > "$build_dir/changelog" <<EOF
compiz ($VERSION) unstable; urgency=medium

  * core: wait with a changed plug-in list until the screen grab has ended. A
    theme change while the cube was turned left the keyboard and the mouse
    dead until Compiz was restarted.

 -- Spaced Linux Developers <dev@spacedlinux.com>  Fri, 01 Jan 2027 00:00:00 +0000

compiz (2:0.8.18-9+spaced27.1) unstable; urgency=medium

  * core: find each option in the metadata once instead of searching the
    whole translated metadata file for every setting; start-up takes 100 ms
    less CPU time.
  * core: log X errors instead of dropping them: each kind once, then at 10,
    100, 1000, ... errors of that kind.

 -- Spaced Linux Developers <dev@spacedlinux.com>  Wed, 23 Dec 2026 00:00:00 +0000

compiz (2:0.8.18-9+spaced12.26.4) unstable; urgency=medium

  * core: never manage, grab or configure a window that has left the root
    window, and never send it a synthetic ConfigureNotify; panel applets
    stayed 1 pixel wide after login (Spaced #601).
  * gtk-window-decorator: do not abort when the session bus is unavailable
    (Spaced #601).
  * decoration: protect decorator pixmaps while creating GLX/Damage references
    so a concurrent theme change cannot trigger the fallback window manager.
  * gtk-window-decorator: put the title-bar button click areas where the
    buttons are drawn instead of 10 px left of and below them (Spaced #279).
  * screenshot: name captures with the local date and time, retaining a
    collision suffix for multiple captures in one second (Spaced #362).
  * core: never wait without a time limit for the refresh signal; a lost one
    left a black screen for the whole session (Spaced #459).

 -- Spaced Linux Developers <dev@spacedlinux.com>  Fri, 11 Dec 2026 00:00:00 +0000

EOF
cat "$source_dir/debian/changelog" >> "$build_dir/changelog"
mv "$build_dir/changelog" "$source_dir/debian/changelog"
printf '%s\n' "$source_dir" > "$OUTPUT/prepared-source"
echo "Prepared Compiz source: $source_dir"
[ "$MODE" = --prepare-only ] && exit 0

cd "$source_dir"
command -v dpkg-buildpackage >/dev/null || { echo 'Missing dpkg-buildpackage' >&2; exit 1; }
dpkg-checkbuilddeps
dpkg-source -b .
dpkg-buildpackage -us -uc -b
mkdir -p "$OUTPUT/artifacts"
for artifact in "$build_dir"/*.deb "$build_dir"/*.dsc "$build_dir"/*.tar.* \
                "$build_dir"/*.changes "$build_dir"/*.buildinfo; do
    [ -f "$artifact" ] || continue
    cp "$artifact" "$OUTPUT/artifacts/"
done
echo "Compiz packages and source: $OUTPUT/artifacts"
