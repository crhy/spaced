"""Offline guards for the never-tested status and changelog helpers of
overlays/usr/lib/spaced-linux/spaced-update.py: check_status and changelog_section.

check_status turns a subprocess exit code into the right control flow: a 0 is a
silent pass, 126 is a pkexec authentication cancellation (its own UpdateCancelled
so the UI can tell the user "you cancelled" rather than "update failed"), and any
other non-zero is a plain failure that names the exact status. changelog_section
reads the release notes from the CHANGELOG.md next to the program's own source and
must isolate one "## <ver> - <date>" section, tolerating a leading v/V on either
side and returning None for an unknown or empty version.

spaced-update.py imports offline with /usr/bin/python3 (GTK `gi` + Pango are
installed, nothing at import touches the network or root), the same way
tests/test_update_text_guard.py loads it. Its module filename has a hyphen, so
importlib.util loads it; it cannot be a dotted import.

changelog_section reads CHANGELOG.md at the parent of the module's own directory,
so its guard imports a SCRATCH COPY at <tmp>/sub/spaced-update.py that reads a
<tmp>/CHANGELOG.md fixture instead of the real repository changelog.
"""
import importlib.util
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
LIB = ROOT / 'overlays/usr/lib/spaced-linux'
sys.dont_write_bytecode = True

try:
    _spec = importlib.util.spec_from_file_location(
        'spaced_update_status_changelog_guard', LIB / 'spaced-update.py')
    spaced_update = importlib.util.module_from_spec(_spec)
    _spec.loader.exec_module(spaced_update)
except Exception:
    # Only a missing PyGObject skips these tests; any other error in
    # spaced-update.py (even a typo) must fail them, never hide them.
    if importlib.util.find_spec('gi') is not None:
        raise
    spaced_update = None


@unittest.skipIf(spaced_update is None, 'spaced-update.py does not import offline')
class CheckStatusTests(unittest.TestCase):
    def test_zero_returns_none_without_raising(self):
        self.assertIsNone(spaced_update.check_status(0))

    def test_one_raises_runtimeerror_naming_the_status(self):
        with self.assertRaises(RuntimeError) as raised:
            spaced_update.check_status(1)
        self.assertEqual(str(raised.exception),
                         'Update command exited with status 1')

    def test_other_nonzero_status_raises_with_the_exact_status_number(self):
        for status in (2, 3, 75):
            with self.subTest(status=status):
                with self.assertRaises(RuntimeError) as raised:
                    spaced_update.check_status(status)
                self.assertEqual(str(raised.exception),
                                 f'Update command exited with status {status}')
                self.assertNotIsInstance(raised.exception,
                                         spaced_update.UpdateCancelled)

    def test_126_raises_update_cancelled_not_a_plain_failure(self):
        with self.assertRaises(spaced_update.UpdateCancelled) as raised:
            spaced_update.check_status(126)
        self.assertEqual(str(raised.exception),
                         'Authentication was cancelled. The update did not complete.')

    def test_update_cancelled_is_a_runtimeerror_so_generic_handlers_catch_it(self):
        self.assertTrue(issubclass(spaced_update.UpdateCancelled, RuntimeError))


@unittest.skipIf(spaced_update is None, 'spaced-update.py does not import offline')
class ChangelogSectionTests(unittest.TestCase):
    FIXTURE = (
        '# Changelog\n'
        '\n'
        '## 9.26 - 2026-09-30\n'
        'Fix printer portal.\n'
        'More text.\n'
        '## v8.10 - 2025-08-01\n'
        'Old fix line.\n'
    )

    @classmethod
    def setUpClass(cls):
        # A scratch copy in <tmp>/sub so changelog_section reads <tmp>/CHANGELOG.md
        # instead of the real repository changelog, whose content changes.
        cls.tmp = tempfile.mkdtemp(prefix='spaced-changelog-')
        sub = os.path.join(cls.tmp, 'sub')
        os.makedirs(sub)
        scratch_copy = os.path.join(sub, 'spaced-update.py')
        shutil.copy(str(LIB / 'spaced-update.py'), scratch_copy)
        with open(os.path.join(cls.tmp, 'CHANGELOG.md'),
                  'w', encoding='utf-8') as handle:
            handle.write(cls.FIXTURE)
        spec = importlib.util.spec_from_file_location(
            'spaced_update_changelog_scratch', scratch_copy)
        cls.scratch = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.scratch)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_scratch_copy_reads_the_fixture_not_the_repository_changelog(self):
        self.assertEqual(
            os.path.join(os.path.dirname(os.path.dirname(
                os.path.abspath(self.scratch.__file__))), 'CHANGELOG.md'),
            os.path.join(self.tmp, 'CHANGELOG.md'))

    def test_isolates_one_section_body_joined_with_newlines(self):
        self.assertEqual(self.scratch.changelog_section('9.26'),
                         'Fix printer portal.\nMore text.')

    def test_leading_v_or_V_on_the_wanted_version_is_stripped(self):
        self.assertEqual(self.scratch.changelog_section('v9.26'),
                         'Fix printer portal.\nMore text.')
        self.assertEqual(self.scratch.changelog_section('V9.26'),
                         'Fix printer portal.\nMore text.')

    def test_leading_v_on_the_header_version_is_stripped(self):
        self.assertEqual(self.scratch.changelog_section('8.10'),
                         'Old fix line.')

    def test_missing_section_returns_none(self):
        self.assertIsNone(self.scratch.changelog_section('999'))

    def test_empty_version_returns_none(self):
        self.assertIsNone(self.scratch.changelog_section(''))


if __name__ == '__main__':
    unittest.main()
