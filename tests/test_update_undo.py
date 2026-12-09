"""crhy/spaced#449 part 2: "Undo last update" in Spaced Update.

No root and no real Timeshift: a fake `timeshift` on PATH records every call,
and the helper runs in its test mode exactly like the other update tests.
Covers: undo-plan picks the newest marked snapshot (none / one / several);
undo-apply refuses unmarked and missing names and passes the right Timeshift
restore arguments; the run-plan path (what the GUI uses) carries the undo
step; and the GUI confirmation text names the date and package count (the
text builder and plan parser are tested as functions, not through GTK).
"""
import os
from pathlib import Path
import importlib.util
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
LIB = ROOT / 'overlays/usr/lib/spaced-linux'
sys.dont_write_bytecode = True
HELPER = LIB / 'spaced-update-helper'

# A plausible `timeshift --list` table: one "Fresh install", two marked
# update snapshots (oldest first by name) and one user-made snapshot.
LISTING = """Snapshot set                Date                 Type   Device     Comment
2026-11-01_10-00-00         2026-11-01 10:00:00  rsync  /dev/sda2  Fresh install
2026-11-15_12-00-00         2026-11-15 12:00:00  rsync  /dev/sda2  Spaced update: Before update 2026-11-15 12:00, 5 packages
2026-11-20_12-00-00         2026-11-20 12:00:00  rsync  /dev/sda2  My own snapshot
2026-12-05_12-00-00         2026-12-05 12:00:00  rsync  /dev/sda2  Spaced update: Before update 2026-12-05 12:00, 4 packages
"""

try:
    _spec = importlib.util.spec_from_file_location(
        'spaced_update_undo', LIB / 'spaced-update.py')
    spaced_update = importlib.util.module_from_spec(_spec)
    _spec.loader.exec_module(spaced_update)
except Exception:
    # GUI text-builder tests are skipped where PyGObject/GTK is unavailable;
    # the helper tests below run everywhere.
    spaced_update = None


class UndoHelperTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.state = Path(self.temp.name)
        self.fakebin = self.state / 'bin'
        self.fakebin.mkdir()
        self.log = self.state / 'commands'
        self.command('timeshift', r'''
printf 'timeshift %s\n' "$*" >> "$TEST_STATE/commands"
case " $* " in
  *" --list "*)
    [[ -f "$TEST_STATE/listing" ]] && cat "$TEST_STATE/listing"
    exit "${TIMESHIFT_LIST_STATUS:-0}" ;;
  *" --restore "*) exit "${TIMESHIFT_RESTORE_STATUS:-0}" ;;
esac
exit 0
''')
        self.env = dict(os.environ,
                        PATH=str(self.fakebin) + os.pathsep + os.environ['PATH'],
                        TEST_STATE=str(self.state),
                        SPACED_UPDATE_TEST='1')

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

    def write_listing(self, text):
        (self.state / 'listing').write_text(text)

    def test_plan_with_no_snapshots_exits_three_and_prints_nothing(self):
        # No listing file at all: timeshift --list prints nothing.
        result = self.run_helper('undo-plan')
        self.assertEqual(result.returncode, 3, result.stdout)
        self.assertNotIn('UNDO_SNAPSHOT', result.stdout)

    def test_plan_with_only_unmarked_snapshots_exits_three(self):
        self.write_listing(
            'Snapshot set                Date                 Type   Device     Comment\n'
            '2026-11-01_10-00-00         2026-11-01 10:00:00  rsync  /dev/sda2  Fresh install\n'
            '2026-11-20_12-00-00         2026-11-20 12:00:00  rsync  /dev/sda2  My own snapshot\n')
        result = self.run_helper('undo-plan')
        self.assertEqual(result.returncode, 3, result.stdout)
        self.assertNotIn('UNDO_SNAPSHOT', result.stdout)
        self.assertEqual(self.calls('timeshift'), ['--list'])

    def test_plan_with_one_marked_snapshot_reports_it(self):
        self.write_listing(
            'Snapshot set                Date                 Type   Device     Comment\n'
            '2026-12-05_12-00-00         2026-12-05 12:00:00  rsync  /dev/sda2  Spaced update: Before update 2026-12-05 12:00, 4 packages\n')
        result = self.run_helper('undo-plan')
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn('UNDO_SNAPSHOT 2026-12-05_12-00-00', result.stdout)
        self.assertIn('UNDO_DATE 2026-12-05 12:00', result.stdout)
        self.assertIn('UNDO_PACKAGES 4', result.stdout)
        self.assertIn('UNDO_COMMENT Spaced update: Before update '
                      '2026-12-05 12:00, 4 packages', result.stdout)

    def test_plan_picks_the_newest_marked_snapshot_over_unmarked_ones(self):
        self.write_listing(LISTING)
        result = self.run_helper('undo-plan')
        self.assertEqual(result.returncode, 0, result.stdout)
        # Newest marked wins over "Fresh install" and the user-made snapshot,
        # and over the older marked one.
        self.assertIn('UNDO_SNAPSHOT 2026-12-05_12-00-00', result.stdout)
        self.assertNotIn('UNDO_SNAPSHOT 2026-11-15_12-00-00', result.stdout)
        self.assertNotIn('UNDO_SNAPSHOT 2026-11-01_10-00-00', result.stdout)
        self.assertNotIn('UNDO_SNAPSHOT 2026-11-20_12-00-00', result.stdout)

    def test_plan_fails_when_timeshift_cannot_list(self):
        result = self.run_helper('undo-plan',
                                 env_extra={'TIMESHIFT_LIST_STATUS': '1'})
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn('Timeshift could not list its snapshots.', result.stdout)

    def test_plan_rejects_extra_arguments(self):
        result = self.run_helper('undo-plan', 'extra')
        self.assertEqual(result.returncode, 2, result.stdout)
        self.assertIn('Unexpected undo arguments.', result.stdout)

    def test_apply_refuses_an_unmarked_snapshot_name(self):
        self.write_listing(LISTING)
        result = self.run_helper('undo-apply', '2026-11-01_10-00-00')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('is not a Spaced update snapshot; refusing to restore it.',
                      result.stdout)
        self.assertEqual([call for call in self.calls('timeshift')
                          if call.startswith('--restore')], [])

    def test_apply_refuses_a_user_made_snapshot_name(self):
        self.write_listing(LISTING)
        result = self.run_helper('undo-apply', '2026-11-20_12-00-00')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('is not a Spaced update snapshot; refusing to restore it.',
                      result.stdout)
        self.assertEqual([call for call in self.calls('timeshift')
                          if call.startswith('--restore')], [])

    def test_apply_refuses_a_snapshot_that_no_longer_exists(self):
        self.write_listing(LISTING)
        result = self.run_helper('undo-apply', '2026-12-31_12-00-00')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('no longer exists; nothing was restored.', result.stdout)
        self.assertEqual([call for call in self.calls('timeshift')
                          if call.startswith('--restore')], [])

    def test_apply_refuses_a_malformed_snapshot_name(self):
        self.write_listing(LISTING)
        result = self.run_helper('undo-apply', '../../etc/passwd')
        self.assertEqual(result.returncode, 2, result.stdout)
        self.assertIn('Invalid update snapshot name.', result.stdout)
        self.assertEqual(self.calls('timeshift'), [])

    def test_apply_needs_exactly_one_snapshot_name(self):
        result = self.run_helper('undo-apply')
        self.assertEqual(result.returncode, 2, result.stdout)
        self.assertIn('Unexpected undo arguments.', result.stdout)
        result = self.run_helper('undo-apply', 'a', 'b')
        self.assertEqual(result.returncode, 2, result.stdout)

    def test_apply_restores_a_marked_snapshot_with_the_right_arguments(self):
        self.write_listing(LISTING)
        result = self.run_helper('undo-apply', '2026-12-05_12-00-00')
        self.assertEqual(result.returncode, 0, result.stdout)
        restores = [call for call in self.calls('timeshift')
                    if call.startswith('--restore')]
        self.assertEqual(len(restores), 1)
        self.assertIn('--snapshot 2026-12-05_12-00-00', restores[0])
        # Rsync mode (every update snapshot is taken in it) keeps home
        # folders out of snapshots, so the restore never touches them.
        self.assertIn('--rsync', restores[0])
        self.assertIn('--scripted --yes', restores[0])
        self.assertIn('SPACED_STEP:100:Update undone', result.stdout)
        self.assertIn('Restart the computer to use the restored system.',
                      result.stdout)

    def test_apply_failure_is_reported_and_never_clones_success(self):
        self.write_listing(LISTING)
        result = self.run_helper('undo-apply', '2026-12-05_12-00-00',
                                 env_extra={'TIMESHIFT_RESTORE_STATUS': '1'})
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('could not be restored', result.stdout)
        self.assertNotIn('SPACED_STEP:100:Update undone', result.stdout)

    def test_run_plan_path_carries_the_undo_apply_step(self):
        # What the GUI does: one pkexec run-plan feeding the plan on stdin.
        self.write_listing(LISTING)
        result = self.run_helper(plan='undo-apply 2026-12-05_12-00-00\n')
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn('SPACED_PLAN_STEP:undo-apply 2026-12-05_12-00-00',
                      result.stdout)
        self.assertIn('SPACED_STEP:100:Update undone', result.stdout)
        restores = [call for call in self.calls('timeshift')
                    if call.startswith('--restore')]
        self.assertEqual(len(restores), 1)
        self.assertIn('--snapshot 2026-12-05_12-00-00', restores[0])


