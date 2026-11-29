"""Offline regression tests for scripts/gen-app-set.sh (the shipped application set).

The generator flattens config/packages.yaml into the shipped file
overlays/usr/share/spaced-linux/app-set.txt, and scripts/check.sh refuses (a) an
empty generated set and (b) a stale committed copy. Nothing else in this checkout
tests those pinned behaviours, so this test pins them directly.

Every case is offline: a copy of the real script is run with ``bash`` against a
temp PROJECT_ROOT whose config/packages.yaml is written per test, so no network,
root, build or live system is touched. The shipped-file checks only read the
repository. Spaced is sysvinit-only, so the generator source must never name
systemd or systemctl either.
"""
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'scripts' / 'gen-app-set.sh'
SHIPPED = ROOT / 'overlays' / 'usr' / 'share' / 'spaced-linux' / 'app-set.txt'


class GenAppSetTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        # Reproduce the layout the script assumes: PROJECT_ROOT is the parent of
        # the script's directory and config/packages.yaml is read from there, so
        # pointing the copied script at a temp tree lets us feed it any config.
        scripts = self.root / 'scripts'
        scripts.mkdir()
        self.script = scripts / 'gen-app-set.sh'
        shutil.copy(SCRIPT, self.script)
        self.config_dir = self.root / 'config'
        self.config_dir.mkdir()

    def write_config(self, text):
        (self.config_dir / 'packages.yaml').write_text(text, encoding='utf-8')

    def run_gen(self):
        return subprocess.run(['bash', str(self.script), '-'], text=True,
                              capture_output=True, timeout=30)

    def test_script_exists_is_executable_and_parses(self):
        self.assertTrue(SCRIPT.is_file(), f'missing {SCRIPT}')
        self.assertTrue(os.access(SCRIPT, os.X_OK), 'generator is not executable')
        syntax = subprocess.run(['bash', '-n', str(SCRIPT)], text=True,
                                capture_output=True, timeout=30)
        self.assertEqual(syntax.returncode, 0, syntax.stderr)

    def test_generator_source_never_names_systemd(self):
        # Spaced is sysvinit-only (rhY rule): the generator must stay clean.
        text = SCRIPT.read_text(encoding='utf-8')
        for forbidden in ('systemd', 'systemctl'):
            self.assertNotIn(forbidden, text)

    def test_happy_path_is_sorted_deduped_and_channel_mapped(self):
        self.write_config(
            'applications:\n'
            '  - zeta\n'
            '  - alpha\n'
            'file_managers:\n'
            '  - alpha\n'          # same name, same apt channel -> deduped
            '  - mid\n'
            'flatpak:\n'
            '  - beta\n'
        )
        result = self.run_gen()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            result.stdout,
            'alpha\tapt\nbeta\tflatpak\nmid\tapt\nzeta\tapt\n',
        )
        # The name requested in both apt groups appears exactly once.
        self.assertEqual(result.stdout.count('alpha\tapt'), 1)

    def test_non_mapping_config_refuses_with_message(self):
        self.write_config('- just\n- a list\n')
        result = self.run_gen()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn('expected a mapping of package groups',
                      result.stdout + result.stderr)

    def test_missing_group_refuses_with_message(self):
        self.write_config(
            'applications:\n'
            '  - alpha\n'
            'file_managers:\n'
            '  - mid\n'
        )
        result = self.run_gen()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("missing application group 'flatpak'",
                      result.stdout + result.stderr)

    def test_non_list_group_refuses_with_message(self):
        self.write_config(
            'applications: alpha\n'   # a scalar, not a package list
            'file_managers:\n'
            '  - mid\n'
            'flatpak:\n'
            '  - beta\n'
        )
        result = self.run_gen()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("group 'applications' is not a package list",
                      result.stdout + result.stderr)

    def test_blank_package_refuses_with_message(self):
        self.write_config(
            'applications:\n'
            '  - alpha\n'
            '  - "   "\n'           # whitespace-only package
            'file_managers:\n'
            '  - mid\n'
            'flatpak:\n'
            '  - beta\n'
        )
        result = self.run_gen()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn('invalid package in group', result.stdout + result.stderr)

    def test_none_package_refuses_with_message(self):
        self.write_config(
            'applications:\n'
            '  - alpha\n'
            '  -\n'                 # a null package
            'file_managers:\n'
            '  - mid\n'
            'flatpak:\n'
            '  - beta\n'
        )
        result = self.run_gen()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn('invalid package in group', result.stdout + result.stderr)

    def test_same_name_two_channels_refuses_with_message(self):
        self.write_config(
            'applications:\n'
            '  - zeta\n'            # apt
            'file_managers:\n'
            '  - mid\n'
            'flatpak:\n'
            '  - zeta\n'            # flatpak, same name -> two channels
        )
        result = self.run_gen()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("'zeta' is requested through two channels",
                      result.stdout + result.stderr)

    def test_shipped_app_set_is_generated_freshly_and_non_empty(self):
        # Mirrors scripts/check.sh:74-89's two guards against the real repo.
        result = subprocess.run(['bash', str(SCRIPT), '-'], cwd=str(ROOT),
                                text=True, capture_output=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(result.stdout.strip(),
                        'scripts/gen-app-set.sh produced an empty application set')
        committed = SHIPPED.read_text(encoding='utf-8')
        self.assertEqual(
            result.stdout, committed,
            'overlays/usr/share/spaced-linux/app-set.txt is stale; '
            'run scripts/gen-app-set.sh',
        )


if __name__ == '__main__':
    unittest.main()
