"""The volume icon must sit flush against the notification-area tray icon.

mate-panel reserves a 10 px drag handle on the left edge of every applet slot
that asks for one (`HANDLE_SIZE` in panel-applet-frame.c); the notification
area asks for one. The Spaced layouts therefore put the tray left of the
volume applet so the handle strip sits away from the volume icon. One test
checks that every layout file (Hyprland included) has that order; the probe
tests run scripts/vm/panel-tray-gap-probe.sh on a headless mate-panel with
spaced-win7 and spaced-hyprland and require GAP 0. The probe tests skip when
Xvfb or mate-panel is not installed, or when the probe cannot get a free X
display.
"""
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROBE = ROOT / 'scripts' / 'vm' / 'panel-tray-gap-probe.sh'
LAYOUTS = ROOT / 'overlays' / 'usr' / 'share' / 'mate-panel' / 'layouts'
TRAY_IID = 'NotificationAreaAppletFactory::NotificationArea'
VOLUME_IID = 'GvcAppletFactory::GvcApplet'


def layout_sections(path):
    sections = []
    current = None
    for line in path.read_text(encoding='utf-8').splitlines():
        line = line.strip()
        if not line:
            continue
        if line.startswith('[') and line.endswith(']'):
            current = {}
            sections.append(current)
        elif current is not None and '=' in line:
            key, _, value = line.partition('=')
            current[key.strip()] = value.strip()
    return sections


def tray_and_volume_positions(path):
    """(tray, volume) positions from a layout, matched by applet id so the
    section names do not matter."""
    positions = {}
    for section in layout_sections(path):
        if section.get('applet-iid') in (TRAY_IID, VOLUME_IID):
            positions[section['applet-iid']] = int(section['position'])
    return positions.get(TRAY_IID), positions.get(VOLUME_IID)


class LayoutTrayOrderTests(unittest.TestCase):
    def test_every_layout_puts_the_tray_left_of_the_volume(self):
        paths = sorted(LAYOUTS.glob('spaced-*.layout'))
        self.assertTrue(paths, 'no panel layouts found')
        self.assertIn(LAYOUTS / 'spaced-hyprland.layout', paths)
        for path in paths:
            with self.subTest(layout=path.name):
                tray, volume = tray_and_volume_positions(path)
                self.assertIsNotNone(tray, 'no notification-area applet')
                self.assertIsNotNone(volume, 'no volume applet')
                self.assertGreater(tray, volume)


@unittest.skipUnless(shutil.which('Xvfb') and shutil.which('mate-panel'),
                     'requires Xvfb and mate-panel')
class PanelTrayGapTests(unittest.TestCase):
    def probe(self, layout):
        result = subprocess.run(['bash', str(PROBE), layout],
                                capture_output=True, text=True, timeout=180)
        if result.returncode == 2:
            self.skipTest(result.stdout.strip() or 'probe cannot run')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('GAP 0', result.stdout)

    def test_volume_icon_flush_against_tray_on_win7(self):
        self.probe('spaced-win7')

    def test_volume_icon_flush_against_tray_on_hyprland(self):
        self.probe('spaced-hyprland')


if __name__ == '__main__':
    unittest.main()