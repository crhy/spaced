#!/bin/bash
# Build a disposable signed repository. No network, root or live APT changes.
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
WORK=$(mktemp -d)
trap 'rm -rf -- "$WORK"' EXIT
cd "$WORK"
export GNUPGHOME="$WORK/gnupg" PYTHONDONTWRITEBYTECODE=1
export PYTHONPATH="$ROOT/overlays/usr/lib/spaced-linux"
mkdir -m 700 "$GNUPGHOME"
gpg --batch --passphrase '' --quick-generate-key 'Peer transport test' ed25519 sign 1d
gpg --export >archive.gpg
mkdir -p pkg/DEBIAN dists/spaced/main/binary-amd64
cat >pkg/DEBIAN/control <<'EOF'
Package: spaced-peer-test
Architecture: all
Version: 1.0
Maintainer: Fixture <fixture@example.invalid>
Description: Disposable package
EOF
dir=dists/spaced/main/binary-amd64
deb=spaced-peer-test_1.0_all.deb
dpkg-deb --root-owner-group --build pkg "$dir/$deb"
apt-ftparchive packages "$dir" > "$dir/Packages"
python3 -I "$PYTHONPATH/spaced_peers.py" publish "$dir/Packages" "$dir"
(cd dists/spaced && apt-ftparchive -o APT::FTPArchive::Release::Suite=spaced \
    -o APT::FTPArchive::Release::ValidTime=86400 release .) >Release
prefix=crhy.github.io_spaced-apt_dists_spaced_
gpg --batch --clearsign -o "${prefix}InRelease" Release
gzip -c "$dir/Packages" >"${prefix}main_binary-amd64_Packages.gz"
python3 - <<'PY'
import gzip
import subprocess
from pathlib import Path
import spaced_peers as p
p.LISTS = Path.cwd()
p.KEY = str(p.LISTS / 'archive.gpg')
signed = Path(p.PREFIX + 'InRelease')
p.official_release = signed.read_bytes
records, expires = p.signed_packages()
r = records[0]
line = f"'{p.ORIGIN}{r['Filename']}' spaced-peer-test_1.0_all.deb {r['Size']} MD5Sum:unused"
assert r['SHA256'] in p.plan([line], records, expires)
index = Path(p.PREFIX + 'main_binary-amd64_Packages.gz')
original = index.read_bytes()
index.write_bytes(gzip.compress(gzip.decompress(original).replace(b'Version: 1.0', b'Version: 2.0')))
try:
    p.signed_packages()
except ValueError as error:
    assert 'unsigned Packages' in str(error)
    print('PASS: altered local package index rejected against official signed release')
else:
    raise AssertionError('accepted altered package index')
index.write_bytes(original)
signed.write_bytes(signed.read_bytes().replace(b'Suite: spaced', b'Suite: forged'))
try:
    p.signed_packages()
except subprocess.CalledProcessError:
    print('PASS: genuine index accepted and forged release rejected')
else:
    raise AssertionError('accepted modified InRelease')
PY
