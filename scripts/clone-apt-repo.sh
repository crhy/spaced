#!/bin/bash
# Clone the Spaced apt repository at an explicit branch, verify the checkout
# and record the commit the release will publish (audit row a07-22). Every
# other artifact download in scripts/iso/ is pinned; this one used to clone
# whatever the default branch happened to be, and the release log could not
# say what was published.
set -euo pipefail
DIR=${1:?usage: clone-apt-repo.sh <checkout-dir>}
BRANCH=${SPACED_APT_BRANCH:-main}
if [ ! -d "$DIR/.git" ]; then
    rm -rf "$DIR"
    gh repo clone crhy/spaced-apt "$DIR" -- --branch "$BRANCH"
fi
current=$(git -C "$DIR" rev-parse --abbrev-ref HEAD)
if [ "$current" != "$BRANCH" ]; then
    echo "spaced-apt checkout $DIR is on '$current', expected '$BRANCH'" >&2
    exit 1
fi
# Start from what is published: a candidate left by an earlier run would make the
# next build refuse to start (issue #550). It is only a build result.
if git -C "$DIR" remote get-url origin >/dev/null 2>&1; then
    git -C "$DIR" fetch --quiet origin "$BRANCH"
    git -C "$DIR" reset --quiet --hard "origin/$BRANCH"
    git -C "$DIR" clean -fdq
fi
commit=$(git -C "$DIR" rev-parse HEAD)
if [ -n "${SPACED_APT_COMMIT:-}" ] && [ "$commit" != "$SPACED_APT_COMMIT" ]; then
    echo "spaced-apt is at $commit, but SPACED_APT_COMMIT pins ${SPACED_APT_COMMIT}" >&2
    exit 1
fi
echo "spaced-apt $BRANCH at $commit"