#!/bin/bash
set -euo pipefail

# Build the Spaced Linux apt repository into ./spaced-apt
# (suitable for publishing to GitHub Pages, e.g. https://crhy.github.io/spaced-apt).
#
# Usage: bash scripts/build-apt-repo.sh [output-dir]
# Output defaults to ./spaced-apt
# Metadata is signed by the same pinned Spaced key delivered in the image.
# Old package files remain available to clients holding an earlier index.

ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
OUT="${1:-$ROOT/spaced-apt}"
DIST=${SPACED_APT_SUITE:-spaced}
case "$DIST" in spaced|spaced-testing) ;; *) echo "Unknown Spaced archive suite: $DIST" >&2; exit 2 ;; esac
COMP="main"
SIGNING_KEY=${SPACED_APT_SIGNING_KEY:-6C16F77C2DAE19D262CFD9F0CC05F885576EBB05}

# A published archive must expire when it stops being republished, so a frozen,
# replayed or unsynced copy cannot be installed forever. 180 days is deliberate:
# Spaced publishes about monthly, and an expired Release breaks apt update.
VALID_DAYS=${SPACED_APT_VALID_DAYS:-180}
[[ "$VALID_DAYS" =~ ^[1-9][0-9]*$ ]] || {
    echo "SPACED_APT_VALID_DAYS must be a positive integer, got: $VALID_DAYS" >&2
    exit 2
}

mkdir -p "$OUT"
OUT=$(cd "$OUT" && pwd)
binary_dir="$OUT/dists/$DIST/$COMP/binary-amd64"
source_dir="$OUT/dists/$DIST/$COMP/source"

package_work=$(mktemp -d)
cleanup() {
    rm -rf -- "$package_work"
}
trap cleanup EXIT HUP INT TERM

# Refuse a substituted signing identity before touching repository metadata.
# During a key rotation the shipped keyring legitimately holds more than one
# key (a08-12): the signing key must be one the clients carry, i.e. any
# fingerprint in the shipped keyring, not only the first record.
key_fingerprints=$(gpg --batch --show-keys --with-colons \
    "$ROOT/overlays/usr/share/keyrings/spaced-archive-keyring.gpg" \
    | awk -F: '$1 == "fpr" {print $10}')
if [[ -z $key_fingerprints ]] || ! grep -qxF -- "$SIGNING_KEY" <<<"$key_fingerprints"; then
    echo "Signing key does not match the shipped archive key" >&2; exit 1;
fi
gpg --batch --list-secret-keys "$SIGNING_KEY" >/dev/null
metadata=$package_work/metadata
mkdir -p "$metadata/$COMP/binary-amd64" "$metadata/$COMP/source" "$package_work/verify-key"
chmod 0700 "$package_work/verify-key"

echo "Staging verified standalone release artifacts…"
SPACED_TARGET_ARCH=amd64 \
SPACED_IMAGE_ROOT="$package_work/image" \
SPACED_EXTERNAL_STAGE_DIR="$package_work/external" \
LOCAL_PACKAGE_OUTPUT="$package_work/packages" \
    bash "$ROOT/scripts/iso/stage-external-artifacts.sh" >/dev/null

echo "Building local packages…"
SPACED_EXTERNAL_STAGE_DIR="$package_work/external" \
LOCAL_PACKAGE_OUTPUT="$package_work/packages" \
    bash "$ROOT/scripts/iso/build-local-packages.sh" >/dev/null

# Stage the whole repository tree in the work directory. Nothing below touches
# $OUT until the final commit step, so a failed run leaves the repository
# byte-identical (a08-07). The already published packages and sources are
# linked in with relative symlinks: apt-ftparchive and publish() read through
# them, so the regenerated indexes keep describing them without copying their
# bytes a second time.
repo_stage=$package_work/repo
binary_stage=$repo_stage/dists/$DIST/$COMP/binary-amd64
source_stage=$repo_stage/dists/$DIST/$COMP/source
mkdir -p "$binary_stage" "$source_stage"

for package in "$package_work/packages"/*.deb; do
    name=${package##*/}
    published="$binary_dir/$name"
    if [[ -e "$published" ]] && ! cmp -s "$package" "$published"; then
        echo "Refusing to replace published package bytes: $published. Bump its version." >&2
        exit 1
    fi
    cp "$package" "$binary_stage/$name"
