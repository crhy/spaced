"""Offline guards for the never-tested cleanup-plan parser
_parse_cleanup_plan in overlays/usr/lib/spaced-linux/spaced-update.py.

The Cleanup dialog (issue #217) splits the helper's `cleanup-plan` output into
removable packages, blocked packages and freed cache bytes, and the parser was
never tested. Line parsing is `line.split(None, 2)`: a `REMOVE` or `BLOCKED`
line needs exactly three fields and becomes a (field, description_rest) tuple,
with the maxsplit keeping the third and later words in one description string;
only a line with exactly two fields whose first token is exactly
`AUTOCLEAN_BYTES` sets the cache bytes, a bad integer becomes 0 and a later
valid line overwrites it. Anything else is ignored, and None/"" both yield
([], [], 0).

spaced-update.py imports offline with /usr/bin/python3 (GTK `gi` + Pango are
installed, nothing at import touches the network or root), the same way
tests/test_update_text_guard.py loads it. Its module filename has a hyphen, so
importlib.util loads it from an absolute path.
"""
from pathlib import Path
import importlib.util
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
LIB = ROOT / 'overlays/usr/lib/spaced-linux'
sys.dont_write_bytecode = True

try:
    _spec = importlib.util.spec_from_file_location(
        'spaced_update_cleanup_plan_guard', LIB / 'spaced-update.py')
    spaced_update = importlib.util.module_from_spec(_spec)
    _spec.loader.exec_module(spaced_update)
except Exception:
    # Only a missing PyGObject skips these tests; any other error in
    # spaced-update.py (even a typo) must fail them, never hide them.
    if importlib.util.find_spec('gi') is not None:
        raise
    spaced_update = None


@unittest.skipIf(spaced_update is None, 'spaced-update.py does not import offline')
class CleanupPlanParserTests(unittest.TestCase):
    def parse(self, output):
        return spaced_update.App._parse_cleanup_plan(output)

    def test_none_and_empty_output_parse_to_nothing(self):
        self.assertEqual(self.parse(None), ([], [], 0))
        self.assertEqual(self.parse(''), ([], [], 0))

    def test_removes_blocked_and_cache_bytes_come_through(self):
        self.assertEqual(
            self.parse('REMOVE app/foo old stuff\n'
                       "BLOCKED app/bar can't remove\n"
                       'AUTOCLEAN_BYTES 12\n'
                       'AUTOCLEAN_BYTES x\n'
                       'AUTOCLEAN_BYTES 20\n'),
            ([('app/foo', 'old stuff')], [('app/bar', "can't remove")], 20))

    def test_bad_cache_bytes_become_zero_and_a_later_valid_line_overwrites(self):
        self.assertEqual(self.parse('AUTOCLEAN_BYTES x\n'), ([], [], 0))
        self.assertEqual(self.parse('AUTOCLEAN_BYTES x\nAUTOCLEAN_BYTES 7\n'),
                         ([], [], 7))

    def test_split_none_2_keeps_the_third_and_later_words_in_the_description(self):
        self.assertEqual(self.parse('REMOVE a b c'), ([('a', 'b c')], [], 0))
        self.assertEqual(self.parse('BLOCKED a b c'), ([], [('a', 'b c')], 0))

    def test_unknown_and_malformed_lines_are_ignored(self):
        # A trailing description on AUTOCLEAN_BYTES is not a cache-bytes line,
        # and REMOVE/BLOCKED lines need exactly three fields.
        self.assertEqual(self.parse('AUTOCLEAN_BYTES 1 2\n'
                                    'hello world\n'
                                    'REMOVE onlyone\n'
                                    'BLOCKED onlyone\n'
                                    'AUTOCLEAN_BYTES\n'
                                    '\n'),
                         ([], [], 0))


if __name__ == '__main__':
    unittest.main()
