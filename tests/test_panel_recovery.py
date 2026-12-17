"""Regression tests for actual settings loss, interruption and legacy stashes."""
import importlib.util
import json
import os
from pathlib import Path
import signal
import subprocess
import tempfile
import sys
import time
import unittest
from unittest import mock

# The recovery module is loaded with importlib; dont_write_bytecode keeps
# overlays free of __pycache__ pollution, which check.sh rejects as bytecode
# leaking into the image.
sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / 'overlays/usr/lib/spaced-linux/spaced_panel_recovery.py'
SETTINGS = "[/]\napplet-iid='WnckletFactory::WindowListApplet'\nposition=20\n\n[prefs]\ngroup-windows='auto'\n"


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        spec = importlib.util.spec_from_file_location('panel_recovery_test', MODULE)
        self.m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.m)
        self.m.STATE = self.root / 'pending'
        self.m.STASH = self.root / 'stash'
        self.m.LOCK = self.root / 'run/lock'
        self.ids = ['brisk-menu', 'window-list', 'show-desktop']
        self.keys = SETTINGS
        self.fail_load = False
        self.fail_set = False
        self.loads = []
        for name, side in [('objects', lambda: self.ids[:]),
                           ('set_objects', self.set_ids), ('run', self.fake_run)]:
            patch = mock.patch.object(self.m, name, side_effect=side)
            patch.start()
            self.addCleanup(patch.stop)
        self.sleep = mock.patch.object(self.m.time, 'sleep').start()
        self.addCleanup(mock.patch.stopall)

    def set_ids(self, ids):
        if self.fail_set:
            raise OSError('list write failed')
        if 'window-list' not in ids:
            self.keys = ''  # emulate MATE deleting the object subtree
        self.ids = ids

    def fake_run(self, args, **kwargs):
        if args[:2] == ['dconf', 'dump']:
            return subprocess.CompletedProcess(args, 0, stdout=self.keys)
        if args[:2] == ['dconf', 'load']:
            if self.fail_load:
                raise subprocess.CalledProcessError(1, args)
            self.keys = kwargs['input']
            self.loads.append(self.keys)
        return subprocess.CompletedProcess(args, 0, stdout='')

    def test_sigterm_during_removal_restores_complete_subtree(self):
        self.sleep.side_effect = [SystemExit(143), None]
        with self.assertRaises(SystemExit):
            self.m.reload_object('window-list', {'position': '21'})
        self.assertIn('window-list', self.ids)
        self.assertIn('[prefs]\ngroup-windows', self.keys)
        self.assertIn('position=21', self.keys)
        self.assertEqual(self.m.pending_markers(), [])

    def test_failed_load_keeps_settings_until_successful_recovery(self):
        self.fail_load = True
        self.assertFalse(self.m.reload_object('window-list'))
        self.assertNotIn('window-list', self.ids)
        record = json.loads((self.m.STATE / 'window-list').read_text())
        self.assertEqual(record['settings'], SETTINGS)
        self.fail_load = False
        self.ids.append('user-launcher')
        self.m.recover_pending()
        self.assertEqual(self.keys, SETTINGS)
        self.assertEqual(self.ids, ['brisk-menu', 'window-list', 'show-desktop', 'user-launcher'])
        self.assertEqual(self.m.pending_markers(), [])

    def test_keys_recovered_even_if_id_was_already_readded(self):
        self.m.mark_pending('window-list', self.ids, SETTINGS)
        self.keys = ''
        self.m.recover_pending()
        self.assertEqual(self.keys, SETTINGS)
        self.assertEqual(self.m.pending_markers(), [])

    def test_journal_failure_never_removes_applet(self):
        self.m.STATE.write_text('not a directory')
        self.assertFalse(self.m.reload_object('window-list'))
        self.assertIn('window-list', self.ids)
        self.assertEqual(self.keys, SETTINGS)
        self.assertEqual(self.loads, [])

    def test_failed_list_read_does_not_replace_user_panel(self):
        self.m.objects.side_effect = OSError('dconf unavailable')
        self.assertFalse(self.m.reload_object('window-list'))
        self.m.set_objects.assert_not_called()

    def test_invalid_dump_never_removes_applet(self):
        self.keys = '[prefs]\nsize=20\n'
        self.assertFalse(self.m.reload_object('window-list'))
        self.m.set_objects.assert_not_called()

    def test_corrupt_and_legacy_journals_do_not_invent_broken_applets(self):
        self.m.STATE.mkdir()
        marker = self.m.STATE / 'window-list'
        self.ids.remove('window-list')
        self.keys = ''
        for record in ('[truncated', "['window-list']", '{"version":1,"objects":null}'):
            marker.write_text(record)
            self.m.recover_pending()
            self.assertNotIn('window-list', self.ids)
            self.assertTrue(marker.exists())

    def test_existing_journal_is_never_overwritten(self):
        self.m.mark_pending('window-list', self.ids, SETTINGS)
        self.keys = SETTINGS.replace('position=20', 'position=99')
        self.assertFalse(self.m.reload_object('window-list'))
        self.assertEqual(json.loads((self.m.STATE / 'window-list').read_text())['settings'], SETTINGS)
        self.m.set_objects.assert_not_called()

    def test_stash_migration_restores_tasks_once_and_preserves_preferences(self):
        self.m.STASH.mkdir()
        stash = self.m.STASH / 'window-list.ini'
        stash.write_text(SETTINGS)
        self.ids.remove('window-list')
        self.keys = ''
        self.m.restore_stashed_applets()
        self.assertIn('window-list', self.ids)
        self.assertEqual(self.keys, SETTINGS)
        self.assertFalse(stash.exists())
        self.m.restore_stashed_applets()
        self.assertEqual(len(self.loads), 1)

    def test_failed_stash_load_keeps_both_backup_and_journal(self):
        self.m.STASH.mkdir()
        stash = self.m.STASH / 'window-list.ini'
        stash.write_text(SETTINGS)
        self.ids.remove('window-list')
        self.fail_load = True
        self.m.restore_stashed_applets()
        self.assertTrue(stash.exists())
        self.assertTrue((self.m.STATE / 'window-list').exists())
        self.fail_load = False
        self.m.recover_pending()
        self.m.restore_stashed_applets()
        self.assertFalse(stash.exists())
        self.assertEqual(self.keys, SETTINGS)

    def test_stale_stash_does_not_overwrite_present_custom_applet(self):
        self.m.STASH.mkdir()
        (self.m.STASH / 'window-list.ini').write_text(SETTINGS)
        self.keys = SETTINGS.replace('position=20', 'position=50')
        self.m.restore_stashed_applets()
        self.assertIn('position=50', self.keys)
        self.assertEqual(self.loads, [])

    def test_lock_open_failure_does_not_enter_critical_section(self):
        self.m.LOCK.parent.mkdir()
        self.m.LOCK.mkdir()
        with self.assertRaises(OSError):
            with self.m.panel_lock():
                self.fail('ran without a lock')