done
for existing in "$binary_dir"/*.deb; do
    [[ -e "$existing" ]] || continue
    name=${existing##*/}
    if [[ -e "$binary_stage/$name" ]]; then
        continue
    fi
    ln -s "$(realpath --relative-to="$binary_stage" "$existing")" "$binary_stage/$name"
done

# The X server's development, source and headless binaries stay out of the
# desktop image (audit rows a07-03 and a07-10); publish them to the archive
# so an installed system can install the version-matched set.
xorg_artifacts=${SPACED_XORG_ARTIFACT_DIR:-$ROOT/build/xorg-server/artifacts}
for source in "$xorg_artifacts"/xserver-xorg-dev_*.deb \
              "$xorg_artifacts"/xnest_*.deb \
              "$xorg_artifacts"/xserver-xephyr_*.deb \
              "$xorg_artifacts"/xorg-server-source_*.deb \
              "$xorg_artifacts"/xvfb_*.deb; do
    [[ -f "$source" ]] || { echo "Missing corresponding xorg-server binary: $source" >&2; exit 1; }
    destination="$binary_stage/${source##*/}"
    # An already published revision is linked in above; never write through it.
    if [[ -e "$destination" ]]; then
        cmp -s "$source" "$destination" && continue
        echo "Refusing to replace published package bytes: $binary_dir/${source##*/}. Bump its version." >&2
        exit 1
    fi
    cp "$source" "$destination"
done

# The rest of the image loader and of the keyboard library wants the library in
# its own exact version, or is of use to developers only.
glycin_artifacts=${SPACED_GLYCIN_ARTIFACT_DIR:-$ROOT/build/glycin/artifacts}
libmatekbd_artifacts=${SPACED_LIBMATEKBD_ARTIFACT_DIR:-$ROOT/build/libmatekbd/artifacts}
for source in "$glycin_artifacts"/glycin-thumbnailers_*.deb \
              "$glycin_artifacts"/libglycin-2-dev_*.deb \
              "$glycin_artifacts"/gir1.2-gly-2_*.deb \
              "$glycin_artifacts"/libglycin-gtk4-2-0_*.deb \
              "$glycin_artifacts"/libglycin-gtk4-2-dev_*.deb \
              "$glycin_artifacts"/gir1.2-glygtk4-2_*.deb \
              "$libmatekbd_artifacts"/libmatekbd-dev_*.deb \
              "$libmatekbd_artifacts"/gir1.2-matekbd-1.0_*.deb; do
    [[ -f "$source" ]] || { echo "Missing corresponding rebuilt binary: $source" >&2; exit 1; }
    destination="$binary_stage/${source##*/}"
    if [[ -e "$destination" ]]; then
        cmp -s "$source" "$destination" && continue
        echo "Refusing to replace published package bytes: $binary_dir/${source##*/}. Bump its version." >&2
        exit 1
    fi
    cp "$source" "$destination"
done

cd "$binary_stage"

echo "Generating Packages index…"
apt-ftparchive packages . > "$metadata/$COMP/binary-amd64/Packages"
# Filename must be relative to the repository root (where apt resolves
# downloads from), not binary-amd64.
sed -i "s|^Filename: \./|Filename: dists/$DIST/$COMP/binary-amd64/|" "$metadata/$COMP/binary-amd64/Packages"
python3 -I "$ROOT/overlays/usr/lib/spaced-linux/spaced_peers.py" publish \
    "$metadata/$COMP/binary-amd64/Packages" "$binary_stage"
gzip -n9c "$metadata/$COMP/binary-amd64/Packages" > "$metadata/$COMP/binary-amd64/Packages.gz"

# Publish the corresponding patched Marco sources beside the binaries.
# Keep old source archives immutable just like the binary packages.
marco_artifacts=${SPACED_MARCO_ARTIFACT_DIR:-$ROOT/build/marco/artifacts}
for source in "$marco_artifacts"/marco_*.dsc "$marco_artifacts"/marco_*.orig.tar.* "$marco_artifacts"/marco_*.debian.tar.*; do
    [[ -f "$source" ]] || { echo "Missing corresponding Marco source: $source" >&2; exit 1; }
    destination="$source_stage/${source##*/}"
    published="$source_dir/${source##*/}"
    if [[ -e "$published" ]] && ! cmp -s "$source" "$published"; then
        echo "Refusing to replace published source bytes: $published" >&2; exit 1
    fi
    cp "$source" "$destination"
