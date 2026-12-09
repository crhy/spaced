"""Offline guard for the never-tested ensure_session_guard of
overlays/usr/lib/spaced-linux/spaced-update-helper (f606).

Nothing names the function in tests/ (git grep -cw ensure_session_guard --
tests is empty): the end-to-end update tests drive the helper through fakebin
but never assert a session-protection refusal, so a silent break of these
branches would ship.

The test extracts the script's head (everything before the mode dispatcher,
the same cut f601 used) with sed, sources it in a fresh `bash -c`, then drops
the head's `set -Eeuo pipefail` and `trap update_failed ERR` before calling
ensure_session_guard: kept, the ERR trap swallows every refusal into
'Update stopped (status 1). Review the preceding error...' and the measured
log lines never appear. The status is taken with
`out=$(ensure_session_guard 2>&1); rc=$?`.

SPACED_UPDATE_TEST=1 moves the payload and policy to
SPACED_UPDATE_TEST_SESSION_PAYLOAD / SPACED_UPDATE_TEST_SESSION_POLICY, so
every path here is in a scratch directory: no pkexec, no sudo, no root paths,
no /usr/lib or /usr/sbin writes. The TEST mode skips only the root-ownership
checks; the group/other-writable mode check still applies, which is why the
payload 764 and policy 775 cases refuse. The payload 664 case measured as the
MISSING line: 664 is not executable, so the ! -x check fires before any
ownership/permissions check.
"""
from pathlib import Path
import os
import subprocess
import stat
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
HELPER = ROOT / 'overlays/usr/lib/spaced-linux/spaced-update-helper'
BUILD = ROOT / 'build'

# The measured prelude recipe (f601's cut): the whole head of the script
# through the line before the mode dispatcher holds ensure_session_guard.
PRELUDE = "sed '/^MODE=${1:-all}/,$d' \"$1\" > \"$2\""

MISSING = ('Session protection is missing; refusing package changes. '
           'Reinstall Spaced Update first.')
UNSAFE_PAYLOAD = ('Session protection has unsafe ownership or permissions; '
                  'refusing package changes.')
UNUSABLE = ('The existing service policy is unusable; refusing package '
            'changes.')
UNSAFE_POLICY = ('The existing service policy has unsafe ownership or '
                 'permissions; refusing package changes.')
ACTIONS = ('stop', 'restart', 'try-restart', 'force-reload', 'reload')


def does_not_protect(action):
    return ('The existing service policy does not protect elogind (%s). It '
            'was left unchanged; refusing package changes.' % action)


class HelperSessionGuardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        BUILD.mkdir(exist_ok=True)
        cls.head = BUILD / 'f606-session-guard-head.sh'
        subprocess.run(['bash', '-c', PRELUDE, 'prelude', str(HELPER),
                        str(cls.head)], check=True, timeout=30)
        subprocess.run(['bash', '-n', str(cls.head)], check=True, timeout=30)
        assert 'ensure_session_guard() {' in cls.head.read_text(), \
            'head extraction lost ensure_session_guard'

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=BUILD)
        self.scratch = Path(self.temp.name)
        self.payload = self.scratch / 'payload'
        self.policy = self.scratch / 'policy-rc.d'
        self.stub_log = self.scratch / 'calls.log'
        # A session-guard payload: executable, exits 101 (a deny).
        self.write_file(self.payload, '#!/bin/sh\nexit 101\n', 0o755)

    def tearDown(self):
        self.temp.cleanup()

    @staticmethod
    def write_file(path, body, mode):
        path.write_text(body)
        path.chmod(mode)

    def write_stub(self, decision, mode=0o755):
        # A custom policy stub at the policy path: records every invocation
        # ("elogind <action>") and decides the exit status by "$2".
        self.write_file(self.policy,
                        "#!/bin/bash\nprintf '%%s\\n' \"$*\" >> %s\n%s\n"
                        % (str(self.stub_log), decision),
                        mode)

    def stub_calls(self):
        return self.stub_log.read_text().splitlines()

    def env(self, payload=True, policy=True):
        env = dict(os.environ, SPACED_UPDATE_TEST='1')
        if payload:
            env['SPACED_UPDATE_TEST_SESSION_PAYLOAD'] = str(self.payload)
        if policy:
            env['SPACED_UPDATE_TEST_SESSION_POLICY'] = str(self.policy)
        return env

    def guard(self, payload=True, policy=True):
        # Measured harness: source the head, then drop its -Eeuo pipefail and
        # ERR trap so refusals return instead of dying through update_failed.
        script = (". '%s'\n"
                  'set +Eeuo pipefail\n'
                  'trap - ERR\n'
                  'out=$(ensure_session_guard 2>&1); rc=$?\n'
                  "printf 'RC=%%s\\n' \"$rc\"\n"
                  "printf 'OUT_START|%%s|OUT_END\\n' \"$out\"\n" % self.head)
        result = subprocess.run(['bash', '-c', script], env=self.env(payload, policy),
                                capture_output=True, text=True, timeout=30)
        self.assertEqual(result.stderr, '')
        self.assertEqual(result.returncode, 0, result.stdout)
        rc_line, separated, rest = result.stdout.partition('\n')
        self.assertTrue(rc_line.startswith('RC='), result.stdout)
        self.assertTrue(separated and rest.startswith('OUT_START|')
                        and rest.endswith('|OUT_END\n'), result.stdout)
        return int(rc_line[3:]), rest[len('OUT_START|'):-len('|OUT_END\n')]

    # ---- payload refusals ----------------------------------------------------

    def test_payload_missing_refuses_package_changes(self):
        self.payload.unlink()
        rc, out = self.guard()
        self.assertEqual(rc, 1)
        self.assertEqual(out, MISSING)

    def test_payload_symlink_refuses_package_changes(self):
        real = self.scratch / 'payload-real'
        self.write_file(real, '#!/bin/sh\nexit 101\n', 0o755)
        self.payload.unlink()
        self.payload.symlink_to(real)
        rc, out = self.guard()
        self.assertEqual(rc, 1)
        self.assertEqual(out, MISSING)

    def test_payload_mode_644_refuses_package_changes(self):
        self.payload.chmod(0o644)
        rc, out = self.guard()
        self.assertEqual(rc, 1)
        self.assertEqual(out, MISSING)

    def test_payload_mode_664_is_not_executable_and_reads_as_missing(self):
        # Measured: 664 fails the executable check, so it reports the missing
        # protection, not the ownership/permissions refusal.
        self.payload.chmod(0o664)
        rc, out = self.guard()
        self.assertEqual(rc, 1)
        self.assertEqual(out, MISSING)

    def test_group_writable_payload_refuses_unsafe_permissions(self):
        # The ownership/permissions branch for a payload that is executable
        # but group-writable (8#764 & 8#022).
        self.payload.chmod(0o764)
        rc, out = self.guard()
        self.assertEqual(rc, 1)
        self.assertEqual(out, UNSAFE_PAYLOAD)

    # ---- TEST mode :? environment guards --------------------------------------

    def test_test_mode_without_session_payload_dies_named(self):
        rc, out = self.guard(payload=False)
        self.assertEqual(rc, 1)
        self.assertEqual(out, '%s: line 21: SPACED_UPDATE_TEST_SESSION_PAYLOAD:'
                            ' test session payload required' % self.head)

    def test_test_mode_without_session_policy_dies_named(self):
        rc, out = self.guard(policy=False)
        self.assertEqual(rc, 1)
        self.assertEqual(out, '%s: line 22: SPACED_UPDATE_TEST_SESSION_POLICY:'
                            ' isolated test policy required' % self.head)

    # ---- policy creation ------------------------------------------------------

    def test_absent_policy_becomes_a_symlink_to_the_payload(self):
        rc, out = self.guard()
        self.assertEqual(rc, 0)
        self.assertEqual(out, '')
        self.assertEqual(str(self.policy.readlink()), str(self.payload))
        # One symlink, no copy: the payload is still the regular file.
        self.assertTrue(stat.S_ISREG(self.payload.stat().st_mode))
        self.assertTrue(stat.S_ISLNK(self.policy.lstat().st_mode))

    def test_existing_payload_symlink_policy_passes_untouched(self):
        self.policy.symlink_to(self.payload)
        before = self.policy.lstat().st_ino
        rc, out = self.guard()
        self.assertEqual(rc, 0)
        self.assertEqual(out, '')
        # Nothing relinked: the same symlink is still in place.
        self.assertEqual(self.policy.lstat().st_ino, before)
        self.assertEqual(str(self.policy.readlink()), str(self.payload))

    def test_policy_in_a_missing_directory_surfaces_the_ln_error(self):
        self.policy = self.scratch / 'no-such-dir' / 'policy-rc.d'
        rc, out = self.guard()
        self.assertEqual(rc, 1)
        self.assertEqual(out, "ln: failed to create symbolic link '%s': No "
                              "such file or directory" % self.policy)

    # ---- unusable existing policy ----------------------------------------------

    def test_directory_policy_refuses_as_unusable(self):
        self.policy.mkdir()
        rc, out = self.guard()
        self.assertEqual(rc, 1)
        self.assertEqual(out, UNUSABLE)

    def test_dangling_symlink_policy_refuses_as_unusable(self):
        self.policy.symlink_to(self.scratch / 'no-target')
        rc, out = self.guard()
        self.assertEqual(rc, 1)
        self.assertEqual(out, UNUSABLE)

    # ---- custom policy probe ----------------------------------------------------

    def test_custom_policy_exiting_0_refuses_at_the_first_action(self):
        self.write_stub('exit 0')
        rc, out = self.guard()
        self.assertEqual(rc, 1)
        self.assertEqual(out, does_not_protect('stop'))
        # The probe stops at the first non-101: exactly one recorded call.
        self.assertEqual(self.stub_calls(), ['elogind stop'])

    def test_custom_policy_failing_only_force_reload_pins_probe_order(self):
        self.write_stub('case "$2" in force-reload) exit 0;; *) exit 101;; esac')
        rc, out = self.guard()
        self.assertEqual(rc, 1)
        self.assertEqual(out, does_not_protect('force-reload'))
        self.assertEqual(self.stub_calls(),
                         ['elogind ' + action for action in ACTIONS[:4]])

    def test_custom_policy_denying_every_action_passes_untouched(self):
        self.write_stub('exit 101')
        rc, out = self.guard()
        self.assertEqual(rc, 0)
        self.assertEqual(out, '')
        self.assertEqual(self.stub_calls(),
                         ['elogind ' + action for action in ACTIONS])
        # The administrator's policy remains a regular 755 file, not relinked.
        mode = self.policy.stat().st_mode
        self.assertTrue(stat.S_ISREG(mode))
        self.assertFalse(stat.S_ISLNK(self.policy.lstat().st_mode))
        self.assertEqual(stat.S_IMODE(mode), 0o755)

    def test_group_writable_custom_policy_refuses_before_any_probe(self):
        self.write_stub('exit 101', mode=0o775)
        rc, out = self.guard()
        self.assertEqual(rc, 1)
        self.assertEqual(out, UNSAFE_POLICY)
        self.assertFalse(self.stub_log.exists())


if __name__ == '__main__':
    unittest.main()
