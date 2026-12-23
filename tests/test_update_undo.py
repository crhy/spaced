"""Issue #449 item 2: "Undo last update" in Spaced Update.

No root and no real Timeshift: a fake `timeshift` and `findmnt` on PATH record
every call, and the helper runs in its test mode (SPACED_UPDATE_TEST=1), which
also lets the fake name any system disk. The undo modes must never touch APT,
so the fake apt-get/dpkg record their calls and the tests assert none happen.

The GUI side is tested without a display: parse_undo_plan() and
undo_confirm_text() are module-level functions in spaced-update.py, loaded
with importlib the way tests/test_update_cleanup_plan_guard.py does it. No
test is skipped: GTK 3 imports fine on the build host, and a broken
spaced-update.py must fail these tests, never hide them.
"""
import importlib.util
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LIB = ROOT / 'overlays/usr/lib/spaced-linux'
HELPER = LIB / 'spaced-update-helper'
GUI = LIB / 'spaced-update.py'
POLICY = ROOT / 'overlays/usr/share/polkit-1/actions/com.spacedlinux.update.policy'
sys.dont_write_bytecode = True

_spec = importlib.util.spec_from_file_location('spaced_update_undo', GUI)
spaced_update = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(spaced_update)

# Marked update snapshots (the format Timeshift really prints: "<num> > <name>
# <tags> <description>"), one older than the newest, plus a "Fresh install"
# and a user-made snapshot - neither of which may ever be restored here.
LIST_TWO_UPDATES = """Num       > Name                 Tags  Description
------------------------------------------------------------------------------
0       > 2026-11-15_10-00-00   O     Spaced update: Before update 2026-11-15 10:00, 2 packages
1       > 2026-12-01_10-00-00   O     Spaced update: Before update 2026-12-01 10:00, 5 packages
2       > 2026-09-15_09-00-00   O     Fresh install
3       > 2026-08-01_08-00-00   O     my own snapshot before I broke things
"""

LIST_UNMARKED_ONLY = """Num       > Name                 Tags  Description
------------------------------------------------------------------------------
0       > 2026-09-15_09-00-00   O     Fresh install
1       > 2026-08-01_08-00-00   O     my own snapshot before I broke things
"""


class UndoHelperTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.state = Path(self.temp.name)
        self.fakebin = self.state / 'bin'
        self.fakebin.mkdir()
        self.log = self.state / 'commands'
        self.command('apt-get', 'printf "apt-get %s\\n" "$*" >> "$TEST_STATE/commands"\nexit 0')
        self.command('dpkg', 'printf "dpkg %s\\n" "$*" >> "$TEST_STATE/commands"\nexit 0')
        self.command('findmnt', r'''
case "$*" in
  *SOURCE*) printf '%s\n' "$ROOT_DEVICE" ;;
  *FSTYPE*) printf '%s\n' "$ROOT_FSTYPE" ;;
esac
''')
        self.command('timeshift', r'''
printf 'timeshift %s\n' "$*" >> "$TEST_STATE/commands"
case "$1" in
  --list) cat "$TEST_STATE/list" 2>/dev/null ;;
  --restore) exit "${RESTORE_STATUS:-0}" ;;
esac
exit 0
''')
        (self.state / 'list').write_text(LIST_TWO_UPDATES)
        self.env = dict(os.environ,
                        PATH=str(self.fakebin) + os.pathsep + os.environ['PATH'],
                        TEST_STATE=str(self.state),
                        ROOT_DEVICE='/dev/sda2', ROOT_FSTYPE='ext4',
                        SPACED_UPDATE_TEST='1')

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

    def test_plan_reports_the_newest_marked_snapshot(self):
        result = self.run_helper('undo-plan')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('UNDO_SNAPSHOT 2026-12-01_10-00-00', result.stdout)
        self.assertIn('UNDO_DATE 2026-12-01 10:00', result.stdout)
        self.assertIn('UNDO_PACKAGES 5', result.stdout)
        self.assertIn('UNDO_COMMENT Spaced update: Before update 2026-12-01 10:00, 5 packages',
                      result.stdout)

    def test_plan_picks_the_newest_even_when_the_list_is_out_of_order(self):
        result = self.run_helper('undo-plan')
        # The newest marked name wins regardless of row order: the list above
        # has 2026-11-15 before 2026-12-01, and an older marked one after.
        self.assertIn('UNDO_SNAPSHOT 2026-12-01_10-00-00', result.stdout)
        self.assertNotIn('UNDO_SNAPSHOT 2026-11-15_10-00-00', result.stdout)

    def test_plan_finds_nothing_when_only_unmarked_snapshots_exist(self):
        (self.state / 'list').write_text(LIST_UNMARKED_ONLY)
        result = self.run_helper('undo-plan')
        self.assertEqual(result.returncode, 3, result.stdout + result.stderr)
        self.assertIn('No Spaced update snapshot is available to undo.',
                      result.stdout)

    def test_plan_finds_nothing_when_there_are_no_snapshots(self):
        (self.state / 'list').write_text('')
        result = self.run_helper('undo-plan')
        self.assertEqual(result.returncode, 3, result.stdout + result.stderr)
        self.assertIn('No Spaced update snapshot is available to undo.',
                      result.stdout)

    def test_plan_ignores_unmarked_snapshots_even_when_newer(self):
        (self.state / 'list').write_text(
            LIST_TWO_UPDATES.replace(
                '2       > 2026-09-15_09-00-00   O     Fresh install',
                '2       > 2027-01-01_00-00-00   O     Fresh install'))
        result = self.run_helper('undo-plan')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('UNDO_SNAPSHOT 2026-12-01_10-00-00', result.stdout)

    def test_plan_is_read_only_and_never_touches_apt(self):
        self.run_helper('undo-plan')
        self.assertEqual(self.lines('apt-get '), [])
        self.assertEqual(self.lines('dpkg '), [])
        self.assertEqual(self.lines('timeshift --delete '), [])

    def test_apply_refuses_an_unmarked_snapshot(self):
        result = self.run_helper('undo-apply', '2026-09-15_09-00-00')
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn('is not a Spaced update snapshot; refusing to restore it.',
                      result.stdout)
        self.assertEqual(self.lines('timeshift --restore '), [])

    def test_apply_refuses_a_snapshot_that_does_not_exist(self):
        result = self.run_helper('undo-apply', '2020-01-01_00-00-00')
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn('is not a Spaced update snapshot; refusing to restore it.',
                      result.stdout)
        self.assertEqual(self.lines('timeshift --restore '), [])

    def test_apply_restores_the_marked_snapshot_with_the_right_arguments(self):
        result = self.run_helper('undo-apply', '2026-12-01_10-00-00')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        restores = self.lines('timeshift --restore ')
        self.assertEqual(len(restores), 1, restores)
        self.assertIn('--snapshot 2026-12-01_10-00-00', restores[0])
        self.assertIn('--snapshot-device /dev/sda2', restores[0])
        self.assertIn('--rsync', restores[0])
        self.assertIn('--scripted --yes', restores[0])
        self.assertIn('SPACED_STEP:100:Update undone', result.stdout)
        self.assertIn('Restart the computer to use the restored system.',
                      result.stdout)

    def test_apply_reports_a_failed_restore(self):
        result = self.run_helper('undo-apply', '2026-12-01_10-00-00',
                                 RESTORE_STATUS='42')
        # issue #519: never claim that nothing changed after Timeshift had started.
        self.assertEqual(result.returncode, spaced_update.UNDO_PARTIAL_STATUS,
                         result.stdout + result.stderr)
        self.assertIn('(status 42)', result.stdout)
        self.assertIn('may be part-way restored', result.stdout)
        self.assertNotIn('SPACED_STEP:100', result.stdout)

    def test_apply_never_touches_apt(self):
        self.run_helper('undo-apply', '2026-12-01_10-00-00')
        self.assertEqual(self.lines('apt-get '), [])
        self.assertEqual(self.lines('dpkg '), [])

    def test_usage_errors_are_rejected_before_anything_runs(self):
        for args in (('undo-plan', 'extra'), ('undo-apply',), ('undo-apply', 'a', 'b'),
                     ('undo-apply', 'not-a-snapshot'), ('reboot', 'extra')):
            with self.subTest(args=args):
                result = self.run_helper(*args)
                self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertEqual(self.lines('timeshift '), [])
        self.assertEqual(self.lines('apt-get '), [])

    def test_run_plan_carries_the_undo_step_and_validates_its_name(self):
        # run-plan reads the plan on stdin.
        result = subprocess.run(
            ['bash', str(HELPER), 'run-plan'],
            input='undo-apply 2026-12-01_10-00-00\n',
            env=self.env, capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(len(self.lines('timeshift --restore ')), 1)
        self.assertIn('--snapshot 2026-12-01_10-00-00',
                      self.lines('timeshift --restore ')[0])
        bad = subprocess.run(
            ['bash', str(HELPER), 'run-plan'],
            input='undo-apply not-a-snapshot\n',
            env=self.env, capture_output=True, text=True, timeout=60)
        self.assertEqual(bad.returncode, 2, bad.stdout + bad.stderr)
        self.assertIn('Invalid update snapshot name.', bad.stdout)
        # The rejected plan must not have restored anything.
        self.assertEqual(len(self.lines('timeshift --restore ')), 1)

    def test_undo_stops_when_the_system_disk_cannot_be_identified(self):
        # Test mode relaxes the block-device requirement but still refuses an
        # empty device; the production wording is not logged in test mode.
        result = self.run_helper('undo-plan', ROOT_DEVICE='')
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertNotIn('UNDO_SNAPSHOT', result.stdout)
        apply_result = self.run_helper('undo-apply', '2026-12-01_10-00-00',
                                       ROOT_DEVICE='')
        self.assertEqual(apply_result.returncode, 1, apply_result.stdout + apply_result.stderr)
        self.assertEqual(self.lines('timeshift --restore '), [])

    def test_the_gui_and_the_helper_agree_on_the_no_snapshot_status(self):
        self.assertRegex(GUI.read_text(), r'UNDO_NO_SNAPSHOT_STATUS = 3')
        self.assertRegex(HELPER.read_text(), r'UNDO_NO_SNAPSHOT_STATUS=3')


class UndoTextTests(unittest.TestCase):
    def test_parse_undo_plan_reads_every_field(self):
        plan = spaced_update.parse_undo_plan(
            'UNDO_SNAPSHOT 2026-12-01_10-00-00\n'
            'UNDO_DATE 2026-12-01 10:00\n'
            'UNDO_PACKAGES 5\n'
            'UNDO_COMMENT Spaced update: Before update 2026-12-01 10:00, 5 packages\n')
        self.assertEqual(plan['name'], '2026-12-01_10-00-00')
        self.assertEqual(plan['date'], '2026-12-01')
        self.assertEqual(plan['time'], '10:00')
        self.assertEqual(plan['packages'], 5)
        self.assertEqual(plan['comment'],
                         'Spaced update: Before update 2026-12-01 10:00, 5 packages')

    def test_parse_undo_plan_tolerates_missing_fields_and_junk(self):
        plan = spaced_update.parse_undo_plan(
            'UNDO_SNAPSHOT 2026-12-01_10-00-00\n'
            'UNDO_PACKAGES not-a-number\n'
            'hello world\n')
        self.assertEqual(plan['name'], '2026-12-01_10-00-00')
        self.assertNotIn('packages', plan)
        self.assertIsNone(spaced_update.parse_undo_plan(''))
        self.assertIsNone(spaced_update.parse_undo_plan(None))
        # A partial plan (no snapshot name) still parses; the GUI's dialog
        # treats a missing name as "nothing to undo".
        partial = spaced_update.parse_undo_plan('UNDO_DATE 2026-12-01 10:00\n')
        self.assertEqual(partial['date'], '2026-12-01')
        self.assertNotIn('name', partial)

    def test_confirm_text_names_the_date_and_the_package_count(self):
        text, kept = spaced_update.undo_confirm_text(
            {'date': '2026-12-01', 'packages': 5})
        self.assertIn('2026-12-01', text)
        self.assertIn('5 packages', text)
        self.assertIn('home folders', kept.lower())
        self.assertIn('unless you chose in timeshift', kept.lower())

    def test_confirm_text_warns_when_the_snapshot_holds_home_folders(self):
        # issue #520: the undo deletes newer personal files in that case.
        _, kept = spaced_update.undo_confirm_text({'date': '2026-12-01', 'home': 'yes'})
        self.assertIn('WARNING', kept)
        self.assertNotIn('not touched', kept)
        _, kept = spaced_update.undo_confirm_text({'date': '2026-12-01', 'home': 'no'})
        self.assertIn('are not touched', kept)

    def test_the_dialog_warns_that_the_pc_restarts_by_itself(self):
        # crhy/spaced#506: Timeshift ends the restore with `reboot -f`, but the
        # dialog promised a restart the user could choose, and work was lost.
        _, warning = spaced_update.undo_confirm_text({'date': '2026-12-01', 'packages': 5})
        self.assertIn('restarts by itself', warning)
        self.assertIn('Save your work', warning)
        self.assertNotIn('afterwards', warning)
        source = GUI.read_text(encoding='utf-8')
        dialog = source.split('def _show_undo_dialog', 1)[1].split('def _on_undo_response', 1)[0]
        self.assertIn('"Undo and restart"', dialog)
        running = source.split('def _on_undo_response', 1)[1].split('def _undo_apply_worker', 1)[0]
        self.assertIn('restarts by itself', running)

    def test_confirm_text_handles_one_package_and_no_count(self):
        one, _ = spaced_update.undo_confirm_text({'date': '2026-12-01', 'packages': 1})
        self.assertIn('1 package', one)
        self.assertNotIn('1 packages', one)
        none, _ = spaced_update.undo_confirm_text({'date': '2026-12-01'})
        self.assertIn('2026-12-01', none)
        self.assertIn('the packages of that update', none)


class PolkitScopeTests(unittest.TestCase):
    def test_the_policy_annotates_only_the_exec_path(self):
        # issue #449 item 2: the new modes must be authorized exactly like the
        # existing ones - no exec.args or exec.allow anywhere would broaden
        # the rule, so the policy needs no change for them.
        text = POLICY.read_text()
        self.assertIn('exec.path', text)
        self.assertNotIn('exec.args', text)
        self.assertNotIn('exec.allow', text)
        self.assertIn('/usr/lib/spaced-linux/spaced-update-helper', text)


if __name__ == '__main__':
    unittest.main()