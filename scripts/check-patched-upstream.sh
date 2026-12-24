#!/bin/bash
# Issue #601: compare every patched source in patches/ with Devuan ceres'
# current version. Reports which is newer, the newer version's changelog
# lines and whether a security fix is named in them.
#
#   --sources FILE     Devuan source index (Sources, .xz, .gz); default
#                      fetches http://deb.devuan.org/merged/dists/ceres/main/source/Sources.xz
#   --offline          do not fetch changelogs from the pool; read them from
#                      --changelogs DIR (<source>.changelog files) or say unavailable
#   --changelogs DIR   directory of fixture changelogs for --offline runs
#   --release-check    exit 1 when a divergence is older than 14 days and has
#                      no reason in the accepted file (used by scripts/release.sh)
#   --update-state     append first-seen dates for newly diverged sources
#   --state FILE       divergence state file (default config/patched-upstream-divergence.txt)
#   --accepted FILE    accepted divergences, "<source>|<reason>" per line
#                      (default config/patched-upstream-accepted.txt)
set -euo pipefail

ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
SOURCES=""
OFFLINE=0
CHANGELOGS=""
RELEASE_CHECK=0
UPDATE_STATE=0
STATE="$ROOT/config/patched-upstream-divergence.txt"
ACCEPTED="$ROOT/config/patched-upstream-accepted.txt"
DEVDIST=${SPACED_DEVUAN_SOURCES:-http://deb.devuan.org/merged/dists/ceres/main/source}

usage() {
    sed -n '2,17p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'
}

while [ "$#" -gt 0 ]; do
    case $1 in
        --sources) SOURCES=${2:?--sources needs a file}; shift 2 ;;
        --offline) OFFLINE=1; shift ;;
        --changelogs) CHANGELOGS=${2:?--changelogs needs a directory}; shift 2 ;;
        --release-check) RELEASE_CHECK=1; shift ;;
        --update-state) UPDATE_STATE=1; shift ;;
        --state) STATE=${2:?--state needs a file}; shift 2 ;;
        --accepted) ACCEPTED=${2:?--accepted needs a file}; shift 2 ;;
        -h|--help) usage; exit 0 ;;
        *) echo "Unknown option: $1" >&2; usage >&2; exit 2 ;;
    esac
done

index_file=""
tmp_index=""
if [ -n "$SOURCES" ]; then
    case $SOURCES in
        *.xz) tmp_index=$(mktemp); xz -dc "$SOURCES" > "$tmp_index"; index_file=$tmp_index ;;
        *.gz) tmp_index=$(mktemp); gzip -dc "$SOURCES" > "$tmp_index"; index_file=$tmp_index ;;
        *) index_file=$SOURCES ;;
    esac
else
    tmp_index=$(mktemp)
    # Devuan's mirrors answer with an error page now and then: that is no news
    # about any version, so it gets three tries and its own exit code.
    for try in 1 2 3; do
        if curl -fsL --max-time 120 "$DEVDIST/Sources.xz" | xz -dc > "$tmp_index" 2>/dev/null &&
            grep -q '^Package:' "$tmp_index"; then
            break
        fi
        [ "$try" != 3 ] || { echo "cannot read $DEVDIST/Sources.xz" >&2; exit 3; }
        sleep 10
    done
    index_file=$tmp_index
fi
trap '[ -n "$tmp_index" ] && rm -f "$tmp_index"' EXIT

devuan_version() {
    awk -v want="$1" '$1 == "Package:" { pkg = $2 }
                      $1 == "Version:" && pkg == want { print $2; exit }' \
        "$index_file"
}

# The newest changelog entry of a source: header line plus its bullets.
latest_entry() {
    awk '/^ --/ { exit } { print }' "$1" | head -n 8
}

security_of() {
    # $1: changelog text of the newest entry
    local match
    match=$(printf '%s\n' "$1" | grep -Eo 'CVE-[0-9]{4}-[0-9]+|VU[0-9]+-[0-9]+|CMS-[0-9]+' | head -1 || true)
    if [ -n "$match" ]; then
        printf 'yes (%s)' "$match"
    elif printf '%s\n' "$1" | grep -qi 'security'; then
        printf 'yes (security named, no identifier)'
    else
        printf 'no'
    fi
}

accepted_source() {
    [ -f "$ACCEPTED" ] || return 1
    awk -F'|' -v want="$1" '!/^#/ && NF > 1 && $1 == want { found = 1 } END { exit !found }' \
        "$ACCEPTED"
}

seen_date() {
    [ -f "$STATE" ] || return 1
    awk -v want="$1" '$1 == want { print $2; found = 1; exit }
                      END { exit !found }' "$STATE"
}

diverged=()
blocked=0
today=$(date +%F)

for dir in "$ROOT"/patches/*/; do
    name=$(basename "$dir")
    dsc=$(grep -Eo '[^/ ]+\.dsc' "$dir/sources.sha256" | head -1 || true)
    [ -n "$dsc" ] || { echo "$name: no .dsc in sources.sha256" >&2; exit 1; }
    base=${dsc%.dsc}
    base=${base#"$name"_}
    devuan=$(devuan_version "$name" || true)
    if [ -z "$devuan" ]; then
        printf '%s: patches base %s, Devuan ceres has no such source — not compared\n' \
            "$name" "$base"
        continue
    fi
    upstream=${devuan#*:}
    if dpkg --compare-versions "$upstream" gt "$base"; then
        diverged+=("$name")
        printf '%s: patches base %s, Devuan %s — Devuan newer\n' "$name" "$base" "$devuan"
        entry=""
        if [ "$OFFLINE" = 1 ]; then
            [ -n "$CHANGELOGS" ] && [ -f "$CHANGELOGS/$name.changelog" ] &&
                entry=$(latest_entry "$CHANGELOGS/$name.changelog")
        else
            pool="http://deb.devuan.org/merged/pool/main/${name:0:1}/$name"
            encoded=${devuan/:/%3a}
            entry=$(curl -fsL "$pool/${name}_${encoded}.debian.tar.xz" |
                    tar -xJOf - debian/changelog 2>/dev/null | latest_entry /dev/stdin) || entry=""
        fi
        if [ -n "$entry" ]; then
            printf '%s\n' "$entry" | sed 's/^/  /'
            printf '  security fix named: %s\n' "$(security_of "$entry")"
        else
            printf '  changelog unavailable\n'
        fi
    else
        printf '%s: patches base %s, Devuan %s — up to date\n' "$name" "$base" "$devuan"
    fi
done

if [ "$UPDATE_STATE" = 1 ]; then
    {
        [ -f "$STATE" ] && cat "$STATE"
        for name in ${diverged[@]+"${diverged[@]}"}; do
            seen_date "$name" >/dev/null || printf '%s %s\n' "$name" "$today"
        done
    } > "$STATE.tmp"
    mv "$STATE.tmp" "$STATE"
fi

if [ "$RELEASE_CHECK" = 1 ]; then
    for name in ${diverged[@]+"${diverged[@]}"}; do
        seen=$(seen_date "$name" || true)
        [ -n "$seen" ] || continue
        age=$(( ($(date -d "$today" +%s) - $(date -d "$seen" +%s)) / 86400 ))
        if [ "$age" -gt 14 ] && ! accepted_source "$name"; then
            printf 'RELEASE BLOCKED: Devuan has been newer for %s since %s\n' "$age" "$seen"
            printf '  move the patches over, or record a reason in %s\n' "$ACCEPTED"
            blocked=1
        fi
    done
    [ "$blocked" = 0 ]
fi

exit 0