class ProcessInterruptionTests(unittest.TestCase):
    def test_real_termination_and_kill_recover_deleted_settings(self):
        child = r"""
import importlib.util, json, pathlib, signal, sys, time
spec = importlib.util.spec_from_file_location('recovery', sys.argv[1])
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
root = pathlib.Path(sys.argv[2])
m.STATE = root / 'pending'
m.LOCK = root / 'lock'
m.objects = lambda: json.loads((root / 'ids').read_text())
def set_ids(ids):
    (root / 'ids').write_text(json.dumps(ids))
    if 'window-list' not in ids:
        (root / 'keys').write_text('')
        (root / 'removed').touch()
m.set_objects = set_ids
def run(args, **kwargs):
    if args[0] == 'dconf':
        if args[1] == 'load':
            (root / 'keys').write_text(kwargs['input'])
        class Result:
            stdout = (root / 'keys').read_text()
        return Result()
m.run = run
def terminate(signum, frame):
    raise SystemExit(128 + signum)
signal.signal(signal.SIGTERM, terminate)
with m.panel_lock():
    if sys.argv[3] == 'recover':
        m.recover_pending()
    else:
        m.reload_object('window-list')
"""
        for sig in (signal.SIGTERM, signal.SIGKILL):
            with self.subTest(signal=sig), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                (root / 'ids').write_text(json.dumps(['window-list', 'show-desktop']))
                (root / 'keys').write_text(SETTINGS)
                args = [sys.executable, '-B', '-c', child, str(MODULE), directory]
                process = subprocess.Popen(args + ['reload'])
                try:
                    deadline = time.monotonic() + 5
                    while not (root / 'removed').exists():
                        self.assertIsNone(process.poll())
                        self.assertLess(time.monotonic(), deadline)
                        time.sleep(.01)
                    process.send_signal(sig)
                    process.wait(timeout=5)
                    if sig == signal.SIGKILL:
                        self.assertEqual((root / 'keys').read_text(), '')
                        self.assertTrue((root / 'pending/window-list').exists())
                        subprocess.run(args + ['recover'], check=True, timeout=5)
                    self.assertEqual((root / 'keys').read_text(), SETTINGS)
                    self.assertEqual(json.loads((root / 'ids').read_text()),
                                     ['window-list', 'show-desktop'])
                    self.assertFalse((root / 'pending/window-list').exists())
                finally:
                    if process.poll() is None:
                        process.kill()
                        process.wait()


if __name__ == '__main__':
    unittest.main()
