#!/bin/bash
# Task rel4-spaced-release-gate: close an issue only on real evidence.
#
# An issue is closed only when BOTH hold:
#   (a) a merged commit on origin/main references it (its message contains
#       #<n>), and
#   (b) the acceptance check named in the issue's fix comment passes now: the
#       newest issue comment carrying a fenced code block is the fix comment,
#       and every command line in its fence must exit 0 from the repo root.
# Otherwise the issue gets the comment "shipped, awaiting confirmation" and
# stays open. Never close on a pushed branch alone (AGENTS.md).
#
# Usage: scripts/close-issues.sh <issue> [<issue>...]
# DRY_RUN=1 evaluates and prints each verdict without closing or commenting.
# SPACED_ISSUE_REPO overrides the repository (default crhy/spaced).
set -uo pipefail

ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
cd "$ROOT" || exit 2

REPO=${SPACED_ISSUE_REPO:-crhy/spaced}
DRY=${DRY_RUN:-0}

command -v gh >/dev/null 2>&1 || { echo "gh is required" >&2; exit 2; }
[[ $# -ge 1 ]] || { echo "usage: close-issues.sh <issue> [<issue>...]" >&2; exit 2; }

# merged_commit <n>: the newest commit on origin/main whose message references
# issue #n, printed as "<sha> <subject>"; empty when nothing merged references
# it. ERE so #49 does not match #495.
merged_commit() {
    local n=$1
    git log origin/main --grep="#$n([^0-9]|$)" -E --format='%H %s' -1 2>/dev/null
}

# fix_comment_commands <n>: prints the command lines of the fenced code block
# in the newest issue comment that has one; empty when no comment has a fence.
fix_comment_commands() {
    local n=$1 json_file
    json_file=$(mktemp)
    if ! gh issue view "$n" -R "$REPO" --json comments 2>/dev/null > "$json_file"; then
        rm -f "$json_file"
        return 0
    fi
    python3 - "$n" "$json_file" <<'PY'
import json
import re
import sys

data = json.load(open(sys.argv[2]))
comments = data.get('comments', [])
# Newest first: the fix comment is the most recent one naming the fix.
for comment in reversed(comments):
    body = comment.get('body') or ''
    fences = re.findall(r'^```[^\n]*\n(.*?)^```', body, re.M | re.S)
    for fence in fences:
        lines = [line.strip() for line in fence.splitlines() if line.strip()]
        if lines:
            print('\n'.join(lines))
            sys.exit(0)
sys.exit(0)
PY
    rm -f "$json_file"
}

run_acceptance() {
    local n=$1 commands=$2 log="$3"
    local line rc=0
    while IFS= read -r line; do
        [[ -z $line ]] && continue
        echo "+ $line" >> "$log"
        bash -c "$line" >> "$log" 2>&1
        rc=$?
        if (( rc != 0 )); then
            echo "acceptance command failed (exit $rc): $line" >> "$log"
            return 1
        fi
    done <<< "$commands"
    return 0
}

overall=0
for issue in "$@"; do
    [[ $issue =~ ^[0-9]+$ ]] || { echo "issue must be a number, got: $issue" >&2; overall=1; continue; }

    state=$(gh issue view "$issue" -R "$REPO" --json state --jq .state 2>/dev/null)
    if [[ -z $state ]]; then
        echo "#$issue: cannot read the issue from $REPO (gh auth?)" >&2
        overall=1
        continue
    fi
    if [[ $state == CLOSED ]]; then
        echo "#$issue: already closed, nothing to do"
        continue
    fi

    commit_line=$(merged_commit "$issue")
    commands=$(fix_comment_commands "$issue")
    log="$ROOT/build/close-issues-$issue.log"
    mkdir -p "$ROOT/build"
    : > "$log"

    verdict=OPEN
    reason=""
    if [[ -z $commit_line ]]; then
        reason="no merged commit on main references #$issue"
    elif [[ -z $commands ]]; then
        reason="the issue's fix comment names no fenced acceptance check"
    else
        echo "merged commit: $commit_line" >> "$log"
        if run_acceptance "$issue" "$commands" "$log"; then
            verdict=CLOSE
            reason="acceptance check passed (log: build/close-issues-$issue.log)"
        else
            reason="acceptance check failed (log: build/close-issues-$issue.log)"
        fi
    fi

    if [[ $verdict == CLOSE ]]; then
        echo "#$issue: CLOSE - $reason"
        if [[ $DRY != 1 ]]; then
            gh issue close "$issue" -R "$REPO" \
                --comment "Closing on merged evidence: ${commit_line%% *}; the acceptance check named in the fix comment passes now." || overall=1
        fi
    else
        echo "#$issue: OPEN - $reason"
        if [[ $DRY != 1 ]]; then
            gh issue comment "$issue" -R "$REPO" --body "shipped, awaiting confirmation" || overall=1
        fi
    fi
done

exit "$overall"