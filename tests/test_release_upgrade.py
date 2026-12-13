"""Issue #468: a missing, disabled, or keyring-less Spaced APT source must be
detected and restorable in one click, never a silent "update succeeded" that
leaves the release marker behind.

The GUI's spaced_source_status() is a pure filesystem read; the root helper's
restore-source mode re-installs the package-owned source and its bundled
keyring. These tests drive both without root, without real APT, and without
touching the machine's real /etc: the helper runs in its isolated test mode
with fixture hooks, and the pure function is called with fixture directories.
The bundled keyring is a real shipped file, so no test invents key material.
"""
import importlib.util
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LIB = ROOT / 'overlays/usr/lib/spaced-linux'
HELPER = LIB / 'spaced-update-helper'
BUNDLED_KEYRING = LIB / 'spaced-archive-keyring.gpg'
sys.dont_write_bytecode = True

try:
    _spec = importlib.util.spec_from_file_location(
        'spaced_update_468', LIB / 'spaced-update.py')
    spaced_update = importlib.util.module_from_spec(_spec)
    _spec.loader.exec_module(spaced_update)
except Exception:
    # Only a missing PyGObject skips these tests; any other error in
    # spaced-update.py (even a typo) must fail them, never hide them.
    if importlib.util.find_spec('gi') is not None:
        raise
    spaced_update = None


@unittest.skipIf(spaced_update is None, 'needs PyGObject/GTK')
class SourceStatusTests(unittest.TestCase):
    """The pure GUI detector, against fixture directories only."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        self.sources = root / 'sources.list.d'
        self.sources.mkdir()
        self.keyring = root / 'keyring.gpg'

    def status(self):
        return spaced_update.spaced_source_status(
            sources_dir=str(self.sources), keyring=str(self.keyring))

    def test_missing_source_reports_missing(self):
        self.assertEqual(self.status(), 'missing')

    def test_active_source_with_keyring_is_healthy(self):
        (self.sources / 'spaced-apt.list').write_text(
            f'deb [signed-by={self.keyring}] https://crhy.github.io/spaced-apt spaced main\n')
        self.keyring.write_bytes(b'key')
        self.assertEqual(self.status(), 'healthy')

    def test_active_source_without_keyring_reports_no_keyring(self):
        (self.sources / 'spaced-apt.list').write_text(
            f'deb [signed-by={self.keyring}] https://crhy.github.io/spaced-apt spaced main\n')
        self.assertEqual(self.status(), 'no-keyring')

    def test_disabled_source_reports_disabled(self):
        (self.sources / 'spaced-apt.sources').write_text(
            'Types: deb\nSuites: spaced\nEnabled: no\n'
            f'Signed-By: {self.keyring}\n')
        self.keyring.write_bytes(b'key')
        self.assertEqual(self.status(), 'disabled')
        # A source file that exists but carries only a commented line is
        # "disabled", not "missing".
        (self.sources / 'spaced-apt.sources').unlink()
        (self.sources / 'spaced-apt.list').write_text(
            f'# deb [signed-by={self.keyring}] https://crhy.github.io/spaced-apt spaced main\n')
        self.assertEqual(self.status(), 'disabled')


class PublishedMetadataTests(unittest.TestCase):
    """The client must look for exactly what the APT repo publishes (#468).

    scripts/build-apt-repo.sh publishes Suite=spaced, Components=main at
    https://crhy.github.io/spaced-apt. If the packaged source or the helper
    restored a different suite/component/URI, the upgrade could never see a
    newer release even with a healthy source.
    """

    def test_packaged_source_line_matches_the_published_suite_and_component(self):
        packaged = (ROOT / 'overlays/etc/apt/sources.list.d/spaced-apt.list').read_text()
        deb = next(line for line in packaged.splitlines()
                   if line.strip() and not line.startswith('#'))
        fields = deb.split()
        self.assertEqual(fields[0], 'deb')
        fields = fields[1:]
        if fields[0].startswith('['):
            fields = fields[1:]
        uri, suite, component = fields[0], fields[1], fields[2]
        self.assertEqual(suite, 'spaced')
        self.assertEqual(component, 'main')
        self.assertEqual(uri, 'https://crhy.github.io/spaced-apt')
        # The root helper restores the same suite/component/URI it publishes.
        helper = HELPER.read_text()
        self.assertIn('SPACED_APT_SUITE=spaced', helper)
        self.assertIn('SPACED_APT_COMPONENT=main', helper)
        self.assertIn('SPACED_APT_SOURCE_URI=https://crhy.github.io/spaced-apt', helper)


class HelperRestoreTests(unittest.TestCase):
    """The root helper's restore-source mode, in its isolated test mode."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        state = Path(self.temp.name)
        self.sources = state / 'sources.list.d'
        self.sources.mkdir()
        self.keyring = state / 'keyring.gpg'
        self.bundled = state / 'bundled.gpg'
        self.bundled.write_bytes(BUNDLED_KEYRING.read_bytes())
        self.env = dict(os.environ,
                        SPACED_UPDATE_TEST='1',
                        SPACED_UPDATE_TEST_SOURCES_DIR=str(self.sources),
                        SPACED_UPDATE_TEST_KEYRING=str(self.keyring),
                        SPACED_UPDATE_TEST_BUNDLED_KEY=str(self.bundled))

    def run_helper(self, *args, **overrides):
        return subprocess.run(['bash', str(HELPER), *args],
                              env=dict(self.env, **overrides),
                              capture_output=True, text=True, timeout=60)

    def test_restore_recreates_the_missing_source_and_keyring(self):
        result = self.run_helper('restore-source')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        listed = self.sources / 'spaced-apt.list'
        self.assertTrue(listed.is_file())
        text = listed.read_text()
        self.assertIn('spaced main', text)
        self.assertIn(f'signed-by={self.keyring}', text)
        self.assertTrue(self.keyring.is_file())
        self.assertEqual(self.keyring.read_bytes(), BUNDLED_KEYRING.read_bytes())
        self.assertIn('restored', result.stdout)

    @unittest.skipIf(spaced_update is None, 'needs PyGObject/GTK')
    def test_gui_detector_agrees_the_restored_source_is_healthy(self):
        result = self.run_helper('restore-source')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        status = spaced_update.spaced_source_status(
            sources_dir=str(self.sources), keyring=str(self.keyring))
        self.assertEqual(status, 'healthy')

    def test_restore_leaves_an_existing_good_source_untouched(self):
        (self.sources / 'spaced-apt.list').write_text(
            f'deb [signed-by={self.keyring}] https://crhy.github.io/spaced-apt spaced main\n')
        self.keyring.write_bytes(b'existing-key')
        result = self.run_helper('restore-source')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('already in place', result.stdout)
        self.assertEqual(self.keyring.read_bytes(), b'existing-key')

    def test_restore_rejects_extra_arguments(self):
        result = self.run_helper('restore-source', '--bogus')
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn('Unexpected update arguments.', result.stdout)

    def test_restore_is_idempotent(self):
        first = self.run_helper('restore-source')
        second = self.run_helper('restore-source')
        self.assertEqual(first.returncode, 0, first.stdout + first.stderr)
        self.assertEqual(second.returncode, 0, second.stdout + second.stderr)
        self.assertIn('already in place', second.stdout)


if __name__ == '__main__':
    unittest.main()