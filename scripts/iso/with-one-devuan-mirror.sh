#!/bin/sh
# Run a command that sees deb.devuan.org at the address of Devuan's master.
# live-build's last stage installs from the sources of the finished system, and
# deb.devuan.org is a different mirror at every lookup. While they synchronise,
# an index from one and a package list from another do not match (issue #451).
# The pin is a bind mount in a private mount namespace: neither this machine
# nor the image keeps it. Needs root.
set -eu
master=pkgmaster.devuan.org
address=$(getent ahostsv4 "$master" | awk 'NR == 1 { print $1 }')
[ -n "$address" ] || { echo "cannot look up $master" >&2; exit 1; }
hosts=$(mktemp)
{ cat /etc/hosts; echo "$address deb.devuan.org"; } > "$hosts"
chmod 644 "$hosts"
# shellcheck disable=SC2016  # the inner shell expands its own arguments
exec unshare --mount sh -c '
    mount --bind "$1" /etc/hosts
    rm -f "$1"
    shift
    exec "$@"
' sh "$hosts" "$@"
