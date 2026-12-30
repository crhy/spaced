"""A missing or corrupt theme registry is its own error, not a bad theme id (a03-5)."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'overlays/usr/local/bin/spaced-switch-theme'
REGISTRY_LINE = 'THEMES_JSON=/usr/share/spaced-themes/themes.json'
VALID_REGISTRY = ('{"themes": [{"id": "spaced-dark", "name": "Spaced Dark", '
                  '"gtk_theme": "Spaced-Linux-Dark", "dark": "False", '
                  '"cairo_dock": "False", "panel_layout": "spaced", '
                  '"panel_position": "bottom", "panel_size": "30", '
                  '"panel_color": "", "panel_opacity": "65535", '
                  '"panel_dark": "True", "wallpaper": ""}]}')


class DesktopThemeRegistryTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        self.registry = root / 'themes.json'
        fakebin = root / 'bin'
        fakebin.mkdir()
        # The shipped helpers run from absolute paths under || true; the stubs
        # and the disposable XDG/HOME keep every side effect inside the tempdir.
        for name in ('gsettings', 'logger', 'pkill', 'flatpak', 'rsync',
                     'dconf', 'notify-send'):
            stub = fakebin / name
            stub.write_text('#!/bin/sh\nexit 0\n', encoding='utf-8')
            stub.chmod(0o755)
        text = SCRIPT.read_text(encoding='utf-8')
        self.assertIn(REGISTRY_LINE, text)
        self.script = root / 'spaced-switch-theme'
        self.script.write_text(
            text.replace(REGISTRY_LINE, f'THEMES_JSON={self.registry}'),
            encoding='utf-8')
        for name in ('runtime', 'data', 'cache', 'config'):
            (root / name).mkdir()
        self.env = dict(os.environ, HOME=str(root),
                        XDG_RUNTIME_DIR=str(root / 'runtime'),
                        XDG_DATA_HOME=str(root / 'data'),
                        XDG_CACHE_HOME=str(root / 'cache'),
                        XDG_CONFIG_HOME=str(root / 'config'),
                        PATH=str(fakebin) + os.pathsep + os.environ['PATH'])

    def run_switcher(self, *args):
        return subprocess.run(['bash', str(self.script), *args],
                              env=self.env, capture_output=True, text=True,
                              timeout=60)

    def test_corrupt_registry_is_not_an_unknown_theme(self):
        self.registry.write_text('{oops', encoding='utf-8')
        result = self.run_switcher('spaced-dark')
        self.assertEqual(result.returncode, 3)
        self.assertIn('Cannot read the theme registry', result.stderr)
        self.assertNotIn('Unknown Spaced Linux theme', result.stderr)

    def test_missing_registry_is_not_an_unknown_theme(self):
        result = self.run_switcher('spaced-dark')
        self.assertEqual(result.returncode, 3)
        self.assertIn('Cannot read the theme registry', result.stderr)
        self.assertNotIn('Unknown Spaced Linux theme', result.stderr)

    def test_unknown_id_keeps_its_own_message(self):
        self.registry.write_text(VALID_REGISTRY, encoding='utf-8')
        result = self.run_switcher('not-a-theme')
        self.assertEqual(result.returncode, 1)
        self.assertIn('Unknown Spaced Linux theme: not-a-theme', result.stderr)
        self.assertNotIn('Cannot read the theme registry', result.stderr)

    def test_known_id_switches_without_an_error(self):
        self.registry.write_text(VALID_REGISTRY, encoding='utf-8')
        result = self.run_switcher('spaced-dark')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn('Cannot read the theme registry', result.stderr)
        self.assertNotIn('Unknown Spaced Linux theme', result.stderr)

    def test_no_argument_keeps_the_usage_status(self):
        result = self.run_switcher()
        self.assertEqual(result.returncode, 2)
        self.assertIn('Usage:', result.stderr)


if __name__ == '__main__':
    unittest.main()