"""Switching the touchpad off shows a message, like switching it on."""
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / 'packages/spaced-mate-default-settings/DEBIAN'
SYMBOLS = '/usr/share/xkeyboard-config-2/symbols/inet'
# From xkb-data 2.48-1: the later <I201> is the same key as <FK23>.
BROKEN = '''    key <FK22>   {      [ XF86TouchpadOn        ]       };
    key <FK23>   {      [ XF86TouchpadOff, XF86Assistant ], type[Group1] = "PC_SHIFT_SUPER_LEVEL2" };
// key <I200>   {       [ F22                            ]      }; // KEY_F22
   key <I201>   {       [ F23                            ]      }; // KEY_F23
   key <I202>   {       [ F24                            ]      }; // KEY_F24
   key <I212>   {       [ XF86WebCam                     ]      }; // KEY_CAMERA
'''


class TouchpadOffTests(unittest.TestCase):
    def test_the_package_repairs_the_key_once_and_again_on_its_trigger(self):
        self.assertIn(f'interest-noawait {SYMBOLS}\n', (PACKAGE / 'triggers').read_text())
        with tempfile.TemporaryDirectory() as temp:
            symbols = Path(temp, 'inet')
            symbols.write_text(BROKEN)
            script = (PACKAGE / 'postinst').read_text().replace(SYMBOLS, str(symbols))
            for _ in range(2):
                subprocess.run(['sh', '-c', script, 'postinst', 'triggered'], check=True, timeout=30)
                active = [line for line in symbols.read_text().splitlines() if not line.startswith('//')]
                self.assertEqual(re.findall(r'<(\w+)>', '\n'.join(active)), ['FK22', 'FK23', 'I212'])

    def test_the_message_has_a_picture_in_every_theme(self):
        # Every icon theme falls back to hicolor; none of them has this one.
        self.assertTrue((ROOT / 'overlays/usr/share/icons/hicolor/scalable/status/touchpad-disabled.svg').is_file())


if __name__ == '__main__':
    unittest.main()