done
# The rebuilt Compiz (decorator click-area fix, issue #279) is published with its source the same way.
compiz_artifacts=${SPACED_COMPIZ_ARTIFACT_DIR:-$ROOT/build/compiz/artifacts}
for source in "$compiz_artifacts"/compiz_*.dsc "$compiz_artifacts"/compiz_*.orig.tar.* "$compiz_artifacts"/compiz_*.debian.tar.*; do
    [[ -f "$source" ]] || { echo "Missing corresponding Compiz source: $source" >&2; exit 1; }
    destination="$source_stage/${source##*/}"
    published="$source_dir/${source##*/}"
    if [[ -e "$published" ]] && ! cmp -s "$source" "$published"; then
        echo "Refusing to replace published source bytes: $published" >&2; exit 1
    fi
    cp "$source" "$destination"
done
# Publish the Enhanced Zoom fix with its corresponding sources.
compiz_plugins_main_artifacts=${SPACED_COMPIZ_PLUGINS_MAIN_ARTIFACT_DIR:-$ROOT/build/compiz-plugins-main/artifacts}
for source in "$compiz_plugins_main_artifacts"/compiz-plugins-main_*.dsc "$compiz_plugins_main_artifacts"/compiz-plugins-main_*.orig.tar.* "$compiz_plugins_main_artifacts"/compiz-plugins-main_*.debian.tar.*; do
    [[ -f "$source" ]] || { echo "Missing corresponding Compiz main plugins source: $source" >&2; exit 1; }
    destination="$source_stage/${source##*/}"
    published="$source_dir/${source##*/}"
    if [[ -e "$published" ]] && ! cmp -s "$source" "$published"; then
        echo "Refusing to replace published source bytes: $published" >&2; exit 1
    fi
    cp "$source" "$destination"
done
# Publish the corresponding Caja source alongside the rebuilt binaries.
caja_artifacts=${SPACED_CAJA_ARTIFACT_DIR:-$ROOT/build/caja/artifacts}
for source in "$caja_artifacts"/caja_*.dsc "$caja_artifacts"/caja_*.orig.tar.* "$caja_artifacts"/caja_*.debian.tar.*; do
    [[ -f "$source" ]] || { echo "Missing corresponding Caja source: $source" >&2; exit 1; }
    destination="$source_stage/${source##*/}"
    published="$source_dir/${source##*/}"
    if [[ -e "$published" ]] && ! cmp -s "$source" "$published"; then
        echo "Refusing to replace published source bytes: $published" >&2; exit 1
    fi
    cp "$source" "$destination"
done
# Publish the image loader's source beside its rebuilt binaries.
for source in "$glycin_artifacts"/glycin_*.dsc "$glycin_artifacts"/glycin_*.orig.tar.* "$glycin_artifacts"/glycin_*.debian.tar.*; do
    [[ -f "$source" ]] || { echo "Missing corresponding glycin source: $source" >&2; exit 1; }
    destination="$source_stage/${source##*/}"
    published="$source_dir/${source##*/}"
    if [[ -e "$published" ]] && ! cmp -s "$source" "$published"; then
        echo "Refusing to replace published source bytes: $published" >&2; exit 1
    fi
    cp "$source" "$destination"
done
# Publish the keyboard library's source beside its rebuilt binaries.
for source in "$libmatekbd_artifacts"/libmatekbd_*.dsc "$libmatekbd_artifacts"/libmatekbd_*.orig.tar.* "$libmatekbd_artifacts"/libmatekbd_*.debian.tar.*; do
    [[ -f "$source" ]] || { echo "Missing corresponding libmatekbd source: $source" >&2; exit 1; }
    destination="$source_stage/${source##*/}"
    published="$source_dir/${source##*/}"
    if [[ -e "$published" ]] && ! cmp -s "$source" "$published"; then
        echo "Refusing to replace published source bytes: $published" >&2; exit 1
    fi
    cp "$source" "$destination"
