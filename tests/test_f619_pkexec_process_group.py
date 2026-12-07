"""f619 (ROADMAP a01 row 4): a timed-out pkexec must kill the whole process group.

subprocess.run's timeout kills only the direct child, so the root helper pkexec
spawned survives as an orphan and keeps holding /run/lock/spaced-update.lock
(spaced-update-helper exits 75 with "Another Spaced Update transaction is
running" while the orphan finishes).
"""
from pathlib import Path
import importlib.util
import os
import subprocess
import sys
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
LIB = ROOT / 'overlays/usr/lib/spaced-linux'
sys.dont_write_bytecode = True

try:
    _spec = importlib.util.spec_from_file_location(
        'spaced_update_f619', LIB / 'spaced-update.py')
    spaced_update = importlib.util.module_from_spec(_spec)
    _spec.loader.exec_module(spaced_update)
except Exception:
    spaced_update = None

SPAWNS_CHILD = """#!/bin/bash
sleep 300 &
printf '%s' "$!" > "$CHILD_PID_FILE"
printf 'fake pkexec output\\n'
wait
"""

EXITS_ZERO = """#!/bin/bash
printf 'fake output\\n'
"""

EXITS_THREE = """#!/bin/bash
printf 'detail on stderr\\n' >&2
exit 3
"""

EXITS_FOUR_SILENT = """#!/bin/bash
exit 4
"""

FAKE_FLATPAK_SPAWN = """#!/bin/bash
printf '%s\\n' "$@" > "$FLATPAK_LOG"
while [[ "$1" == --* ]]; do shift; done
exec "$@"
"""


@unittest.skipIf(spaced_update is None, 'needs PyGObject/GTK')
class RunCaptureProcessGroupTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        state = Path(self.temp.name)
        bin_dir = state / 'bin'
        bin_dir.mkdir()
        scripts = {
            'fake-pkexec': SPAWNS_CHILD,
            'fake-ok': EXITS_ZERO,
            'fake-fail': EXITS_THREE,
            'fake-silent': EXITS_FOUR_SILENT,
            'flatpak-spawn': FAKE_FLATPAK_SPAWN,
        }
        for name, text in scripts.items():
            script = bin_dir / name
            script.write_text(text)
            script.chmod(0o755)
        self.spawner = str(bin_dir / 'fake-pkexec')
        self.ok_script = str(bin_dir / 'fake-ok')
        self.fail_script = str(bin_dir / 'fake-fail')
        self.silent_script = str(bin_dir / 'fake-silent')
        self.pid_file = state / 'child.pid'
        self.flatpak_log = state / 'flatpak.log'
        saved = {key: os.environ.get(key)
                 for key in ('PATH', 'CHILD_PID_FILE', 'FLATPAK_LOG', 'FLATPAK_ID')}

        def restore():
            for key, value in saved.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value

        self.addCleanup(restore)
        os.environ['PATH'] = str(bin_dir) + os.pathsep + os.environ['PATH']
        os.environ['CHILD_PID_FILE'] = str(self.pid_file)
        os.environ['FLATPAK_LOG'] = str(self.flatpak_log)

    def wait_for_child_death(self, pid):
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                return True
            time.sleep(0.2)
        return False

    def test_timeout_kills_the_whole_process_group(self):
        with self.assertRaises(subprocess.TimeoutExpired):
            spaced_update.run_capture([self.spawner, 'anything'], timeout=2)
        child = int(self.pid_file.read_text())
        self.assertTrue(
            self.wait_for_child_death(child),
            f'child {child} survived the pkexec timeout and keeps holding the lock')

    def test_success_path_returns_stdout_unchanged(self):
        self.assertEqual(spaced_update.run_capture([self.ok_script]), 'fake output\n')

    def test_nonzero_exit_raises_runtime_error_with_stderr_detail(self):
        with self.assertRaises(RuntimeError) as caught:
            spaced_update.run_capture([self.fail_script])
        self.assertEqual(str(caught.exception), 'detail on stderr')
        with self.assertRaises(RuntimeError) as caught:
            spaced_update.run_capture([self.silent_script])
        self.assertIn('exited with status 4', str(caught.exception))

    def test_flatpak_spawn_wrap_still_applies_and_the_group_still_dies(self):
        os.environ['FLATPAK_ID'] = 'org.spaced.Linux'
        with self.assertRaises(subprocess.TimeoutExpired):
            spaced_update.run_capture([self.spawner, 'anything'], timeout=2)
        logged = self.flatpak_log.read_text().splitlines()
        self.assertEqual(logged[:3], ['--host', '--env=LC_ALL=C', self.spawner])
        self.assertEqual(logged[3], 'anything')
        child = int(self.pid_file.read_text())
        self.assertTrue(
            self.wait_for_child_death(child),
            f'child {child} survived the flatpak-spawned pkexec timeout')


if __name__ == '__main__':
    unittest.main()