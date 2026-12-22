#!/bin/bash
# Task rel4b-spaced-close-issues-safe: close an issue only on real evidence,
# and never run text that came from GitHub.
#
# An issue is closed only when BOTH hold:
#   (a) a merged commit on origin/main references it (its message contains
#       #<n>), and
#   (b) its acceptance check passes now. The check comes from a file in this
#       repository, read from the merged version:
#       git show origin/main:config/issue-acceptance.txt - one
#       "<issue>|<command>" per line, "#" lines are comments. Nothing is read
#       from an issue comment (crhy/spaced is public: a stranger's comment
#       would run as rhY on this machine) and the uncommitted working copy is
#       ignored. An issue with no entry stays open.
#
# "shipped, awaiting confirmation" is commented only when a merged commit
# references the issue, and never when the newest comment already says exactly
# that. Without a merged commit the reason is printed and nothing is commented.
# Never close on a pushed branch alone (AGENTS.md).
#
# Usage: scripts/close-issues.sh <issue> [<issue>...]
# DRY_RUN=1 runs no acceptance command and calls no gh command that writes: it
# prints what it would run. SPACED_ISSUE_REPO overrides the repository.
set -uo pipefail

ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
cd "$ROOT" || exit 2

REPO=${SPACED_ISSUE_REPO:-crhy/spaced}
DRY=${DRY_RUN:-0}
AWAITING="shipped, awaiting confirmation"

command -v gh >/dev/null 2>&1 || { echo "gh is required" >&2; exit 2; }
[[ $# -ge 1 ]] || { echo "usage: close-issues.sh <issue> [<issue>...]" >&2; exit 2; }

# merged_commit <n>: the newest commit on origin/main whose message references
# issue #n, printed as "<sha> <subject>"; empty when nothing merged references
# it. ERE so #49 does not match #495.
merged_commit() {
    local n=$1
    git log origin/main --grep="#$n([^0-9]|$)" -E --format='%H %s' -1 2>/dev/null
}

# acceptance_commands <n>: the command lines for issue #n in the MERGED
# config/issue-acceptance.txt, in file order; empty when it names none.
acceptance_commands() {
    local n=$1
    git show origin/main:config/issue-acceptance.txt 2>/dev/null | awk -F'|' -v n="$n" '
        { sub(/\r$/, "") }
        index($0, "|") == 0 { next }
        /^[[:space:]]*#/ { next }
        {
            split($0, parts, "|")
            id = parts[1]
            cmd = substr($0, length(id) + 2)
            gsub(/^[[:space:]]+|[[:space:]]+$/, "", id)
            gsub(/^[[:space:]]+|[[:space:]]+$/, "", cmd)
            if (id == n && cmd != "") print cmd
        }
    '
}

# newest_comment <n>: the body of the newest comment on the issue, empty when
# it cannot be read.
newest_comment() {
    gh issue view "$1" -R "$REPO" --json comments --jq '.comments[-1].body' 2>/dev/null
}

run_acceptance() {
    local commands=$1 log="$2"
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
    commands=$(acceptance_commands "$issue")

    if [[ -z $commit_line ]]; then
        echo "#$issue: OPEN - no merged commit on main references #$issue"
        continue
    fi

    if [[ -z $commands ]]; then
        echo "#$issue: OPEN - the merged config/issue-acceptance.txt names no acceptance check for #$issue"
        if [[ $DRY != 1 ]]; then
            newest=$(newest_comment "$issue")
            newest=${newest//$'\n'/ }
            if [[ $newest != "$AWAITING" ]]; then
                gh issue comment "$issue" -R "$REPO" --body "$AWAITING" || overall=1
            fi
        fi
        continue
    fi

    if [[ $DRY == 1 ]]; then
        echo "#$issue: DRY RUN - would run the merged acceptance check for #$issue:"
        while IFS= read -r line; do
            [[ -z $line ]] || echo "  + $line"
        done <<< "$commands"
        echo "#$issue: DRY RUN - would close on a pass, else comment \"$AWAITING\""
        continue
    fi

    log="$ROOT/build/close-issues-$issue.log"
    mkdir -p "$ROOT/build"
    : > "$log"
    echo "merged commit: $commit_line" >> "$log"

    if run_acceptance "$commands" "$log"; then
        echo "#$issue: CLOSE - the merged acceptance check passed (log: build/close-issues-$issue.log)"
        gh issue close "$issue" -R "$REPO" \
            --comment "Closing on merged evidence: ${commit_line%% *}; the acceptance check in config/issue-acceptance.txt passes now." || overall=1
    else
        echo "#$issue: OPEN - the merged acceptance check failed (log: build/close-issues-$issue.log)"
        newest=$(newest_comment "$issue")
        newest=${newest//$'\n'/ }
        if [[ $newest != "$AWAITING" ]]; then
            gh issue comment "$issue" -R "$REPO" --body "$AWAITING" || overall=1
        fi
    fi
done

exit "$overall"