#!/bin/bash
# Install the four locally revised theme-polish debs on this machine, as
# authorized 2026-12-14 for Bigboy local testing. Simulates the exact apt
# install first and rejects removals or unrelated upgrades, then installs via
# the desktop authentication prompt (pkexec) with a bounded wait. Never waits
# on sudo stdin. On any authentication problem, keeps the built artifacts and
# the exact install command and reports AUTHENTICATION REQUIRED / NOT INSTALLED.
set -euo pipefail
ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
LOCAL_PACKAGE_OUTPUT="${LOCAL_PACKAGE_OUTPUT:-$ROOT/build/local-packages}"
PKEXEC_WAIT="${PKEXEC_WAIT:-900}"
SUFFIX="${LOCAL_VERSION_SUFFIX:-+local.s1227b}"

debs=(
    "$LOCAL_PACKAGE_OUTPUT/spaced-themes_12.26.2-1${SUFFIX}_all.deb"
    "$LOCAL_PACKAGE_OUTPUT/spaced-mate-default-settings_12.26.2-1${SUFFIX}_all.deb"
    "$LOCAL_PACKAGE_OUTPUT/mate-control-center_1.28.1-1+spaced12.26.2${SUFFIX}_amd64.deb"
    "$LOCAL_PACKAGE_OUTPUT/mate-control-center-common_1.28.1-1+spaced12.26.2${SUFFIX}_all.deb"
)
for deb in "${debs[@]}"; do
    [[ -f $deb ]] || { echo "INSTALL FAIL: missing artifact $deb" >&2; exit 1; }
done
sha256sum "${debs[@]}"

sim=$(apt-get install -s -- "${debs[@]}" 2>&1) || {
    echo "INSTALL FAIL: apt simulation failed" >&2; echo "$sim"; exit 1; }
if grep -q '^Remv' <<<"$sim"; then
    echo "INSTALL FAIL: the simulation removes packages:" >&2; grep '^Remv' <<<"$sim"; exit 1
fi
others=$(grep -E '^(Inst|Conf) ' <<<"$sim" | awk '{print $2}' | sort -u \
    | grep -vE '^(spaced-themes|spaced-mate-default-settings|mate-control-center|mate-control-center-common)$' || true)
if [[ -n $others ]]; then
    echo "INSTALL FAIL: the simulation touches unrelated packages:" >&2; echo "$others"; exit 1
fi
echo "Simulation OK: only the four theme-polish packages are installed or upgraded."

mkdir -p "$ROOT/build"
log=$(mktemp "$ROOT/build/theme-polish-install-XXXX.log")
pkexec apt-get install -y -- "${debs[@]}" >"$log" 2>&1 &
installer=$!
deadline=$((SECONDS + PKEXEC_WAIT))
while kill -0 "$installer" 2>/dev/null && (( SECONDS < deadline )); do
    sleep 5
done
if kill -0 "$installer" 2>/dev/null; then
    kill "$installer" 2>/dev/null || true
    echo "AUTHENTICATION REQUIRED / NOT INSTALLED: pkexec did not complete within ${PKEXEC_WAIT}s." >&2
    echo "Artifacts kept at:"
    printf '%s\n' "${debs[@]}"
    echo "Install command:"
    printf 'pkexec apt-get install -y --'
    printf ' %q' "${debs[@]}"
    echo
    exit 1
fi
rc=0
wait "$installer" || rc=$?
if (( rc != 0 )); then
    echo "AUTHENTICATION REQUIRED / NOT INSTALLED: install failed (rc=$rc). Log tail:" >&2
    tail -20 "$log" >&2
    echo "Artifacts kept at:"
    printf '%s\n' "${debs[@]}"
    exit 1
fi
tail -5 "$log"
echo "INSTALLED."