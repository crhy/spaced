"""A global GTK3 override must not leak into GTK4 applications (#270)."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

HELPER = Path(__file__).resolve().parents[1] / 'overlays/usr/local/bin/spaced-flatpak-theme-migration'


class FlatpakThemeMigrationTests(unittest.TestCase):
    def migration_sandbox(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        fakebin = root / 'bin'
        fakebin.mkdir()
        flatpak = fakebin / 'flatpak'
        flatpak.write_text('#!/bin/sh\nprintf "%s\\n" "$*" >> "$HOME/calls"\nexit "${FAIL:-0}"\n')
        flatpak.chmod(0o755)
        logger = fakebin / 'logger'
        logger.write_text('#!/bin/sh\nprintf "%s\\n" "$*" >> "$HOME/logged"\n')
        logger.chmod(0o755)
        env = dict(os.environ, HOME=str(root), XDG_CONFIG_HOME=str(root / 'config'),
                   XDG_DATA_HOME=str(root / 'data'), PATH=str(fakebin) + ':' + os.environ['PATH'])
        marker = root / 'config/spaced/flatpak-theme-10.26.1'
        old_marker = root / 'data/themes/.spaced-gtk-theme'
        old_marker.parent.mkdir(parents=True)
        old_marker.write_text('Spaced-Dark')
        return root, env, marker, old_marker

    def test_successful_migration_runs_once_and_cleans_the_old_marker(self):
        root, env, marker, old_marker = self.migration_sandbox()
        subprocess.run(['bash', str(HELPER)], env=env, check=True)
        self.assertTrue(marker.exists())
        self.assertFalse(old_marker.exists())
        subprocess.run(['bash', str(HELPER)], env=env, check=True)
        self.assertEqual((root / 'calls').read_text().splitlines(),
                         ['override --user --unset-env=GTK_THEME'])

    def test_a_failed_override_is_logged_and_never_repeated(self):
        root, env, marker, old_marker = self.migration_sandbox()
        failed = subprocess.run(['bash', str(HELPER)], env=dict(env, FAIL='1'))
        # a02-13: the one-shot is claimed even when the override fails. Both
        # callers (spaced-first-login-repair and spaced-switch-theme) swallow
        # the result, so an unclaimed migration would repeat silently at every
        # login and theme switch; the failure goes to the log, not to a loop.
        self.assertEqual(failed.returncode, 0, failed.stderr)
        self.assertTrue(marker.exists())
        self.assertTrue((root / 'logged').exists(),
                        'the failure must be logged, not swallowed')
        self.assertFalse(old_marker.exists())
        # A later login and theme switch must not repeat the migration.
        subprocess.run(['bash', str(HELPER)], env=env, check=True)
        subprocess.run(['bash', str(HELPER)], env=env, check=True)
        self.assertEqual((root / 'calls').read_text().splitlines(),
                         ['override --user --unset-env=GTK_THEME'])


if __name__ == '__main__':
    unittest.main()