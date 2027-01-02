"""Issue #698: a dock started before the window manager ended up under the glass panel, with dim icons."""
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / 'overlays/usr/lib/spaced-linux/spaced-dock-supervise'


class DockWaits(unittest.TestCase):
    def test_the_dock_starts_after_the_window_manager(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            stubs = {
                # No window manager for the first two questions, in both wordings of xprop.
                'xprop': 'echo asked >> "$LOG"; case $(grep -c asked "$LOG") in\n'
                         '1) echo "_NET_SUPPORTING_WM_CHECK:  no such atom on any window." ;;\n'
                         '2) echo "_NET_SUPPORTING_WM_CHECK:  not found." ;;\n'
                         '*) echo "_NET_SUPPORTING_WM_CHECK(WINDOW): window id # 0x200001" ;; esac',
                'cairo-dock': 'echo dock >> "$LOG"; : > "$WANTED"',
                'gsettings': ':', 'xrdb': ':', 'logger': ':'}
            for name, body in stubs.items():
                stub = home / name
                stub.write_text('#!/bin/sh\n' + body + '\n')
                stub.chmod(0o755)
            wanted = home / 'wanted'
            wanted.write_text(f'{home}/cairo-dock-test\n')
            env = {**os.environ, 'PATH': f'{home}:{os.environ["PATH"]}', 'LOG': str(home / 'order'), 'WANTED': str(wanted)}
            subprocess.run(['sh', str(SCRIPT), str(wanted), str(home / 'log')], env=env, check=True, timeout=30)
            self.assertEqual((home / 'order').read_text().split(), ['asked'] * 3 + ['dock'])


if __name__ == '__main__':
    unittest.main()
