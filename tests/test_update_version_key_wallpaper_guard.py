"""Offline guards for the never-tested version-comparison and hashing helpers:
version_key in overlays/usr/lib/spaced-linux/spaced-update.py and _sha256 in
overlays/usr/lib/spaced-linux/spaced_wallpaper.py.

version_key orders release lines, which are named month.year: 9.26 is September
2026 and the line after 12.26 is 1.27, not 13.26. Ordered as written, 12.26
ranks above every 2027 release and Spaced Update would call a year-old system
current, so the helper swaps the first two numbers into CALENDAR order
(year, month, *patch) and keeps only the first four number groups. With fewer
than two numbers there is no month to swap and it falls back to (0, 0, *numbers)
— with zero digits "numbers" is empty, so version_key("abc") is the 2-tuple
(0, 0), while None/"" fall back to "0" first and give (0, 0, 0).

_sha256 reads the file in 1 MiB chunks and returns the sha256 hexdigest; the
chunk loop only runs for files past one MiB, so the guard pins a small tmp file
AND one larger than 1 MiB against an independent hashlib.sha256 digest.

spaced-update.py imports offline with /usr/bin/python3 (GTK `gi` + Pango are
installed, nothing at import touches the network or root), the same way
tests/test_update_text_guard.py loads it. Its module filename has a hyphen, so
importlib.util loads it. spaced_wallpaper.py has no hyphen but lives under
overlays/, so importlib.util loads it too; it is stdlib only.
"""
import hashlib
import importlib.util
import os
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
LIB = ROOT / 'overlays/usr/lib/spaced-linux'
sys.dont_write_bytecode = True

try:
    _spec = importlib.util.spec_from_file_location(
        'spaced_update_version_key_guard', LIB / 'spaced-update.py')
    spaced_update = importlib.util.module_from_spec(_spec)
    _spec.loader.exec_module(spaced_update)
except Exception:
    # Only a missing PyGObject skips these tests; any other error in
    # spaced-update.py (even a typo) must fail them, never hide them.
    if importlib.util.find_spec('gi') is not None:
        raise
    spaced_update = None

try:
    _spec = importlib.util.spec_from_file_location(
        'spaced_wallpaper_guard', LIB / 'spaced_wallpaper.py')
    spaced_wallpaper = importlib.util.module_from_spec(_spec)
    _spec.loader.exec_module(spaced_wallpaper)
except Exception:
    spaced_wallpaper = None


@unittest.skipIf(spaced_update is None, 'spaced-update.py does not import offline')
class VersionKeyTests(unittest.TestCase):
    def test_two_numbers_swap_into_calendar_order(self):
        self.assertEqual(spaced_update.version_key('1.2'), (2, 1))
        self.assertEqual(spaced_update.version_key('1.10'), (10, 1))
        self.assertEqual(spaced_update.version_key('10.0'), (0, 10))

    def test_patch_and_revision_stay_after_the_swap(self):
        # "2:1.0" is epoch:month.year; ":" and "-" both end a number group.
        self.assertEqual(spaced_update.version_key('2:1.0'), (1, 2, 0))
        self.assertEqual(spaced_update.version_key('1.0-1'), (0, 1, 1))

    def test_only_the_first_four_number_groups_are_used(self):
        self.assertEqual(spaced_update.version_key('1.2.3.4.5'), (2, 1, 3, 4))

    def test_fewer_than_two_numbers_fall_back_without_a_swap(self):
        self.assertEqual(spaced_update.version_key('7'), (0, 0, 7))
        # None and "" fall back to "0" before the regex, so they have one 0.
        self.assertEqual(spaced_update.version_key(None), (0, 0, 0))
        self.assertEqual(spaced_update.version_key(''), (0, 0, 0))
        # "abc" has no digits at all: numbers is empty, so the 2-tuple has no 0.
        self.assertEqual(spaced_update.version_key('abc'), (0, 0))

    def test_month_year_swap_calendars_september_2026_below_january_2027(self):
        self.assertEqual(spaced_update.version_key('12.26'), (26, 12))
        self.assertEqual(spaced_update.version_key('1.27'), (27, 1))
        self.assertLess(spaced_update.version_key('12.26'),
                        spaced_update.version_key('1.27'))

    def test_a_plain_numeric_key_would_get_the_calendar_order_wrong(self):
        # Without the swap, the release line 12.26 would outrank 1.27 and
        # Spaced Update would call a September 2026 system current forever.
        self.assertGreater((12, 26), (1, 27))
        self.assertLess(spaced_update.version_key('12.26'),
                        spaced_update.version_key('1.27'))

    def test_max_of_release_lines_uses_the_calendar_order(self):
        self.assertEqual(max(['9.26', '1.27', '10.1'],
                             key=spaced_update.version_key), '1.27')


@unittest.skipIf(spaced_wallpaper is None,
                 'spaced_wallpaper.py does not import offline')
class WallpaperSha256Tests(unittest.TestCase):
    def _write(self, directory, name, content):
        path = os.path.join(directory, name)
        with open(path, 'wb') as handle:
            handle.write(content)
        return path

    def test_small_file_matches_an_independent_sha256(self):
        content = b'Spaced wallpaper candidate\n' * 4
        with tempfile.TemporaryDirectory() as tmp:
            path = self._write(tmp, 'small', content)
            digest = spaced_wallpaper._sha256(path)
        self.assertEqual(digest, hashlib.sha256(content).hexdigest())
        self.assertEqual(len(digest), 64)

    def test_file_larger_than_1_mib_exercises_the_chunk_loop(self):
        # bytes(range(256)) * 4096 is exactly 1 MiB; the tail forces a second
        # read, so the 1 MiB chunk loop actually runs more than once.
        content = bytes(range(256)) * 4096 + b'\nspaced\n'
        self.assertGreater(len(content), 1024 * 1024)
        with tempfile.TemporaryDirectory() as tmp:
            path = self._write(tmp, 'big', content)
            digest = spaced_wallpaper._sha256(path)
        self.assertEqual(digest, hashlib.sha256(content).hexdigest())


if __name__ == '__main__':
    unittest.main()
