#!/bin/bash
# Build the local-revision spaced-themes and spaced-mate-default-settings debs
# that carry the s1227a theme-polish diff, reusing the canonical
# scripts/iso/build-local-packages.sh staging helpers and versioning rules.
# Mate Control Center is built separately by build-mate-control-center-local.sh;
# all four debs land in $LOCAL_PACKAGE_OUTPUT (default build/local-packages,
# which is on the data drive through the build/ symlink).
#
# The local revision suffix keeps different bytes from reusing a published
# version; the default below is this task's, chosen 2026-12-14.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
export SPACED_SCRIPT_ROOT="$ROOT"
LOCAL_VERSION_SUFFIX="${LOCAL_VERSION_SUFFIX:-+local.s1227b}"
LOCAL_PACKAGE_OUTPUT="${LOCAL_PACKAGE_OUTPUT:-$ROOT/build/local-packages}"
export LOCAL_PACKAGE_OUTPUT
# Staging copies go through mktemp; keep them off /tmp (it is RAM).
mkdir -p "$ROOT/build/tmp-stage"
export TMPDIR="$ROOT/build/tmp-stage"
# The canonical builder's setup, path lists and helpers, without its
# unconditional stage calls (everything from stage_wallpapers on is skipped).
# Its ROOT is resolved from its own script location, which process
# substitution would break, so pin it to this checkout while extracting.
# shellcheck disable=SC1091
source <(sed -e 's|^ROOT=.*|ROOT="$SPACED_SCRIPT_ROOT"|' -e '/^stage_wallpapers$/,$d' \
    "$ROOT/scripts/iso/build-local-packages.sh")
ver="12.26.2-1${LOCAL_VERSION_SUFFIX}"

# spaced-themes: the same staging as stage_themes(), with the local revision.
stage=$(new_stage spaced-themes)
copy_overlay_paths "$stage" "${THEME_PATHS[@]}"
rm -f "$stage/usr/share/spaced-themes/cairo-dock/launchers/04-install.desktop"
for path in "$ROOT"/overlays/usr/share/themes/Spaced-*; do
    (cd "$ROOT/overlays" && cp -a --parents "${path#"$ROOT/overlays/"}" "$stage")
done
inject_brisk_icons "$stage"
sed -i "s/^Version: .*/Version: $ver/" "$stage/DEBIAN/control"
fix_perms "$stage"
build spaced-themes "$stage"
rm -rf -- "$stage"

# spaced-mate-default-settings: the same staging as stage_desktop_defaults(),
# with the local revision and its exact spaced-themes dependency matched to it.
stage=$(new_stage spaced-mate-default-settings)
copy_overlay_paths "$stage" "${SETTINGS_PATHS[@]}"
prune_skel_placeholders "$stage"
rm -f "$stage/usr/local/bin/install-spaced-linux" \
    "$stage/usr/local/bin/spaced-live-session" \
    "$stage/etc/skel/Desktop/install-spaced-linux.desktop"
external_stage=${SPACED_EXTERNAL_STAGE_DIR:-$ROOT/build/external-artifacts}
github_remote="$external_stage/spaced-github.flatpakrepo"
if [[ ! -f $github_remote ]]; then
    echo "Missing verified spaced-github descriptor; run scripts/iso/stage-external-artifacts.sh first" >&2
    exit 1
fi
install -Dm0644 "$github_remote" "$stage/usr/share/flatpak/remotes.d/spaced-github.flatpakrepo"
sed -i "s/^Version: .*/Version: $ver/" "$stage/DEBIAN/control"
sed -i "s/spaced-themes (= 12.26.2-1)/spaced-themes (= $ver)/" "$stage/DEBIAN/control"
fix_perms "$stage"
build spaced-mate-default-settings "$stage"
rm -rf -- "$stage"