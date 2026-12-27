#!/bin/bash
# Exercise APT verification against temporary copies of a local signed archive.
# No network sources, package installs, or host APT state are used.
set -euo pipefail
ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
REPO=$(realpath "${1:?Usage: test-apt-trust.sh SIGNED_REPO}")
SUITE=${SPACED_APT_SUITE:-spaced}
[[ "$SUITE" =~ ^[a-z0-9][a-z0-9-]*$ ]] || exit 2
WORK=$(mktemp -d)
trap 'rm -rf -- "$WORK"' EXIT
VERSION=$(sed -n 's/^Version: //p' "$ROOT/packages/spaced-meta/DEBIAN/control")
WALLPAPERS_VERSION=$(sed -n 's/^Version: //p' "$ROOT/packages/spaced-wallpapers/DEBIAN/control")
# shellcheck source=../../config/external-artifacts.conf
source "$ROOT/config/external-artifacts.conf"
KEY="$ROOT/overlays/usr/share/keyrings/spaced-archive-keyring.gpg"
[[ -s "$REPO/dists/$SUITE/InRelease" ]]

# A frozen or replayed snapshot of the archive must stop being accepted: the
# signed Release has to carry an expiry that is still comfortably in the future.
check_expiry() {
    local release=$1 release_date valid_until release_epoch valid_epoch now_epoch
    release_date=$(sed -n 's/^Date: //p' "$release" | head -n1)
    valid_until=$(sed -n 's/^Valid-Until: //p' "$release" | head -n1)
    if [ -z "$valid_until" ]; then
        echo "FAIL: $release has no Valid-Until field" >&2
        exit 1
    fi
    if ! release_epoch=$(date -u -d "$release_date" +%s); then
        echo "FAIL: unparsable Release Date: $release_date" >&2
        exit 1
    fi
    if ! valid_epoch=$(date -u -d "$valid_until" +%s); then
        echo "FAIL: unparsable Valid-Until: $valid_until" >&2
        exit 1
    fi
    if [ "$valid_epoch" -le "$release_epoch" ]; then
        echo "FAIL: Valid-Until ($valid_until) is not after Date ($release_date)" >&2
        exit 1
    fi
    now_epoch=$(date -u +%s)
    if [ "$valid_epoch" -lt "$((now_epoch + 30 * 86400))" ]; then
        echo "FAIL: Valid-Until ($valid_until) expires less than 30 days from now" >&2
        exit 1
    fi
    echo "PASS: Release expires on $valid_until"
}
check_expiry "$REPO/dists/$SUITE/Release"

new_probe() {
    local name=$1 key=${2:-$KEY}
    PROBE="$WORK/$name"
    mkdir -p "$PROBE"/{lists/partial,archives/partial,empty,downloads}
    : > "$PROBE/status"
    cp -a "$REPO" "$PROBE/repo"
    cat > "$PROBE/sources.list" <<EOF
deb [signed-by=$key] file:$PROBE/repo $SUITE main
EOF
    cat > "$PROBE/apt.conf" <<EOF
Dir::Etc::main "/dev/null";
Dir::Etc::parts "$PROBE/empty";
Dir::Etc::sourcelist "$PROBE/sources.list";
Dir::Etc::sourceparts "$PROBE/empty";
Dir::Etc::preferences "/dev/null";
Dir::Etc::preferencesparts "$PROBE/empty";
Dir::State "$PROBE";
Dir::State::status "$PROBE/status";
Dir::State::lists "$PROBE/lists";
Dir::Cache "$PROBE";
Dir::Cache::archives "$PROBE/archives";
Dir::Cache::pkgcache "";
Dir::Cache::srcpkgcache "";
APT::Architecture "amd64";
APT::Architectures { "amd64"; };
APT::Sandbox::User "$(id -un)";
APT::Update::Error-Mode "any";
EOF
    export APT_CONFIG="$PROBE/apt.conf"
}
expect_rejection() {
    local description=$1
    shift
    if "$@" > "$PROBE/rejection.log" 2>&1; then
        echo "FAIL: $description was accepted" >&2
        exit 1
    fi
    if ! grep -Eqi 'signature|signing key|public key|NO_PUBKEY|not signed|Hash Sum mismatch|unexpected size' "$PROBE/rejection.log"; then
        cat "$PROBE/rejection.log" >&2
        echo "FAIL: $description failed for an unrelated reason" >&2
        exit 1
    fi
    echo "PASS: $description rejected"
}
new_probe valid
apt-get update > "$PROBE/update.log" 2>&1
for package_version in \
    "spaced-meta=$VERSION" \
    "spaced-mate-default-settings=$VERSION" \
    "spaced-themes=$VERSION" \
    "spaced-nm-focus=$VERSION" \
    "spaced-wallpapers=$WALLPAPERS_VERSION" \
    "spaced-welcome=$SPACED_WELCOME_VERSION"; do
    package=${package_version%%=*}
    expected=${package_version#*=}
    candidate=$(apt-cache policy "$package" | sed -n 's/^  Candidate: //p')
    if [ "$candidate" != "$expected" ]; then
        echo "FAIL: $package candidate is ${candidate:-missing}, expected $expected" >&2
        exit 1
    fi
done
(cd "$PROBE/downloads" && apt-get download spaced-meta > "$PROBE/download.log" 2>&1)
# APT escapes the epoch separator in downloaded filenames.
[[ $(dpkg-deb -f "$PROBE/downloads"/spaced-meta_*_all.deb Version) == "$VERSION" ]]
echo 'PASS: valid signed metadata and package accepted'

new_probe wrong-key "$ROOT/config/keyrings/devuan-archive-keyring.pgp"
expect_rejection 'an unrelated trusted key' apt-get update

new_probe altered-release
sed -i 's/^Label: .*/Label: Altered archive/' "$PROBE/repo/dists/$SUITE/InRelease"
expect_rejection 'altered signed release metadata' apt-get update

new_probe altered-index
printf '\nModified package index\n' >> "$PROBE/repo/dists/$SUITE/main/binary-amd64/Packages"
gzip -n9c "$PROBE/repo/dists/$SUITE/main/binary-amd64/Packages" > "$PROBE/repo/dists/$SUITE/main/binary-amd64/Packages.gz"
expect_rejection 'altered package index' apt-get update

new_probe altered-package
apt-get update > "$PROBE/update.log" 2>&1
printf 'corrupt' >> "$PROBE/repo/dists/$SUITE/main/binary-amd64/spaced-meta_${VERSION}_all.deb"
cd "$PROBE/downloads"
expect_rejection 'altered package payload' apt-get download spaced-meta

echo 'APT authenticity and integrity tests passed.'