done
# Publish the volume control's source beside its rebuilt binaries.
mate_media_artifacts=${SPACED_MATE_MEDIA_ARTIFACT_DIR:-$ROOT/build/mate-media/artifacts}
for source in "$mate_media_artifacts"/mate-media_*.dsc "$mate_media_artifacts"/mate-media_*.orig.tar.* "$mate_media_artifacts"/mate-media_*.debian.tar.*; do
    [[ -f "$source" ]] || { echo "Missing corresponding mate-media source: $source" >&2; exit 1; }
    destination="$source_stage/${source##*/}"
    published="$source_dir/${source##*/}"
    if [[ -e "$published" ]] && ! cmp -s "$source" "$published"; then
        echo "Refusing to replace published source bytes: $published" >&2; exit 1
    fi
    cp "$source" "$destination"
done
# The Users app's rebuilt source (password strength as advice, #669).
user_admin_artifacts=${SPACED_MATE_USER_ADMIN_ARTIFACT_DIR:-$ROOT/build/mate-user-admin/artifacts}
for source in "$user_admin_artifacts"/mate-user-admin_*.dsc "$user_admin_artifacts"/mate-user-admin_*.orig.tar.* "$user_admin_artifacts"/mate-user-admin_*.debian.tar.*; do
    [[ -f "$source" ]] || { echo "Missing corresponding mate-user-admin source: $source" >&2; exit 1; }
    destination="$source_stage/${source##*/}"
    published="$source_dir/${source##*/}"
    if [[ -e "$published" ]] && ! cmp -s "$source" "$published"; then
        echo "Refusing to replace published source bytes: $published" >&2; exit 1
    fi
    cp "$source" "$destination"
done
# The elogind power-action crash fix is shipped with its complete source.
elogind_artifacts=${SPACED_ELOGIND_ARTIFACT_DIR:-$ROOT/build/elogind/artifacts}
for source in "$elogind_artifacts"/elogind_*.dsc "$elogind_artifacts"/elogind_*.orig.tar.* "$elogind_artifacts"/elogind_*.debian.tar.*; do
    [[ -f "$source" ]] || { echo "Missing corresponding elogind source: $source" >&2; exit 1; }
    destination="$source_stage/${source##*/}"
    published="$source_dir/${source##*/}"
    if [[ -e "$published" ]] && ! cmp -s "$source" "$published"; then
        echo "Refusing to replace published source bytes: $published" >&2; exit 1
    fi
    cp "$source" "$destination"
done
# Publish Brisk Menu's context-action source with its replacement binary.
brisk_artifacts=${SPACED_BRISK_MENU_ARTIFACT_DIR:-$ROOT/build/brisk-menu/artifacts}
for source in "$brisk_artifacts"/brisk-menu_*.dsc "$brisk_artifacts"/brisk-menu_*.orig.tar.* "$brisk_artifacts"/brisk-menu_*.debian.tar.*; do
    [[ -f "$source" ]] || { echo "Missing corresponding Brisk Menu source: $source" >&2; exit 1; }
    destination="$source_stage/${source##*/}"
    published="$source_dir/${source##*/}"
    if [[ -e "$published" ]] && ! cmp -s "$source" "$published"; then
        echo "Refusing to replace published source bytes: $published" >&2; exit 1
    fi
    cp "$source" "$destination"
done
# Publish MATE Control Center's shortcut-editor source with its binaries.
mate_control_center_artifacts=${SPACED_MATE_CONTROL_CENTER_ARTIFACT_DIR:-$ROOT/build/mate-control-center/artifacts}
for source in "$mate_control_center_artifacts"/mate-control-center_*.dsc \
              "$mate_control_center_artifacts"/mate-control-center_*.orig.tar.* \
              "$mate_control_center_artifacts"/mate-control-center_*.debian.tar.*; do
    [[ -f "$source" ]] || { echo "Missing corresponding MATE Control Center source: $source" >&2; exit 1; }
    destination="$source_stage/${source##*/}"
    published="$source_dir/${source##*/}"
    if [[ -e "$published" ]] && ! cmp -s "$source" "$published"; then
        echo "Refusing to replace published source bytes: $published" >&2; exit 1
    fi
    cp "$source" "$destination"
