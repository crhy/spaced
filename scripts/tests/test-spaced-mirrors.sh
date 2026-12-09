#!/bin/bash
set -euo pipefail
ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
HELPER=$ROOT/overlays/usr/lib/spaced-linux/spaced-mirrors
WORK=$(mktemp -d)
trap 'rm -rf -- "$WORK"' EXIT

make_fixture() {
    rm -rf -- "$WORK/sources"
    mkdir -p "$WORK/sources"
    cat > "$WORK/sources/spaced-apt.list" <<'EOF'
# Spaced Linux signed package repository
deb [signed-by=/usr/share/keyrings/spaced-archive-keyring.gpg] https://crhy.github.io/spaced-apt spaced main
EOF
}

make_deb822_fixture() {
    cat > "$WORK/sources/spaced-apt.sources" <<'EOF'
Types: deb
URIs: https://crhy.github.io/spaced-apt/
Suites: spaced
Components: main
Signed-By: /usr/share/keyrings/spaced-archive-keyring.gpg
EOF
}

# show on the stock file reports the mirror and how to change it.
make_fixture
out=$("$HELPER" --sources-dir "$WORK/sources" show)
grep -q 'crhy.github.io/spaced-apt' <<<"$out"
grep -qi 'mirror' <<<"$out"
grep -q 'spaced-mirrors set' <<<"$out"

# set rewrites only the URI of the one-line file, keeping signed-by, suite
# and components.
make_fixture
"$HELPER" --sources-dir "$WORK/sources" set https://mirror.example/spaced-apt
grep -qF 'deb [signed-by=/usr/share/keyrings/spaced-archive-keyring.gpg] https://mirror.example/spaced-apt spaced main' \
    "$WORK/sources/spaced-apt.list"

# set rewrites the deb822 file too when it exists, keeping every other field.
make_fixture
make_deb822_fixture
"$HELPER" --sources-dir "$WORK/sources" set https://mirror.example/spaced-apt
grep -q 'URIs: https://mirror.example/spaced-apt' "$WORK/sources/spaced-apt.sources"
grep -q 'Signed-By: /usr/share/keyrings/spaced-archive-keyring.gpg' "$WORK/sources/spaced-apt.sources"
grep -q 'Suites: spaced' "$WORK/sources/spaced-apt.sources"
grep -q 'Components: main' "$WORK/sources/spaced-apt.sources"
grep -q 'Types: deb' "$WORK/sources/spaced-apt.sources"

# show reports the new mirror in both file shapes.
out=$("$HELPER" --sources-dir "$WORK/sources" show)
grep -q 'mirror.example/spaced-apt' <<<"$out"

# set works when only the deb822 file exists.
rm -f -- "$WORK/sources/spaced-apt.list"
"$HELPER" --sources-dir "$WORK/sources" set https://mirror2.example/spaced-apt
grep -q 'URIs: https://mirror2.example/spaced-apt' "$WORK/sources/spaced-apt.sources"

# a non-http URL is refused with a non-zero status and nothing is modified.
make_fixture
for bad in 'ftp://mirror.example/spaced' '/local/path' 'https://'; do
    if "$HELPER" --sources-dir "$WORK/sources" set "$bad" >/dev/null 2>&1; then
        echo "FAIL: accepted the non-http URL $bad" >&2
        exit 1
    fi
done
grep -q 'crhy.github.io/spaced-apt' "$WORK/sources/spaced-apt.list"

# a file that is not the Spaced source is never modified.
make_fixture
cat > "$WORK/sources/other.list" <<'EOF'
deb http://deb.devuan.org/merged ceres main
EOF
cp "$WORK/sources/other.list" "$WORK/other.before"
"$HELPER" --sources-dir "$WORK/sources" set https://mirror.example/spaced-apt
cmp "$WORK/sources/other.list" "$WORK/other.before"

# a customized Spaced source is left alone.
make_fixture
sed -i 's/spaced main/spaced main contrib/' "$WORK/sources/spaced-apt.list"
cp "$WORK/sources/spaced-apt.list" "$WORK/custom.before"
"$HELPER" --sources-dir "$WORK/sources" set https://mirror.example/spaced-apt
cmp "$WORK/sources/spaced-apt.list" "$WORK/custom.before"

make_fixture
cat > "$WORK/sources/spaced-apt.sources" <<'EOF'
Types: deb
URIs: https://crhy.github.io/spaced-apt/
Suites: spaced
Components: main
Signed-By: /usr/share/keyrings/spaced-archive-keyring.gpg
Architectures: amd64
EOF
cp "$WORK/sources/spaced-apt.sources" "$WORK/custom822.before"
"$HELPER" --sources-dir "$WORK/sources" set https://mirror.example/spaced-apt
cmp "$WORK/sources/spaced-apt.sources" "$WORK/custom822.before"

# a missing source file exits quietly.
rm -rf -- "$WORK/sources"
mkdir -p "$WORK/sources"
out=$("$HELPER" --sources-dir "$WORK/sources" set https://mirror.example/spaced-apt 2>&1) || {
    echo "FAIL: a missing source file did not exit quietly" >&2
    exit 1
}
[ -z "$out" ] || {
    echo "FAIL: a missing source file printed output" >&2
    exit 1
}

echo "Spaced mirror tests passed."