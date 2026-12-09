"""Scratch copy of the shipped session-guard payload for the update tests.

ensure_session_guard in overlays/usr/lib/spaced-linux/spaced-update-helper
refuses a payload that is group- or world-writable, and the installed
/usr/lib/spaced-linux/spaced-policy-rc.d is root-owned 0755. A checkout made
under umask 002 leaves that executable file at 0775, which the guard
correctly refuses, so the tests must not point the helper at the checkout
copy. Copy the shipped payload into the test's scratch directory at 0755:
the same bytes at the mode the installed file has.
"""
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PAYLOAD = ROOT / 'overlays/usr/lib/spaced-linux/spaced-policy-rc.d'


def session_payload(state):
    """Copy the shipped payload into the scratch directory `state`, mode 0755."""
    target = Path(state) / 'spaced-policy-rc.d'
    shutil.copy2(PAYLOAD, target)
    target.chmod(0o755)
    return str(target)