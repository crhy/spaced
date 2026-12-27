#!/bin/bash
# Convert month.year[.patch] to an ordered Debian suffix, or find the
# newest published release strictly earlier than the requested line.
set -euo pipefail
calendar_key() {
    [[ $1 =~ ^([1-9]|1[012])\.([0-9]{2})(\.[0-9]+)?$ ]] || return 1
    printf '%s.%s%s\n' "${BASH_REMATCH[2]}" "${BASH_REMATCH[1]}" "${BASH_REMATCH[3]}"
}
target=$(calendar_key "$1")
if [[ ${2:-} != --previous ]]; then
    echo "$target"
    exit 0
fi
git tag --list 'v*' | while read -r tag; do
    key=$(calendar_key "${tag#v}") || continue
    if dpkg --compare-versions "$key" lt "$target"; then
        echo "$key $tag"
    fi
done | sort -V | tail -1 | cut -d' ' -f2
