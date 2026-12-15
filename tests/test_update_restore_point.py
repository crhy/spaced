"""Issue #449 part 1: a Timeshift restore point before every upgrade.

No root and no real Timeshift: a fake `timeshift` on PATH records every call,
and the helper runs in its test mode. The test-mode restore-point hook
(SPACED_UPDATE_TEST_RESTORE_POINT) keeps these tests - and every other helper
test - from ever touching a machine's real Timeshift, which developer boxes
have installed.
"""
import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

from spaced_update_payload import session_payload

ROOT = Path(__file__).resolve().parents[1]
HELPER = ROOT / 'overlays/usr/lib/spaced-linux/spaced-update-helper'
GUI = ROOT / 'overlays/usr/lib/spaced-linux/spaced-update.py'

PLAN_TWO_PACKAGES = """Reading package lists...
Inst curl:amd64 [8.5.0-1] (8.6.0-1)
Inst bash:amd64 [5.2.15-1] (5.2.21-1)
Conf curl:amd64 (8.6.0-1)
"""

PLAN_NOTHING = """Reading package lists...
0 upgraded, 0 newly installed, 0 to remove and 0 not upgraded.
"""

# Four marked update snapshots (one older than the newest three to keep),
# a "Fresh install" and a user-made one - neither of which may ever be
# deleted by retention.
LIST_WITH_FIVE_SNAPSHOTS = """Num       > Name                 Tags  Description
------------------------------------------------------------------------------
0       > 2026-11-01_10-00-00   O     Spaced update: Before update 2026-11-01 10:00, 3 packages
1       > 2026-11-15_10-00-00   O     Spaced update: Before update 2026-11-15 10:00, 2 packages
2       > 2026-12-01_10-00-00   O     Spaced update: Before update 2026-12-01 10:00, 5 packages
3       > 2026-10-01_10-00-00   O     Spaced update: Before update 2026-10-01 10:00, 4 packages
4       > 2026-09-15_09-00-00   O     Fresh install
5       > 2026-08-01_08-00-00   O     my own snapshot before I broke things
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
    cat "$TEST_STATE/plan" 2>/dev/null
    exit "${SIMULATE_STATUS:-0}" ;;
  *" --download-only "*) exit 0 ;;
esac
exit 0
''')
        self.command('dpkg', 'exit 0')
        self.command('dpkg-query', 'printf "installed"')
        self.command('apt-mark', 'exit 0')
        self.command('update-initramfs', 'exit 0')
        self.command('update-grub', 'exit 0')
        self.command('flatpak', 'exit 0')
        self.command('findmnt', r'''
case "$*" in
  *SOURCE*) printf '%s\n' "$ROOT_DEVICE" ;;
  *FSTYPE*) printf '%s\n' "$ROOT_FSTYPE" ;;
esac
''')
        self.command('timeshift', r'''
printf 'timeshift %s\n' "$*" >> "$TEST_STATE/commands"
case "$1" in
  --create)
    [ -n "${CREATE_OUTPUT:-}" ] && printf '%s' "$CREATE_OUTPUT"
    exit "${CREATE_STATUS:-0}" ;;
  --list) cat "$TEST_STATE/list" 2>/dev/null ;;
esac
exit 0
''')
        (self.state / 'plan').write_text(PLAN_TWO_PACKAGES)
        self.payload = session_payload(self.state)
        self.env = dict(os.environ,
                        PATH=str(self.fakebin) + os.pathsep + os.environ['PATH'],
                        TEST_STATE=str(self.state),
                        ROOT_DEVICE='/dev/sda2', ROOT_FSTYPE='ext4',
                        SPACED_UPDATE_TEST='1',
                        SPACED_UPDATE_TEST_RESTORE_POINT='1',
                        SPACED_UPDATE_TEST_SESSION_PAYLOAD=self.payload,
                        SPACED_UPDATE_TEST_SESSION_POLICY=str(self.state / 'policy-rc.d'),
                        SPACED_UPDATE_TEST_GUARD=str(self.guard))

    def command(self, name, body):
        path = self.fakebin / name
        path.write_text('#!/bin/bash\n' + body + '\n')
        path.chmod(0o755)

    def run_helper(self, *args, **overrides):
        env = dict(self.env, **overrides)
        return subprocess.run(['bash', str(HELPER), *args], env=env,
                              capture_output=True, text=True, timeout=60)

    def lines(self, prefix):
        if not self.log.exists():
            return []
        return [line for line in self.log.read_text().splitlines()
                if line.startswith(prefix)]

    def deleted_snapshots(self):
        deleted = []
        for line in self.lines('timeshift '):
            if line.startswith('timeshift --delete '):
                match = re.search(r'--snapshot (\S+)', line)
                self.assertIsNotNone(match, line)
                deleted.append(match.group(1))
        return deleted

    def test_restore_point_is_taken_before_anything_is_downloaded(self):
        result = self.run_helper('all')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('SPACED_STEP:17:Taking a restore point', result.stdout)
        creates = [line for line in self.lines('timeshift ') if ' --create ' in line]
        self.assertEqual(len(creates), 1, creates)
        self.assertRegex(
            creates[0],
            r'--comments Spaced update: Before update \d{4}-\d{2}-\d{2} \d{2}:\d{2}, 2 packages ')
        self.assertIn('--tags O', creates[0])
        self.assertIn('--snapshot-device /dev/sda2', creates[0])
        self.assertIn('--rsync --yes --scripted --quiet', creates[0])
        all_lines = self.log.read_text().splitlines()
        create_at = next(i for i, line in enumerate(all_lines)
                         if 'timeshift' in line and '--create' in line)
        download_at = next(i for i, line in enumerate(all_lines)
                           if '--download-only' in line)
        self.assertLess(create_at, download_at,
                        'the snapshot must precede the download')

    def test_no_snapshot_when_nothing_will_be_installed(self):
        (self.state / 'plan').write_text(PLAN_NOTHING)
        result = self.run_helper('all')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('Nothing will be installed; no restore point is needed.',
                      result.stdout)
        self.assertNotIn('SPACED_STEP:17', result.stdout)
        self.assertEqual(self.lines('timeshift '), [])
        self.assertTrue(any('--download-only' in line
                            for line in self.lines('apt-get ')))

    def test_failed_snapshot_stops_before_any_download(self):
        result = self.run_helper('all', CREATE_STATUS='42')
        self.assertEqual(result.returncode, 4, result.stdout + result.stderr)
        self.assertIn('The restore point could not be taken (status 42); '
                      'nothing was installed.', result.stdout)
        self.assertIn('SPACED_STEP:17:Taking a restore point', result.stdout)
        self.assertNotIn('SPACED_STEP:20', result.stdout)
        self.assertFalse(any('--download-only' in line
                             for line in self.lines('apt-get ')))

    def test_restore_point_progress_collapses_and_shows_percent(self):
        # Issue #470: Timeshift repeats its progress line; each distinct
        # integer percent becomes one updating step and the raw progress must
        # not flood "Technical details".
        result = self.run_helper('all', CREATE_OUTPUT=(
            '  0.00% complete (??? remaining)\n'
            '  0.00% complete (??? remaining)\n'
            ' 25.00% copying (1.2GB 5.6GB)\n'
            ' 25.00% copying (1.2GB 5.6GB)\n'
            ' 60.00% copying (3.4GB 5.6GB)\n'
            ' 100.00% complete (0B 0B)\n'))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        out = result.stdout
        order = [int(m) for m in re.findall(r'Taking a restore point… (\d+)%', out)]
        self.assertEqual(order, [0, 25, 60, 100])
        self.assertEqual(out.count('Taking a restore point… 25%'), 1)
        self.assertNotIn(' 0.00% complete', out)
        self.assertNotIn(' 25.00% copying', out)

    def test_restore_point_progress_handles_carriage_returns(self):
        # Timeshift updates progress in place with carriage returns; each
        # update still collapses into the one advancing step line.
        result = self.run_helper('all', CREATE_OUTPUT=(
            '  0.00% complete\r 33.00% copying\r 66.00% copying\r100.00% complete\n'))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        order = [int(m) for m in re.findall(r'Taking a restore point… (\d+)%',
                                            result.stdout)]
        self.assertEqual(order, [0, 33, 66, 100])

    def test_restore_point_without_progress_invents_no_percent(self):
        # When Timeshift supplies no usable percentage the step stays as it
        # was; no percent is invented (issue #470 acceptance).
        result = self.run_helper('all', CREATE_OUTPUT='Creating the snapshot now\n')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('Creating the snapshot now', result.stdout)
        self.assertNotIn('… 0%', result.stdout)
        self.assertIn('SPACED_STEP:17:Taking a restore point\n', result.stdout)

    def test_failed_snapshot_with_progress_reports_failure_not_success(self):
        # A snapshot that fails partway shows its real progress but reports
        # the failure, never a 100% success or a skipped step (issue #470).
        result = self.run_helper('all',
                                 CREATE_OUTPUT=' 40.00% copying (2.0GB 5.6GB)\n',
                                 CREATE_STATUS='42')
        self.assertEqual(result.returncode, 4, result.stdout + result.stderr)
        self.assertIn('The restore point could not be taken (status 42); '
                      'nothing was installed.', result.stdout)
        self.assertIn('Taking a restore point… 40%', result.stdout)
        self.assertNotIn('SPACED_STEP:20', result.stdout)
        self.assertNotIn('SPACED_STEP:100', result.stdout)

    def test_no_restore_point_proceeds_without_a_snapshot(self):
        result = self.run_helper('all', '--no-restore-point')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('Updating without a restore point, as you chose.',
                      result.stdout)
        self.assertNotIn('SPACED_STEP:17', result.stdout)
        self.assertEqual(self.lines('timeshift '), [])
        self.assertTrue(any('--download-only' in line
                            for line in self.lines('apt-get ')))

    def test_selected_install_accepts_the_option_and_keeps_the_selection(self):
        result = self.run_helper('apt-install', 'curl', '--no-restore-point')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('Updating without a restore point, as you chose.',
                      result.stdout)
        downloads = [line for line in self.lines('apt-get ')
                     if '--download-only' in line]
        self.assertTrue(downloads)
        self.assertIn('--only-upgrade --no-remove install curl', downloads[0])
        self.assertNotIn('--no-restore-point', downloads[0])

    def test_retention_keeps_the_newest_three_and_deletes_only_older_marked(self):
        (self.state / 'list').write_text(LIST_WITH_FIVE_SNAPSHOTS)
        result = self.run_helper('all')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.deleted_snapshots(), ['2026-10-01_10-00-00'])

    def test_test_mode_without_the_hook_never_touches_the_real_timeshift(self):
        result = self.run_helper('all', SPACED_UPDATE_TEST_RESTORE_POINT='')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('Restore point skipped (test mode).', result.stdout)
        self.assertEqual(self.lines('timeshift '), [])
        self.assertTrue(any('--download-only' in line
                            for line in self.lines('apt-get ')))

    def test_the_gui_and_the_helper_agree_on_the_restore_point_status(self):
        self.assertRegex(GUI.read_text(), r'RESTORE_POINT_STATUS = 4')
        self.assertRegex(HELPER.read_text(), r'RESTORE_POINT_STATUS=4')


if __name__ == '__main__':
    unittest.main()