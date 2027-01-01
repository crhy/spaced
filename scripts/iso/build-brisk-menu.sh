#!/bin/bash
# Build Brhysk Menu, our fork of the archived Brisk Menu (crhy/brhysk-menu),
# at a pinned commit. The fork carries the Spaced fixes that used to be
# patches here (issues #354, #391, #379, #595 and the menu-side repairs of
# WORKAROUNDS.md). The Debian binary package keeps its name and upgrade path:
# mate-applet-brisk-menu, so installed systems upgrade and the apt pin still
# matches.
set -euo pipefail
ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
MODE=${1:---build}
case "$MODE" in
    --build|--prepare-only) ;;
    *) echo "Usage: $0 [--build|--prepare-only] [output-directory]" >&2; exit 2 ;;
esac
OUTPUT=${2:-$ROOT/build/brisk-menu}
mkdir -p "$OUTPUT"
OUTPUT=$(cd "$OUTPUT" && pwd)

FORK_REPO=https://github.com/crhy/brhysk-menu
# Pinned fork with per-category deduplication, the app actions in the menu itself, Favorites, dark-theme auto,
# the application-directory watcher, the owner-leak fix, the two-menus fix and
# the translations as normal files of the repository (no submodule), and the
# per-theme layouts of #619 with favorites that move by drag and drop (branch fixes/127-layouts-619).
FORK_COMMIT=c25bfee6b912e3ad88bc143e0c7d391336ada999
VERSION=0.7.0-1+spaced$("$ROOT/scripts/calendar-version.sh" "$(<"$ROOT/VERSION")")
SOURCE=brisk-menu
PACKAGE=mate-applet-brisk-menu

for tool in git meson ninja pkg-config dpkg-deb dpkg-shlibdeps dpkg-source dpkg-architecture; do
    command -v "$tool" >/dev/null || { echo "Missing build tool: $tool" >&2; exit 1; }
done

MULTIARCH=$(dpkg-architecture -qDEB_HOST_MULTIARCH)
ARCH=$(dpkg-architecture -qDEB_HOST_ARCH)
SRC="$OUTPUT/source"

# Clone the fork at the pinned commit and prove the hash: HEAD must be the
# pinned commit. The translations are files of the fork itself, so there is no
# submodule to fetch.
mkdir -p "$OUTPUT/downloads"
# A source left by an older pin (a submodule tree, for instance) is replaced:
# the fork moves between commits with different layouts, and a checkout that
# meets untracked files of the old layout fails.
head=$(git -C "$SRC" rev-parse HEAD 2>/dev/null || true)
if [[ $head != "$FORK_COMMIT" ]]; then
    rm -rf "$SRC"
    git clone "$FORK_REPO" "$SRC"
    git -C "$SRC" checkout --quiet "$FORK_COMMIT"
fi
head=$(git -C "$SRC" rev-parse HEAD)
[[ $head == "$FORK_COMMIT" ]] || {
    echo "Fork checkout is $head, expected $FORK_COMMIT" >&2; exit 1
}
[[ -f "$SRC/subprojects/translations/meson.build" ]] || {
    echo "Fork source has no translations at $FORK_COMMIT" >&2; exit 1
}
echo "Fork source: $SRC at $head"

# Build dependencies. Inside the ISO chroot `apt-get build-dep brisk-menu`
# has them already; on a plain system the MATE development packages are
# fetched without root and unpacked into a private prefix.
DEPS="$OUTPUT/deps"
if [[ -d "$DEPS/usr/lib/$MULTIARCH/pkgconfig" ]]; then
    export PKG_CONFIG_PATH="$DEPS/usr/lib/$MULTIARCH/pkgconfig${PKG_CONFIG_PATH:+:$PKG_CONFIG_PATH}"
    export CPATH="$DEPS/usr/include${CPATH:+:$CPATH}"
    export LIBRARY_PATH="$DEPS/usr/lib/$MULTIARCH${LIBRARY_PATH:+:$LIBRARY_PATH}"
    export LD_LIBRARY_PATH="$DEPS/usr/lib/$MULTIARCH${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
fi
missing=()
for dep in gtk+-3.0 gio-unix-2.0 gdk-x11-3.0 x11 xi libmatepanelapplet-4.0 libmate-menu libnotify; do
    pkg-config --exists "$dep" || missing+=("$dep")
