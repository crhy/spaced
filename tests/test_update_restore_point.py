"""crhy/spaced#449 part 1: a Timeshift restore point before every upgrade.

No root and no real Timeshift: a fake `timeshift` on PATH records every call,
and the helper runs in its test mode exactly like the other update tests.
Covers: the snapshot is taken before anything is downloaded with the right
comment; it is skipped when nothing would be installed; a failed snapshot
stops before the download with a distinct code; --no-restore-point proceeds;
retention deletes only marked update snapshots beyond the newest three; and
the run-plan path (what the GUI uses) carries the option and the code.
"""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

from spaced_update_payload import session_payload

ROOT = Path(__file__).resolve().parents[1]
HELPER = ROOT / 'overlays/usr/lib/spaced-linux/spaced-update-helper'

# Two packages the simulated dist-upgrade would install.
SIMULATE_INST = 'Inst perl (5.38.0-4)\nInst curl (8.5.0-1)\nConf perl (5.38.0-4)'

# A plausible `timeshift --list` table: one "Fresh install", four marked
# update snapshots (oldest first by name) and one user-made snapshot.
LISTING = """Snapshot set                Date                 Type   Device     Comment
2026-11-01_10-00-00         2026-11-01 10:00:00  rsync  /dev/sda2  Fresh install
2026-11-15_12-00-00         2026-11-15 12:00:00  rsync  /dev/sda2  Spaced update: Before update 2026-11-15 12:00, 5 packages
2026-11-20_12-00-00         2026-11-20 12:00:00  rsync  /dev/sda2  Spaced update: Before update 2026-11-20 12:00, 3 packages
2026-11-25_12-00-00         2026-11-25 12:00:00  rsync  /dev/sda2  Spaced update: Before update 2026-11-25 12:00, 7 packages
2026-12-01_12-00-00         2026-12-01 12:00:00  rsync  /dev/sda2  My own snapshot
2026-12-05_12-00-00         2026-12-05 12:00:00  rsync  /dev/sda2  Spaced update: Before update 2026-12-05 12:00, 4 packages
"""


class RestorePointTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.state = Path(self.temp.name)
        self.fakebin = self.state / 'bin'
        self.fakebin.mkdir()
        self.log = self.state / 'commands'
        self.guard = self.state / 'spaced-update-apt-guard'
        self.guard.write_text('#!/bin/bash\nexit 0\n')
        self.guard.chmod(0o755)
        self.command('apt-get', r'''
printf 'apt-get %s\n' "$*" >> "$TEST_STATE/commands"
case " $* " in
  *" --simulate "*)
    [[ -z "${SIMULATE_INST:-}" ]] || printf '%s\n' "$SIMULATE_INST"
    exit "${SIMULATE_STATUS:-0}" ;;
esac
exit 0
''')
        self.command('dpkg', 'exit 0')
        self.command('dpkg-query', 'printf "installed\\n"')
        self.command('apt-mark', 'exit 0')
        self.command('update-initramfs', 'exit 0')
        self.command('update-grub', 'exit 0')
        self.command('flatpak', 'exit 0')
        self.command('findmnt', r'''
case " $* " in
  *" SOURCE "*) printf '/dev/sda2\n' ;;
  *" FSTYPE "*) printf 'ext4\n' ;;
esac
''')
        self.command('timeshift', r'''
printf 'timeshift %s\n' "$*" >> "$TEST_STATE/commands"
case " $* " in
  *" --create "*) exit "${TIMESHIFT_CREATE_STATUS:-0}" ;;
  *" --list "*)
    [[ -f "$TEST_STATE/listing" ]] && cat "$TEST_STATE/listing"
    exit "${TIMESHIFT_LIST_STATUS:-0}" ;;
  *" --delete "*) exit "${TIMESHIFT_DELETE_STATUS:-0}" ;;
esac
exit 0
''')
        self.payload = session_payload(self.state)
        self.env = dict(os.environ,
                        PATH=str(self.fakebin) + os.pathsep + os.environ['PATH'],
                        TEST_STATE=str(self.state),
                        SPACED_UPDATE_TEST='1',
                        SPACED_UPDATE_TEST_SESSION_PAYLOAD=self.payload,
                        SPACED_UPDATE_TEST_SESSION_POLICY=str(self.state / 'policy-rc.d'),
                        SPACED_UPDATE_TEST_GUARD=str(self.guard))

    def command(self, name, body):
        path = self.fakebin / name
        path.write_text('#!/bin/bash\n' + body + '\n')
        path.chmod(0o755)

    def run_helper(self, *args, env_extra=None, plan=None):
        env = dict(self.env)
        if env_extra:
            env.update(env_extra)
        if plan is not None:
            return subprocess.run(['bash', str(HELPER), 'run-plan'], env=env,
                                  input=plan, capture_output=True, text=True,
                                  timeout=60)
        return subprocess.run(['bash', str(HELPER), *args], env=env,
                              capture_output=True, text=True, timeout=60)

    def calls(self, name):
        """Recorded invocations of one fake, in order."""
        if not self.log.exists():
            return []
        prefix = name + ' '
        return [line[len(prefix):] for line in self.log.read_text().splitlines()
                if line.startswith(prefix)]

    def test_snapshot_is_taken_before_any_download_with_the_right_comment(self):
        result = self.run_helper('all', env_extra={'SIMULATE_INST': SIMULATE_INST})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('SPACED_STEP:16:Taking a restore point', result.stdout)
        self.assertLess(result.stdout.index('SPACED_STEP:16:'),
                        result.stdout.index('SPACED_STEP:20:'))
        creates = [call for call in self.calls('timeshift')
                   if call.startswith('--create')]
        self.assertEqual(len(creates), 1)
        self.assertRegex(creates[0],
                         r'--comments Spaced update: Before update '
                         r'\d{4}-\d{2}-\d{2} \d{2}:\d{2}, 2 packages')
        self.assertIn('--tags O', creates[0])
        self.assertIn('--snapshot-device /dev/sda2', creates[0])
        self.assertIn('--rsync --yes --scripted --quiet', creates[0])
        # The snapshot happened before the download, in the recorded order.
        text = self.log.read_text()
        self.assertLess(text.index('timeshift --create'),
                        text.index('--download-only'))

    def test_snapshot_is_skipped_when_nothing_would_be_installed(self):
        result = self.run_helper('all')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('Nothing to install; no restore point was taken.',
                      result.stdout)
        self.assertNotIn('SPACED_STEP:16:', result.stdout)
        self.assertEqual([call for call in self.calls('timeshift')
                          if call.startswith('--create')], [])

    def test_failed_snapshot_stops_before_the_download_with_a_distinct_code(self):
        result = self.run_helper('all', env_extra={
            'SIMULATE_INST': SIMULATE_INST, 'TIMESHIFT_CREATE_STATUS': '1'})
        self.assertEqual(result.returncode, 4, result.stdout)
        self.assertIn('The restore point could not be created', result.stdout)
        self.assertIn('No packages were installed by this attempt.', result.stdout)
        self.assertNotIn('SPACED_STEP:20:', result.stdout)
        self.assertEqual([call for call in self.calls('apt-get')
                          if '--download-only' in call], [])

    def test_no_restore_point_option_proceeds_without_a_snapshot(self):
        result = self.run_helper('all', '--no-restore-point', env_extra={
            'SIMULATE_INST': SIMULATE_INST, 'TIMESHIFT_CREATE_STATUS': '1'})
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn('Continuing without a restore point, as chosen.',
                      result.stdout)
        self.assertEqual([call for call in self.calls('timeshift')], [])
        self.assertTrue(any('--download-only' in call for call in self.calls('apt-get')))
        self.assertIn('SPACED_STEP:100:', result.stdout)

    def test_no_restore_point_option_also_works_for_selected_packages(self):
        result = self.run_helper('apt-install', 'curl', '--no-restore-point',
                                 env_extra={'TIMESHIFT_CREATE_STATUS': '1'})
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn('Continuing without a restore point, as chosen.',
                      result.stdout)
        self.assertEqual([call for call in self.calls('timeshift')], [])
        self.assertTrue(any('--only-upgrade --no-remove install curl' in call
                            for call in self.calls('apt-get')))

    def test_retention_deletes_only_marked_snapshots_beyond_the_newest_three(self):
        (self.state / 'listing').write_text(LISTING)
        result = self.run_helper('all', env_extra={'SIMULATE_INST': SIMULATE_INST})
        self.assertEqual(result.returncode, 0, result.stdout)
        deletes = [call for call in self.calls('timeshift')
                   if call.startswith('--delete')]
        self.assertEqual(len(deletes), 1)
        self.assertIn('--snapshot 2026-11-15_12-00-00', deletes[0])
        text = self.log.read_text() if self.log.exists() else ''
        for kept in ('2026-11-20_12-00-00', '2026-11-25_12-00-00',
                     '2026-12-05_12-00-00'):
            self.assertNotIn(f'--delete --snapshot {kept}', text)
        # "Fresh install" and the user-made snapshot carry no marker.
        self.assertNotIn('--delete --snapshot 2026-11-01_10-00-00', text)
        self.assertNotIn('--delete --snapshot 2026-12-01_12-00-00', text)

    def test_retention_failure_never_fails_the_update(self):
        result = self.run_helper('all', env_extra={
            'SIMULATE_INST': SIMULATE_INST, 'TIMESHIFT_LIST_STATUS': '1'})
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn('SPACED_STEP:100:', result.stdout)

    def test_run_plan_path_carries_the_option_and_the_distinct_code(self):
        # What the GUI does: one pkexec run-plan feeding the plan on stdin.
        result = self.run_helper(plan='all --no-restore-point\n', env_extra={
            'SIMULATE_INST': SIMULATE_INST, 'TIMESHIFT_CREATE_STATUS': '1'})
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn('Continuing without a restore point, as chosen.',
                      result.stdout)
        result = self.run_helper(plan='all\n', env_extra={
            'SIMULATE_INST': SIMULATE_INST, 'TIMESHIFT_CREATE_STATUS': '1'})
        self.assertEqual(result.returncode, 4, result.stdout)
        self.assertIn('The restore point could not be created', result.stdout)


if __name__ == '__main__':
    unittest.main()