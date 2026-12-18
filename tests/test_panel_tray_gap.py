"""The end group must read [Notification Area] [Volume] [Clock] [Show
Desktop] with no empty strip between any two icons (#472).

mate-panel reserves a 10 px drag handle on the left edge of every applet slot
that asks for one (`HANDLE_SIZE` in panel-applet-frame.c); the notification
area asks for one. With the tray between two icons the handle strip stays
visible between them - the gap rhY kept seeing on 12.26.1 even after the tray
moved left of the volume. The Spaced layouts therefore make the tray the
outermost end applet, so the handle strip faces the empty middle of the panel
and every neighbouring pair of icons sits flush. One test checks that every
layout file (Hyprland included) has that order; the probe tests run
scripts/vm/panel-tray-gap-probe.sh on a headless mate-panel with spaced-win7
and spaced-hyprland and require GAP 0 and GAP_END 0. The probe tests skip
when Xvfb, mate-panel or pulseaudio is not installed, when the probe's private
PulseAudio does not come up, or when the probe can't get a free X display.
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
CLOCK_IID = 'ClockAppletFactory::ClockApplet'
END_IIDS = (TRAY_IID, VOLUME_IID, CLOCK_IID)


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


def end_group_positions(path):
    """(tray, volume, clock, clock_rel) from a layout, matched by applet id
    so the section names do not matter."""
    positions = {}
    rels = {}
    for section in layout_sections(path):
        if section.get('applet-iid') in END_IIDS:
            positions[section['applet-iid']] = int(section['position'])
            rels[section['applet-iid']] = section.get('relative-to-edge', 'start')
    return (positions.get(TRAY_IID), positions.get(VOLUME_IID),
            positions.get(CLOCK_IID), rels.get(CLOCK_IID))


class LayoutTrayOrderTests(unittest.TestCase):
    def test_every_layout_reads_tray_volume_clock_show_desktop(self):
        paths = sorted(LAYOUTS.glob('spaced-*.layout'))
        self.assertTrue(paths, 'no panel layouts found')
        self.assertIn(LAYOUTS / 'spaced-hyprland.layout', paths)
        for path in paths:
            with self.subTest(layout=path.name):
                tray, volume, clock, clock_rel = end_group_positions(path)
                self.assertIsNotNone(tray, 'no notification-area applet')
                self.assertIsNotNone(volume, 'no volume applet')
                self.assertGreater(tray, volume,
                                   'the tray must be the outermost end applet')
                if clock_rel == 'end':
                    self.assertIsNotNone(clock, 'no clock applet')
                    self.assertGreater(volume, clock,
                                       'the clock must sit right of the volume')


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
        self.assertIn('GAP_END 0', result.stdout)

    def test_volume_icon_flush_against_tray_on_win7(self):
        self.probe('spaced-win7')

    def test_volume_icon_flush_against_tray_on_hyprland(self):
        self.probe('spaced-hyprland')


if __name__ == '__main__':
    unittest.main()