@unittest.skipIf(spaced_update is None, 'needs PyGObject/GTK')
class UndoTextTests(unittest.TestCase):
    def test_parse_undo_plan_reads_every_field(self):
        plan = spaced_update.parse_undo_plan(
            'UNDO_SNAPSHOT 2026-12-05_12-00-00\n'
            'UNDO_DATE 2026-12-05 12:00\n'
            'UNDO_PACKAGES 4\n'
            'UNDO_COMMENT Spaced update: Before update 2026-12-05 12:00, 4 packages\n')
        self.assertEqual(plan['name'], '2026-12-05_12-00-00')
        self.assertEqual(plan['date'], '2026-12-05 12:00')
        self.assertEqual(plan['packages'], 4)
        self.assertEqual(plan['comment'],
                         'Spaced update: Before update 2026-12-05 12:00, 4 packages')

    def test_parse_undo_plan_without_a_name_is_none(self):
        self.assertIsNone(spaced_update.parse_undo_plan(''))
        self.assertIsNone(spaced_update.parse_undo_plan(None))
        self.assertIsNone(spaced_update.parse_undo_plan('hello world\n'))

    def test_parse_undo_plan_without_date_or_packages_keeps_the_name(self):
        plan = spaced_update.parse_undo_plan('UNDO_SNAPSHOT 2026-12-05_12-00-00\n')
        self.assertEqual(plan, {'name': '2026-12-05_12-00-00'})

    def test_parse_undo_plan_ignores_malformed_lines(self):
        plan = spaced_update.parse_undo_plan(
            'UNDO_SNAPSHOT 2026-12-05_12-00-00\n'
            'UNDO_DATE\n'
            'UNDO_PACKAGES x\n'
            'UNDO_PACKAGES 1 2\n'
            'junk\n')
        self.assertEqual(plan, {'name': '2026-12-05_12-00-00'})

    def test_confirm_text_names_the_date_and_the_package_count(self):
        text = spaced_update.undo_confirm_text(
            {'date': '2026-12-05 12:00', 'packages': 4})
        self.assertIn('the update of 2026-12-05 12:00 (4 packages)', text)
        self.assertIn('home folders are never touched', text)

    def test_confirm_text_uses_the_singular_for_one_package(self):
        text = spaced_update.undo_confirm_text(
            {'date': '2026-12-05 12:00', 'packages': 1})
        self.assertIn('the update of 2026-12-05 12:00 (1 package)', text)

    def test_confirm_text_falls_back_when_the_comment_carries_no_date(self):
        text = spaced_update.undo_confirm_text({'name': '2026-12-05_12-00-00'})
        self.assertIn('the last Spaced Update', text)
        self.assertIn('home folders are never touched', text)
        self.assertNotIn('packages', text)

    def test_confirm_text_of_an_empty_plan_is_still_plain_words(self):
        text = spaced_update.undo_confirm_text(None)
        self.assertIn('the last Spaced Update', text)
        self.assertIn('home folders are never touched', text)

    def test_no_snapshot_status_matches_the_helper_constant(self):
        # The GUI and the helper must agree on "no update snapshot to undo".
        self.assertEqual(spaced_update.UNDO_NO_SNAPSHOT_STATUS, 3)


if __name__ == '__main__':
    unittest.main()