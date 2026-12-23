#!/bin/bash
# Commit and push an APT repository candidate, and only the exact one that the
# published-upgrade gate has tested (issues #550 and #552). Used by
# `make apt-repo-publish`, and by hand after scripts/publish-apt-package.sh.
# Usage: scripts/publish-apt-candidate.sh REPO_DIR PASS.env "commit message"
set -euo pipefail
[[ $# == 3 ]] || { echo "Usage: $0 REPO_DIR PASS.env MESSAGE" >&2; exit 2; }
ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)

"$ROOT/scripts/tests/verify-published-upgrade-evidence.sh" "$1" "$2"
git -C "$1" add -A
git -C "$1" -c user.name="Spaced Linux Release" -c user.email="release@spaced" commit -m "$3"
git -C "$1" push
