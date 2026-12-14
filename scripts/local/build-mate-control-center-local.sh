#!/bin/bash
# Build the locally revised MATE Control Center (the #476 theme-chooser patch)
# in an isolated Devuan chroot, the way the release build does it, but with
# only this package's build dependencies and only this package. Mirrors the
# isolation pattern of scripts/iso/build-marco-chroot.sh.
#
# Usage: scripts/local/build-mate-control-center-local.sh
# Elevates with pkexec (the chroot needs root) and uses the desktop
# authentication prompt; never waits on sudo stdin. Re-running skips the
# bootstrap and the build when the local-version artifacts already exist.
set -euo pipefail
ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
VERSION="${SPACED_MCC_VERSION:-1.28.1-1+spaced12.26.2+local.s1227b}"
CHROOT="$ROOT/build/marco/chroot-mcc"
MIRROR=${SPACED_DEVUAN_MIRROR:-http://pkgmaster.devuan.org/merged}
KEYRING=/usr/share/keyrings/devuan-archive-keyring.pgp
[ -f "$KEYRING" ] || KEYRING="$ROOT/config/keyrings/devuan-archive-keyring.pgp"
BUILD_LINK_TARGET=
if [[ -L "$ROOT/build" ]]; then
    BUILD_LINK_TARGET=$(readlink -f "$ROOT/build")
    [[ -n $BUILD_LINK_TARGET && $BUILD_LINK_TARGET == /* ]] || {
        echo "Cannot resolve the build directory symlink safely" >&2
        exit 1
    }
fi
if [ "$(id -u)" -ne 0 ]; then
    exec pkexec bash "$ROOT/scripts/local/build-mate-control-center-local.sh" "$@"
fi
if [ "${1:-}" != --inside ]; then
    exec unshare --mount --propagation private -- bash "$ROOT/scripts/local/build-mate-control-center-local.sh" --inside
fi
command -v debootstrap >/dev/null || apt-get install -y debootstrap
mkdir -p "$ROOT/build/marco"
if [ ! -f "$CHROOT/.spaced-bootstrap-complete" ]; then
    debootstrap --keyring="$KEYRING" \
        --variant=minbase ceres "$CHROOT" "$MIRROR" sid
    touch "$CHROOT/.spaced-bootstrap-complete"
fi
cleanup() {
    mountpoints=("$CHROOT/workspace" "$CHROOT/proc" "$CHROOT/sys" "$CHROOT/dev" "$CHROOT")
    [[ -z $BUILD_LINK_TARGET ]] || mountpoints=("$CHROOT$BUILD_LINK_TARGET" "${mountpoints[@]}")
    for mountpoint in "${mountpoints[@]}"; do
        umount --recursive "$mountpoint" 2>/dev/null || true
    done
}
trap cleanup EXIT
mount --bind "$CHROOT" "$CHROOT"
mount --make-rslave "$CHROOT"
mkdir -p "$CHROOT"/{dev,proc,sys,workspace}
mount --rbind /dev "$CHROOT/dev"
mount --make-rslave "$CHROOT/dev"
mount -t proc proc "$CHROOT/proc"
mount --rbind /sys "$CHROOT/sys"
mount --make-rslave "$CHROOT/sys"
mount --bind "$ROOT" "$CHROOT/workspace"
if [[ -n $BUILD_LINK_TARGET ]]; then
    mkdir -p "$CHROOT$BUILD_LINK_TARGET"
    mount --bind "$BUILD_LINK_TARGET" "$CHROOT$BUILD_LINK_TARGET"
fi
printf '#!/bin/sh\nexit 101\n' > "$CHROOT/usr/sbin/policy-rc.d"
chmod 755 "$CHROOT/usr/sbin/policy-rc.d"
install -Dm0644 "$KEYRING" "$CHROOT/usr/share/keyrings/spaced-devuan-build.pgp"
cat > "$CHROOT/etc/apt/sources.list" <<EOF
deb [signed-by=/usr/share/keyrings/spaced-devuan-build.pgp] $MIRROR ceres main
deb-src [signed-by=/usr/share/keyrings/spaced-devuan-build.pgp] $MIRROR ceres main
EOF
cp -L /etc/resolv.conf "$CHROOT/etc/resolv.conf"
chroot "$CHROOT" /usr/bin/env DEBIAN_FRONTEND=noninteractive \
    apt-get -o APT::Update::Error-Mode=any update
chroot "$CHROOT" /usr/bin/env DEBIAN_FRONTEND=noninteractive \
    apt-get install -y --no-install-recommends build-essential ca-certificates curl dpkg-dev \
        pkg-config libgtk-3-dev
if ! SPACED_MCC_VERSION="$VERSION" "$ROOT/scripts/iso/stage-mate-control-center.sh" --check 2>/dev/null; then
    chroot "$CHROOT" /usr/bin/env DEBIAN_FRONTEND=noninteractive \
        apt-get build-dep -y --no-install-recommends mate-control-center
    chroot "$CHROOT" /usr/bin/env DEB_BUILD_OPTIONS=parallel=4 SPACED_MCC_VERSION="$VERSION" \
        bash /workspace/scripts/iso/build-mate-control-center.sh --build /workspace/build/mate-control-center
fi
if [ -n "${PKEXEC_UID:-}" ]; then
    chown -R "$PKEXEC_UID" "$ROOT/build/mate-control-center"
fi