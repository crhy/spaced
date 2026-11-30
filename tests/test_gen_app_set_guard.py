"""Offline guard tests for scripts/gen-app-set.sh (task f490).

The script is the generator behind Spaced issue #417: it flattens the apt and
flatpak application groups of config/packages.yaml into the shipped
overlays/usr/share/spaced-linux/app-set.txt that the migration report compares
against, and scripts/check.sh refuses any stale copy. It had zero test refs, so
this suite drives the committed script from a scratch ROOT with fixture yaml
files and pins every branch: the flattened sorted output, both output modes,
each SystemExit message, and the check.sh staleness contract.

Nothing here touches the network; the config path is resolved the same way the
script resolves it (from BASH_SOURCE) so the fixtures need no editing of the
script. /usr/bin/python3 ships yaml (probed), so the embedded generator runs.
"""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'scripts' / 'gen-app-set.sh'
SHIPPED = ROOT / 'overlays' / 'usr' / 'share' / 'spaced-linux' / 'app-set.txt'


def config_text(overrides=None):
    """A fixture config/packages.yaml mirroring the three groups the generator
    flattens. ``overrides`` (a yaml string) replaces the whole document so a
    single case can break exactly one branch."""
    if overrides is not None:
        return overrides
    return """\
applications:
  - zulu
  - alpha
  - alpha
  - mike
file_managers: []
flatpak:
  - bravo
  - charlie
"""


class GenAppSetGuardTests(unittest.TestCase):
    def setUp(self):
        # A scratch ROOT mirroring the layout the script derives from
        # BASH_SOURCE: scratch/scripts/gen-app-set.sh and scratch/config/packages.yaml.
        self.tmp = tempfile.TemporaryDirectory()
        self.scratch = Path(self.tmp.name)
        (self.scratch / 'scripts').mkdir()
        (self.scratch / 'config').mkdir()
        shutil.copy(SCRIPT, self.scratch / 'scripts' / 'gen-app-set.sh')
        self.script = self.scratch / 'scripts' / 'gen-app-set.sh'

    def tearDown(self):
        self.tmp.cleanup()

    def write_config(self, overrides=None):
        config = self.scratch / 'config' / 'packages.yaml'
        config.write_text(config_text(overrides), encoding='utf-8')
        return config

    def run_gen(self, *args):
        return subprocess.run(['bash', str(self.script), *args],
                              text=True, capture_output=True, timeout=60)

    # --- happy path -------------------------------------------------------
    def test_flattened_output_is_sorted_tab_separated_and_deduped(self):
        self.write_config()
        result = self.run_gen('-')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        # Names sorted, "<name>\t<apt|flatpak>", the duplicate "alpha" (apt)
        # collapsed once, and the empty file_managers contributing nothing yet
        # still satisfying the presence check.
        self.assertEqual(result.stdout,
                         'alpha\tapt\n'
                         'bravo\tflatpak\n'
                         'charlie\tflatpak\n'
                         'mike\tapt\n'
                         'zulu\tapt\n')

    # --- output modes -----------------------------------------------------
    def test_dash_writes_to_stdout_and_creates_no_files(self):
        self.write_config()
        before = {p.relative_to(self.scratch) for p in self.scratch.rglob('*')}
        result = self.run_gen('-')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertTrue(result.stdout)
        after = {p.relative_to(self.scratch) for p in self.scratch.rglob('*')}
        self.assertEqual(before, after)

    def test_nested_output_path_creates_dir_and_matches_stdout(self):
        self.write_config()
        stdout = self.run_gen('-').stdout
        out = self.scratch / 'deep' / 'nested' / 'app-set.txt'
        result = self.run_gen(str(out))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout, '')
        self.assertEqual(out.read_text(encoding='utf-8'), stdout)

    # --- SystemExit messages ----------------------------------------------
    def test_non_mapping_document(self):
        self.write_config('- just\n- a\n- list\n')
        result = self.run_gen('-')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('expected a mapping of package groups', result.stderr)

    def test_missing_application_group(self):
        self.write_config("""\
applications:
  - alpha
file_managers: []
""")
        result = self.run_gen('-')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("missing application group 'flatpak'", result.stderr)

    def test_group_is_not_a_package_list(self):
        self.write_config("""\
applications:
  nested: mapping
file_managers: []
flatpak:
  - bravo
""")
        result = self.run_gen('-')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("group 'applications' is not a package list", result.stderr)

    def test_blank_package_rejected(self):
        self.write_config("""\
applications:
  - "   "
file_managers: []
flatpak:
  - bravo
""")
        result = self.run_gen('-')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("invalid package in group 'applications'", result.stderr)

    def test_non_string_package_rejected(self):
        self.write_config("""\
applications:
  - 42
file_managers: []
flatpak:
  - bravo
""")
        result = self.run_gen('-')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("invalid package in group 'applications': 42", result.stderr)

    def test_name_requested_through_two_channels(self):
        self.write_config("""\
applications:
  - shared
file_managers: []
flatpak:
  - shared
""")
        result = self.run_gen('-')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("'shared' is requested through two channels", result.stderr)

    # --- check.sh staleness contract --------------------------------------
    def test_repo_config_output_is_byte_identical_to_shipped_file(self):
        # This is check.sh's own comparison: run the generator (real repo
        # config via BASH_SOURCE) against stdout and require it to match the
        # committed app-set.txt byte-for-byte, else check.sh calls it stale.
        result = subprocess.run(['bash', str(SCRIPT), '-'],
                                text=True, capture_output=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertNotEqual(result.stdout, '')
        self.assertEqual(result.stdout, SHIPPED.read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