done
# Publish mate-panel's applet-retry source with its binaries.
mate_panel_artifacts=${SPACED_MATE_PANEL_ARTIFACT_DIR:-$ROOT/build/mate-panel/artifacts}
for source in "$mate_panel_artifacts"/mate-panel_*.dsc \
              "$mate_panel_artifacts"/mate-panel_*.orig.tar.* \
              "$mate_panel_artifacts"/mate-panel_*.debian.tar.*; do
    [[ -f "$source" ]] || { echo "Missing corresponding mate-panel source: $source" >&2; exit 1; }
    destination="$source_stage/${source##*/}"
    published="$source_dir/${source##*/}"
    if [[ -e "$published" ]] && ! cmp -s "$source" "$published"; then
        echo "Refusing to replace published source bytes: $published" >&2; exit 1
    fi
    cp "$source" "$destination"
done
# The rebuilt X server (amdgpu ABI fix, issue #298) is a format 1.0 source;
# xorg_artifacts is defined above, where its binaries are published.
for source in "$xorg_artifacts"/xorg-server_*.dsc "$xorg_artifacts"/xorg-server_*.orig.tar.* "$xorg_artifacts"/xorg-server_*.diff.gz; do
    [[ -f "$source" ]] || { echo "Missing corresponding xorg-server source: $source" >&2; exit 1; }
    destination="$source_stage/${source##*/}"
    published="$source_dir/${source##*/}"
    if [[ -e "$published" ]] && ! cmp -s "$source" "$published"; then
        echo "Refusing to replace published source bytes: $published" >&2; exit 1
    fi
    cp "$source" "$destination"
done
# Link the already published source archives into the staged tree so the
# regenerated Sources index keeps describing them.
for existing in "$source_dir"/*; do
    [[ -e "$existing" ]] || continue
    name=${existing##*/}
    if [[ -e "$source_stage/$name" ]]; then
        continue
    fi
    ln -s "$(realpath --relative-to="$source_stage" "$existing")" "$source_stage/$name"
done
(cd "$source_stage" && apt-ftparchive sources .) > "$metadata/$COMP/source/Sources"
sed -i "s|^Directory: \.$|Directory: dists/$DIST/$COMP/source|" "$metadata/$COMP/source/Sources"
gzip -n9c "$metadata/$COMP/source/Sources" > "$metadata/$COMP/source/Sources.gz"

cd "$metadata"
echo "Generating Release metadata…"
apt-ftparchive -o APT::FTPArchive::Release::Origin="Spaced Linux" \
               -o APT::FTPArchive::Release::Label="Spaced Linux apt repository" \
               -o APT::FTPArchive::Release::Suite="$DIST" \
               -o APT::FTPArchive::Release::Codename="$DIST" \
               -o APT::FTPArchive::Release::Architectures="amd64" \
               -o APT::FTPArchive::Release::Components="$COMP" \
               -o APT::FTPArchive::Release::ValidTime=$((VALID_DAYS * 86400)) \
               release . > "$package_work/Release"
gpg --batch --yes --local-user "$SIGNING_KEY" --digest-algo SHA256 \
    --clearsign --output "$package_work/InRelease" "$package_work/Release"
gpg --batch --yes --local-user "$SIGNING_KEY" --digest-algo SHA256 \
    --armor --detach-sign --output "$package_work/Release.gpg" "$package_work/Release"
gpg --batch --homedir "$package_work/verify-key" --no-default-keyring \
    --keyring "$ROOT/overlays/usr/share/keyrings/spaced-archive-keyring.gpg" \
    --verify "$package_work/InRelease"
# The final commit step: only now that every index is generated, signed and
# verified does the repository change (a08-07). The staged tree holds relative
# symlinks to the already published files; only the real staged copies move.
mkdir -p "$binary_dir" "$source_dir"
find "$binary_stage" -maxdepth 1 -type f -name '*.deb' -exec cp -t "$binary_dir" {} +
find "$source_stage" -maxdepth 1 -type f -exec cp -t "$source_dir" {} +
cp "$metadata/$COMP/binary-amd64/Packages" "$metadata/$COMP/binary-amd64/Packages.gz" \
    "$binary_dir/"
cp "$metadata/$COMP/source/Sources" "$metadata/$COMP/source/Sources.gz" "$source_dir/"
cp "$package_work/Release" "$package_work/Release.gpg" "$package_work/InRelease" "$OUT/dists/$DIST/"

echo "Repository written to $OUT"
