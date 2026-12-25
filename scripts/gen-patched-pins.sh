#!/bin/bash
# Generate overlays/etc/apt/preferences.d/spaced-patched-packages (issue #601).
#
# Every binary package built from a source in patches/ is pinned at 990 when
# it comes from the Spaced Linux repository, so a Devuan update that publishes
# a newer version cannot replace a repaired package. The list is taken from
# the repository's package index, never typed by hand; a binary belongs to a
# patched source when its Source field names it, or when it carries no Source
# field and its name is the source name (Debian's own convention for the
# binary that shares the source's name).
#
# Usage: gen-patched-pins.sh [PACKAGES_INDEX] [OUTPUT_FILE]
# Defaults: the ./spaced-apt checkout's index for $SPACED_APT_SUITE (spaced),
# writing overlays/etc/apt/preferences.d/spaced-patched-packages.
set -euo pipefail

ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
SUITE=${SPACED_APT_SUITE:-spaced}
INDEX=${1:-$ROOT/spaced-apt/dists/$SUITE/main/binary-amd64/Packages}
OUT=${2:-$ROOT/overlays/etc/apt/preferences.d/spaced-patched-packages}

if [[ -f $INDEX ]]; then
    read_index() { cat "$INDEX"; }
elif [[ -f $INDEX.gz ]]; then
    read_index() { zcat "$INDEX.gz"; }
else
    echo "no package index: $INDEX" >&2
    exit 2
fi

# The Origin the pin must match: the repository's real Release file when it is
# there, the value build-apt-repo.sh signs otherwise.
ORIGIN="Spaced Linux"
RELEASE="$ROOT/spaced-apt/dists/$SUITE/Release"
if [[ -f $RELEASE ]]; then
    origin_from_release=$(sed -n 's/^Origin: //p' "$RELEASE" | head -1)
    [[ -n $origin_from_release ]] && ORIGIN=$origin_from_release
fi

declare -A patched
for dir in "$ROOT"/patches/*/; do
    [[ -d $dir ]] || continue
    source=${dir%/}
    patched[${source##*/}]=1
done

# Sources built from a fork rather than from patches/ still need the pin:
# their binaries come from the Spaced repository too, and a Devuan update of
# the same source must not replace them.
FORK_SOURCES=(brisk-menu)
for source in "${FORK_SOURCES[@]}"; do
    patched[$source]=1
done

declare -A group
cur_package=
cur_source=
flush() {
    [[ -n $cur_package ]] || return 0
    if [[ -n $cur_source && -n ${patched[$cur_source]:-} ]]; then
        for name in $cur_package; do group[$cur_source]+=" $name"; done
    elif [[ -z $cur_source ]]; then
        for name in $cur_package; do
            [[ -n ${patched[$name]:-} ]] && group[$name]+=" $name"
        done
    fi
    cur_package=
    cur_source=
}
while IFS= read -r line; do
    case $line in
        '') flush ;;
        '#'*) continue ;;
        'Package: '*) cur_package=${line#Package: } ;;
        'Source: '*) cur_source=${line#Source: } ;;
    esac
done < <(read_index)
flush

{
    # apt's pin parser takes every non-blank line as a record field and has no
    # comment syntax (spaced-xorg-abi's repeated Explanation lines are the
    # pattern), so the file carries Explanation lines only.
    for source in $(printf '%s\n' "${!group[@]}" | LC_ALL=C sort); do
        # shellcheck disable=SC2086  # word splitting is wanted: one name per line
        names=$(printf '%s\n' ${group[$source]} | LC_ALL=C sort -u | paste -sd' ')
        if [[ -d "$ROOT/patches/$source" ]]; then
            from="patches/$source"
        else
            from="the crhy fork of $source"
        fi
        echo "Explanation: Rebuilt from $from; the Spaced build survives"
        echo "Explanation: a Devuan update of the same package (issue #601)."
        echo "Explanation: 990 beats Devuan's 500 and stays below 1000: nothing is"
        echo "Explanation: downgraded and an administrator's own pin can still win."
        echo "Explanation: A conffile of spaced-mate-default-settings: an edit survives upgrades."
        echo "Package: $names"
        echo "Pin: release o=$ORIGIN"
        echo "Pin-Priority: 990"
        echo
    done
} > "$OUT"
echo "wrote $OUT (${#group[@]} patched sources)"