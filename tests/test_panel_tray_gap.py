"""The volume icon must sit flush against the notification-area tray icon.

mate-panel reserves a 10 px drag handle on the left edge of every applet slot
that asks for one (`HANDLE_SIZE` in panel-applet-frame.c); the notification
area asks for one. The Spaced layouts therefore put the tray left of the
volume applet so the handle strip sits away from the volume icon. This test
runs scripts/vm/panel-tray-gap-probe.sh on a headless mate-panel with the
spaced-win7 layout and requires GAP 0. It skips when Xvfb or mate-panel is
not installed, or when the probe cannot get a free X display.
"""
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROBE = ROOT / 'scripts' / 'vm' / 'panel-tray-gap-probe.sh'


@unittest.skipUnless(shutil.which('Xvfb') and shutil.which('mate-panel'),
                     'requires Xvfb and mate-panel')
class PanelTrayGapTests(unittest.TestCase):
    def test_volume_icon_flush_against_tray_on_win7(self):
        result = subprocess.run(['bash', str(PROBE), 'spaced-win7'],
                                capture_output=True, text=True, timeout=180)
        if result.returncode == 2:
            self.skipTest(result.stdout.strip() or 'probe cannot run')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('GAP 0', result.stdout)


if __name__ == '__main__':
    unittest.main()