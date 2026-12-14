#!/bin/bash
# Roll back the s1227b theme-polish local install: reinstall the exact
# published package versions that were installed before it, from the rollback
# .debs saved by scripts/local/backup-before-install.sh, via the desktop
# authentication prompt with a bounded wait. Package order matters:
# spaced-themes first, so spaced-mate-default-settings' exact dependency on
# it is satisfied when it configures.
set -euo pipefail
ROLLBACK_DIR="${ROLLBACK_DIR:-/media/rhy/data/s1227b-rollback/debs}"
PKEXEC_WAIT="${PKEXEC_WAIT:-900}"
debs=(
    "$ROLLBACK_DIR/spaced-themes_12.26.2-1_all.deb"
    "$ROLLBACK_DIR/spaced-mate-default-settings_12.26.2-1_all.deb"
    "$ROLLBACK_DIR/mate-control-center_1.28.1-1+spaced12.26.2_amd64.deb"
    "$ROLLBACK_DIR/mate-control-center-common_1.28.1-1+spaced12.26.2_all.deb"
)
for deb in "${debs[@]}"; do
    [[ -f $deb ]] || { echo "ROLLBACK FAIL: missing rollback deb $deb" >&2; exit 1; }
done
sha256sum "${debs[@]}"
log=$(mktemp /home/rhy/strata-fleet/out/theme-polish-rollback-XXXX.log 2>/dev/null || mktemp)
pkexec dpkg -i -- "${debs[@]}" >"$log" 2>&1 &
rollback=$!
deadline=$((SECONDS + PKEXEC_WAIT))
while kill -0 "$rollback" 2>/dev/null && (( SECONDS < deadline )); do
    sleep 5
done
if kill -0 "$rollback" 2>/dev/null; then
    kill "$rollback" 2>/dev/null || true
    echo "AUTHENTICATION REQUIRED / NOT ROLLED BACK within ${PKEXEC_WAIT}s." >&2
    exit 1
fi
rc=0
wait "$rollback" || rc=$?
if (( rc != 0 )); then
    echo "ROLLBACK FAILED (rc=$rc). Log tail:" >&2
    tail -20 "$log" >&2
    exit 1
fi
tail -5 "$log"
echo "ROLLED BACK to the published versions."