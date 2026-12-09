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

# --- Devuan mirror (issue #451) ---

# The main sources.list lives next to the sources directory, so with
# --sources-dir "$WORK/sources" the fixture's main file is "$WORK/sources.list".
make_devuan_fixture() {
    rm -rf -- "$WORK/sources" "$WORK/sources.list"
    mkdir -p "$WORK/sources"
    cat > "$WORK/sources.list" <<'EOF'
deb http://deb.devuan.org/merged ceres main contrib non-free non-free-firmware
#deb-src http://deb.devuan.org/merged ceres main contrib
deb [signed-by=/usr/share/keyrings/spaced-archive-keyring.gpg] https://crhy.github.io/spaced-apt spaced main
EOF
}

# show reports the Devuan source file, its mirror, and how to change it.
make_devuan_fixture
out=$("$HELPER" --sources-dir "$WORK/sources" show)
grep -q 'Devuan source file' <<<"$out"
grep -q 'deb.devuan.org/merged' <<<"$out"
grep -q 'set-devuan' <<<"$out"

# set-devuan rewrites the one-line Devuan URI (deb and commented deb-src),
# keeping suite, components and options, and leaves the Spaced line alone.
make_devuan_fixture
"$HELPER" --sources-dir "$WORK/sources" set-devuan http://mirror.example/merged
grep -qF 'deb http://mirror.example/merged ceres main contrib non-free non-free-firmware' "$WORK/sources.list"
grep -qF '#deb-src http://mirror.example/merged ceres main contrib' "$WORK/sources.list"
grep -qF 'deb [signed-by=/usr/share/keyrings/spaced-archive-keyring.gpg] https://crhy.github.io/spaced-apt spaced main' "$WORK/sources.list"

# set-devuan rewrites a deb822 ceres stanza, keeping every other field.
make_devuan_fixture
rm -f -- "$WORK/sources.list"
cat > "$WORK/sources/devuan.sources" <<'EOF'
Types: deb
URIs: http://deb.devuan.org/merged/
Suites: ceres
Components: main contrib
Signed-By: /usr/share/keyrings/spaced-archive-keyring.gpg
EOF
"$HELPER" --sources-dir "$WORK/sources" set-devuan http://mirror.example/merged
grep -q 'URIs: http://mirror.example/merged' "$WORK/sources/devuan.sources"
grep -q 'Suites: ceres' "$WORK/sources/devuan.sources"
grep -q 'Components: main contrib' "$WORK/sources/devuan.sources"
grep -q 'Types: deb' "$WORK/sources/devuan.sources"
grep -q 'Signed-By: /usr/share/keyrings/spaced-archive-keyring.gpg' "$WORK/sources/devuan.sources"

# a non-http URL and a URL without /merged are refused; nothing is modified.
make_devuan_fixture
for bad in 'ftp://mirror.example/merged' 'http://mirror.example/devuan'; do
    if "$HELPER" --sources-dir "$WORK/sources" set-devuan "$bad" >/dev/null 2>&1; then
        echo "FAIL: accepted the bad Devuan URL $bad" >&2
        exit 1
    fi
done
grep -q 'deb.devuan.org/merged' "$WORK/sources.list"

# another repository file and a non-ceres Devuan suite are left byte-identical.
make_devuan_fixture
cat > "$WORK/sources/steam.list" <<'EOF'
deb http://repo.steamstatic.com/steam stable main
EOF
printf 'deb http://deb.devuan.org/merged ceres-security main\n' > "$WORK/sources/sec.list"
cp "$WORK/sources/steam.list" "$WORK/steam.before"
cp "$WORK/sources/sec.list" "$WORK/sec.before"
"$HELPER" --sources-dir "$WORK/sources" set-devuan http://mirror.example/merged >/dev/null
cmp "$WORK/sources/steam.list" "$WORK/steam.before"
cmp "$WORK/sources/sec.list" "$WORK/sec.before"

# running it twice is idempotent.
make_devuan_fixture
"$HELPER" --sources-dir "$WORK/sources" set-devuan http://mirror.example/merged >/dev/null
cp "$WORK/sources.list" "$WORK/once.before"
"$HELPER" --sources-dir "$WORK/sources" set-devuan http://mirror.example/merged
cmp "$WORK/sources.list" "$WORK/once.before"

# with no Devuan source anywhere it exits 0 and still says something.
rm -rf -- "$WORK/sources" "$WORK/sources.list"
mkdir -p "$WORK/sources"
out=$("$HELPER" --sources-dir "$WORK/sources" set-devuan http://mirror.example/merged) || {
    echo "FAIL: no Devuan source did not exit 0" >&2
    exit 1
}
[ -n "$out" ] || {
    echo "FAIL: no Devuan source printed no message" >&2
    exit 1
}

echo "Spaced mirror tests passed."