done
if ((${#missing[@]})); then
    declare -A dev_pkg=(
        [gtk+-3.0]=libgtk-3-dev [gio-unix-2.0]=libglib2.0-dev [gdk-x11-3.0]=libgtk-3-dev
        [x11]=libx11-dev [xi]=libxi-dev [libmatepanelapplet-4.0]=libmate-panel-applet-dev
        [libmate-menu]=libmate-menu-dev [libnotify]=libnotify-dev
    )
    declare -A run_pkg=(
        [libmatepanelapplet-4.0]=libmate-panel-applet-4-1 [libmate-menu]=libmate-menu2
        [libnotify]=libnotify4
    )
    want=()
    for dep in "${missing[@]}"; do
        want+=("${dev_pkg[$dep]}")
        [[ -n ${run_pkg[$dep]:-} ]] && want+=("${run_pkg[$dep]}")
    done
    command -v apt-get >/dev/null || { echo "Missing build dependency: ${missing[*]}" >&2; exit 1; }
    (cd "$OUTPUT/downloads" && apt-get download "${want[@]}" >/dev/null)
    mkdir -p "$DEPS"
    for deb in "$OUTPUT/downloads"/*.deb; do
        dpkg-deb -x "$deb" "$DEPS"
    done
    # The unpacked .pc files still point at /usr; make them resolve inside
    # the private prefix so pkg-config finds the MATE headers and libraries.
    find "$DEPS/usr/lib/$MULTIARCH/pkgconfig" -name '*.pc' -exec \
        sed -i "s|^prefix=/usr|prefix=$DEPS/usr|" {} +
    export PKG_CONFIG_PATH="$DEPS/usr/lib/$MULTIARCH/pkgconfig${PKG_CONFIG_PATH:+:$PKG_CONFIG_PATH}"
    export CPATH="$DEPS/usr/include${CPATH:+:$CPATH}"
    export LIBRARY_PATH="$DEPS/usr/lib/$MULTIARCH${LIBRARY_PATH:+:$LIBRARY_PATH}"
    export LD_LIBRARY_PATH="$DEPS/usr/lib/$MULTIARCH${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
fi

BUILD="$SRC/build"
meson setup "$BUILD" -Dprefix=/usr -Dsysconfdir=/etc \
    -Dlibexecdir="/usr/lib/$MULTIARCH/brisk-menu" "$SRC"
ninja -C "$BUILD"

STAGE="$OUTPUT/stage"
rm -rf "$STAGE"
DESTDIR="$STAGE" meson install -C "$BUILD"

# Shared-library dependencies of the built binary, as Debian computes them.
# dpkg-shlibdeps only needs the package name to scan the tree.
mkdir -p "$STAGE/debian"
{
    printf 'Source: %s\nSection: x11\nPriority: optional\n' "$SOURCE"
    printf 'Maintainer: Spaced Linux Developers <dev@spacedlinux.com>\n\n'
    printf 'Package: %s\nArchitecture: %s\nDescription: Brhysk Menu (dependency scan)\n' \
        "$PACKAGE" "$ARCH"
} > "$STAGE/debian/control"
rm -f "$OUTPUT/shlibs.substvars"
# Scan in a clean environment: the private deps prefix in LD_LIBRARY_PATH
# would make dpkg-shlibdeps resolve libraries inside the prefix, where no
# package dependency information exists.
(cd "$STAGE" && env -u LD_LIBRARY_PATH -u PKG_CONFIG_PATH -u LIBRARY_PATH -u CPATH \
    dpkg-shlibdeps -T"$OUTPUT/shlibs.substvars" \
    "usr/lib/$MULTIARCH/brisk-menu/brisk-menu" >/dev/null 2>&1) || true
SHLIBS=$(sed -n 's/^shlibs:Depends=//p' "$OUTPUT/shlibs.substvars" 2>/dev/null) || SHLIBS=
rm -rf "$STAGE/debian"

# Debian binary package: Source brisk-menu, binary mate-applet-brisk-menu,
# the name installed systems already have.
cat > "$OUTPUT/control" <<EOF
Source: $SOURCE
Section: x11
Priority: optional
Maintainer: Spaced Linux Developers <dev@spacedlinux.com>
Build-Depends: debhelper-compat (= 13), dpkg-dev, meson, ninja-build, pkg-config,
 libgtk-3-dev, libmate-menu-dev, libmate-panel-applet-dev, libnotify-dev,
 libglib2.0-dev, libx11-dev, libxi-dev
Standards-Version: 4.6.1
Rules-Requires-Root: no
Homepage: https://github.com/crhy/brhysk-menu

Package: $PACKAGE
Version: $VERSION
Architecture: $ARCH
Maintainer: Spaced Linux Developers <dev@spacedlinux.com>
Depends: mate-panel (>= 1.22.0)${SHLIBS:+, $SHLIBS}
Description: Brhysk Menu MATE Panel Applet (Spaced fork of Brisk Menu)
 Brhysk Menu is the fast menu of Spaced Linux: the fork of the archived
 Brisk Menu with Spaced's application context actions, the per-user menu
 icon, its own application list per menu on the panel, and a dark variant
 that follows the desktop theme.
EOF

mkdir -p "$STAGE/usr/share/doc/$PACKAGE"
cat > "$OUTPUT/changelog" <<EOF
$SOURCE ($VERSION) ceres; urgency=medium

  * Build from the fork crhy/brhysk-menu at the pinned commit instead of
    Devuan's 0.6.2 source with four patches: the Spaced context actions,
    the Mozo editor preference, the per-user menu icon and the per-instance
    app list are all in the fork, with the menu-side repairs of the Spaced
    workarounds (dark theme follows the desktop, new application directories
    are noticed, the applet owner leak is fixed).

 -- Spaced Linux Developers <dev@spacedlinux.com>  $(date -u '+%a, %d %b %Y %H:%M:%S +0000')

EOF
cat > "$STAGE/usr/share/doc/$PACKAGE/copyright" <<'EOF'
Format: https://www.debian.org/doc/packaging-manuals/copyright-format/1.0/

Files: *
Copyright: 2016-2020 Brisk Menu Developers
License: GPL-2.0

Files: data/*.css data/icons/*
Copyright: CC-BY-SA 4.0
License: CC-BY-SA-4.0
EOF

# The binary package's changelog and control: dpkg-deb takes one paragraph,
# so the source name rides along as its Source field.
mkdir -p "$STAGE/DEBIAN" "$STAGE/usr/share/doc/$PACKAGE"
{
    printf 'Source: %s\n' "$SOURCE"
    sed -n "/^Package: $PACKAGE\$/,\$p" "$OUTPUT/control"
    # The fork commit the package was built from: the version alone does not
    # change with a new pin, and a stale build passed the stage check (#619).
    printf 'Spaced-Fork-Commit: %s\n' "$FORK_COMMIT"
} > "$STAGE/DEBIAN/control"
cp "$OUTPUT/changelog" "$STAGE/usr/share/doc/$PACKAGE/changelog.Debian"
gzip -9n "$STAGE/usr/share/doc/$PACKAGE/changelog.Debian"

# The source package beside the binary: orig tarball, debian tarball and dsc,
# the names scripts/build-apt-repo.sh publishes.
SRCTREE="$OUTPUT/srcpkg/$SOURCE-0.7.0"
rm -rf "$OUTPUT/srcpkg" "$OUTPUT/artifacts"
mkdir -p "$SRCTREE/debian/source" "$OUTPUT/artifacts"
cp -a "$SRC/." "$SRCTREE/"
rm -rf "$SRCTREE/build"
find "$SRCTREE" -name .git -exec rm -rf {} + 2>/dev/null || true
cp "$OUTPUT/control" "$SRCTREE/debian/control"
cp "$OUTPUT/changelog" "$SRCTREE/debian/changelog"
printf '3.0 (quilt)\n' > "$SRCTREE/debian/source/format"
printf '%s\n' "$SRCTREE" > "$OUTPUT/prepared-source"
echo "Prepared fork source: $SRCTREE"
[[ $MODE == --prepare-only ]] && exit 0

# The upstream tarball dpkg-source needs beside the source tree: the fork
# source without the build directory or git metadata.
( cd "$OUTPUT" && tar --exclude='.git' --exclude='./build' \
    -cJf "${SOURCE}_0.7.0.orig.tar.xz" -C "$SRC" . )
( cd "$OUTPUT" && dpkg-source -b "$SRCTREE" >/dev/null )
( cd "$STAGE" && dpkg-deb --build . "$OUTPUT/artifacts/${PACKAGE}_${VERSION}_${ARCH}.deb" >/dev/null )
for artifact in "$OUTPUT"/"$SOURCE"_*.dsc "$OUTPUT"/"$SOURCE"_*.orig.tar.* "$OUTPUT"/"$SOURCE"_*.debian.tar.*; do
    [[ -f $artifact ]] && mv "$artifact" "$OUTPUT/artifacts/"
done
echo "Brhysk Menu package and source: $OUTPUT/artifacts"