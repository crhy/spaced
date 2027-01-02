"""Issue #703: the old login's dock supervisor ran the new login's dock, on a message bus that was gone."""
import os
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / 'overlays/usr/lib/spaced-linux/spaced-dock-supervise'


class DockEndsWithSession(unittest.TestCase):
    def runs(self, dock):
        """Number of dock starts when the dock does DOCK; $SESSION is the process of the login session."""
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            session = subprocess.Popen(['sleep', '60'])
            self.addCleanup(session.kill)
            threading.Thread(target=session.wait, daemon=True).start()  # no zombie: it must be gone
            stubs = {'cairo-dock': 'echo run >> "$RUNS"\n' + dock,
                     'xprop': ':', 'gsettings': ':', 'xrdb': ':', 'logger': ':'}
            for name, body in stubs.items():
                stub = home / name
                stub.write_text('#!/bin/sh\n' + body + '\n')
                stub.chmod(0o755)
            wanted = home / 'wanted'
            wanted.write_text(f'{home}/cairo-dock-test\n')
            ice = f'/tmp/.ICE-unix/{session.pid}'
            env = {**os.environ, 'PATH': f'{home}:{os.environ["PATH"]}', 'RUNS': str(home / 'runs'),
                   'WANTED': str(wanted), 'SESSION': str(session.pid),
                   'SESSION_MANAGER': f'local/host:@{ice},unix/host:{ice}'}
            subprocess.run(['sh', str(SCRIPT), str(wanted), str(home / 'log')], env=env, check=True, timeout=40)
            return len((home / 'runs').read_text().split())

    def test_no_dock_is_started_after_the_session_ended(self):
        self.assertEqual(self.runs('kill "$SESSION"; sleep 0.5'), 1)

    def test_the_dock_is_restarted_while_the_session_runs(self):
        self.assertEqual(self.runs('[ "$(grep -c run "$RUNS")" -lt 2 ] || : > "$WANTED"'), 2)


if __name__ == '__main__':
    unittest.main()
