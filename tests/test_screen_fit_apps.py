#!/usr/bin/python3
"""Every window opener under overlays/ and packages/ must be named in
config/gui-apps.txt (a tested row or the commented not-tested section), so a
new app cannot be forgotten (task rel3b step 5)."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PATTERN = re.compile(
    r'zenity|Gtk\.Window|Gtk\.Dialog|Gtk\.ApplicationWindow|yad|xmessage')


def window_openers():
    for base in ('overlays', 'packages'):
        for path in sorted((ROOT / base).rglob('*')):
            if not path.is_file():
                continue
            data = path.read_bytes()
            if b'\0' in data:
                continue  # binary file, not a script
            try:
                text = data.decode('utf-8')
            except UnicodeDecodeError:
                continue
            if PATTERN.search(text):
                yield path


class TestScreenFitAppList(unittest.TestCase):
    def test_every_window_opener_is_listed(self):
        listed = (ROOT / 'config/gui-apps.txt').read_text()
        missing = []
        for path in window_openers():
            rel = path.relative_to(ROOT).as_posix()
            if rel not in listed:
                missing.append(rel)
        self.assertEqual([], missing,
                         'window openers not named in config/gui-apps.txt')


if __name__ == '__main__':
    unittest.main()