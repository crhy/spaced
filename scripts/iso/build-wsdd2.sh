#!/bin/bash
# Build only the opt-in WSD responder. Do not install a second init service.
set -euo pipefail
root=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
out=${1:-"$root/build/wsdd2"}
archive=wsdd2_1.8.7+dfsg.orig.tar.xz
digest=2b1e7720435a1e067388660ec3edb321a4c91b4f9d0928ba27d0a8d89b7ef3b9
mkdir -p "$out"
out=$(cd "$out" && pwd)
work=$(mktemp -d "$out/source.XXXXXXXX")
trap 'rm -rf "$work"' EXIT
if [ ! -f "$out/$archive" ]; then
    curl -fsSL --retry 3 --max-time 180 "https://pkgmaster.devuan.org/merged/pool/DEBIAN/main/w/wsdd2/$archive" -o "$work/$archive"
    printf '%s  %s\n' "$digest" "$work/$archive" | sha256sum -c -
    mv "$work/$archive" "$out/$archive"
fi
printf '%s  %s\n' "$digest" "$out/$archive" | sha256sum -c -
tar -xf "$out/$archive" -C "$work" --strip-components=1
patch -d "$work" -p1 --fuzz=0 < "$root/patches/wsdd2/soap-utf8.patch"
make -C "$work" wsdd2 CFLAGS="-O2 -fPIE -fstack-protector-strong -D_FORTIFY_SOURCE=2" \
    LDFLAGS="-pie -Wl,-z,relro,-z,now"
install -m755 "$work/wsdd2" "$out/wsdd2"
install -m644 "$work/LICENSE" "$out/LICENSE"
