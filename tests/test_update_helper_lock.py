"""crhy/spaced#454: the Spaced Update transaction lock can never outlive the
helper run that took it, and no root helper run is ever timed out by the GUI.

The helper holds the lock through flock(1) --close, which runs the helper as
its child: no descriptor of the lock reaches the helper or anything it starts
(apt, dpkg, Timeshift, a service a maintainer script launches), so a stray
process cannot keep it, and the kernel releases it however the run ends.
SPACED_UPDATE_TEST=1 + SPACED_UPDATE_TEST_LOCK point the lock at a scratch
file; nothing here needs root, pkexec or the real /run/lock.
"""
import ast
import fcntl
import os
import subprocess
import tempfile
import textwrap
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HELPER = ROOT / 'overlays/usr/lib/spaced-linux/spaced-update-helper'
GUI = ROOT / 'overlays/usr/lib/spaced-linux/spaced-update.py'
BUSY = 'Another Spaced Update transaction is running. Wait for it to finish and retry.'
FORGED = 'The Spaced Update transaction lock is not held; refusing.'


class HelperLockTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.lock = self.dir / 'spaced-update.lock'
        self.record = self.dir / 'record.txt'
        payload = self.dir / 'payload'
        payload.write_text('#!/bin/sh\nexit 0\n')
        payload.chmod(0o755)
        fakebin = self.dir / 'bin'
        fakebin.mkdir()
        # ensure_session_guard is the first thing the locked helper runs and it
        # calls stat on the payload: the fake stat records what the helper (its
        # parent) and a process it starts (itself) hold, then stops the run.
        stat = fakebin / 'stat'
        stat.write_text(textwrap.dedent(f'''\
            #!/bin/bash
            {{
              for fd in /proc/$$/fd/* /proc/$PPID/fd/*; do readlink "$fd"; done
              if flock --nonblock --close "{self.lock}" true; then echo held=no; else echo held=yes; fi
            }} > "{self.record}" 2>/dev/null
            exit 3
            '''))
        stat.chmod(0o755)
        self.env = {**os.environ, 'SPACED_UPDATE_TEST': '1',
                    'SPACED_UPDATE_TEST_LOCK': str(self.lock),
                    # The helper validates the installed APT transaction guard
                    # before anything else; point it at the repository copy so
                    # the test stays hermetic on a host without it installed.
                    'SPACED_UPDATE_TEST_GUARD':
                        str(ROOT / 'overlays/usr/lib/spaced-linux/spaced-update-apt-guard'),
                    'SPACED_UPDATE_TEST_SESSION_PAYLOAD': str(payload),
                    'SPACED_UPDATE_TEST_SESSION_POLICY': str(self.dir / 'policy-rc.d'),
                    'PATH': f'{fakebin}:{os.environ["PATH"]}'}
        self.env.pop('SPACED_UPDATE_LOCK_HELD', None)

    def tearDown(self):
        self.tmp.cleanup()

    def run_helper(self, *args, env=None):
        return subprocess.run(['bash', str(HELPER), *args], capture_output=True, text=True,
                              env=env or self.env, timeout=60, check=False)

    def test_busy_lock_reports_and_exits_75(self):
        with open(self.lock, 'w') as held:
            fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
            result = self.run_helper('cleanup-apply')
        self.assertEqual(75, result.returncode, result.stdout + result.stderr)
        self.assertIn(BUSY, result.stdout)
        self.assertFalse(self.record.exists(), 'the helper ran although the lock was busy')

    def test_lock_is_held_during_the_run_but_never_inherited(self):
        self.run_helper('cleanup-apply')
        record = self.record.read_text()
        self.assertIn('held=yes', record)
        self.assertNotIn(str(self.lock), record,
                         'the helper or a process it started holds a descriptor of the lock')

    def test_lock_is_released_when_the_run_ends(self):
        self.run_helper('cleanup-apply')
        with open(self.lock, 'w') as again:
            fcntl.flock(again, fcntl.LOCK_EX | fcntl.LOCK_NB)  # raises if still held

    def _start_lingering_process(self, kill_helper):
        # A process the helper starts that outlives it (a daemon a maintainer
        # script launched): it keeps running after the helper is gone.
        pidfile = self.dir / 'linger.pid'
        stat = self.dir / 'bin' / 'stat'
        stat.write_text('#!/bin/bash\n'
                        f'setsid sleep 30 >/dev/null 2>&1 </dev/null & echo $! > "{pidfile}"\n'
                        + ('kill -KILL $PPID\n' if kill_helper else '') + 'exit 3\n')
        self.run_helper('cleanup-apply')
        pid = int(pidfile.read_text())
        self.addCleanup(lambda: subprocess.run(['kill', str(pid)], check=False))
        os.kill(pid, 0)  # still running
        return pid

    def test_a_process_the_helper_started_cannot_keep_the_lock(self):
        self._start_lingering_process(kill_helper=False)
        with open(self.lock, 'w') as again:
            fcntl.flock(again, fcntl.LOCK_EX | fcntl.LOCK_NB)  # raises if still held

    def test_lock_is_released_when_the_helper_is_killed(self):
        self._start_lingering_process(kill_helper=True)
        with open(self.lock, 'w') as again:
            fcntl.flock(again, fcntl.LOCK_EX | fcntl.LOCK_NB)

    def test_forged_marker_does_not_skip_the_lock(self):
        result = self.run_helper('cleanup-apply', env={**self.env, 'SPACED_UPDATE_LOCK_HELD': '1'})
        self.assertEqual(75, result.returncode)
        self.assertIn(FORGED, result.stdout)
        self.assertFalse(self.record.exists())

    def test_no_restore_point_choice_survives_the_relock(self):
        text = HELPER.read_text()
        self.assertIn('(( NO_RESTORE_POINT )) && RELOCK_ARGS+=(--no-restore-point)', text)


class GuiNeverTimesOutRootHelpersTests(unittest.TestCase):
    """f620/#454: a timeout on pkexec can only orphan the root helper."""

    def test_no_root_helper_call_has_a_timeout(self):
        tree = ast.parse(GUI.read_text())
        offenders = []
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            source = ast.unparse(node)
            if not any(word in source for word in ('pkexec', 'plan_command(', 'HELPER')):
                continue
            for keyword in node.keywords:
                if keyword.arg == 'timeout' and not (
                        isinstance(keyword.value, ast.Constant) and keyword.value.value is None):
                    offenders.append(f'line {node.lineno}: {source[:100]}')
        self.assertEqual([], offenders)


if __name__ == '__main__':
    unittest.main()
