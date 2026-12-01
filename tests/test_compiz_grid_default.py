"""Issue #446: Compiz Grid ships enabled, keyed only by its upstream defaults.

The owner asked for the tiling most window managers have on by default:
Ctrl+Alt+Numpad places a window in that grid cell and dragging a title bar to
an edge or corner tiles it. Grid's plug-in defaults already carry every one of
those bindings, so the seed profile activates the plug-in and writes no
[grid] section. The same activation reaches existing accounts through
migrate-desktop.py. No test here needs a running desktop.
"""
from pathlib import Path
import importlib.util
import re
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
sys.dont_write_bytecode = True
PROFILE = ROOT / "overlays/etc/skel/.config/compiz/compizconfig/Default.ini"
DOCS = ROOT / "docs/COMPIZ.md"

spec = importlib.util.spec_from_file_location(
    "migration", ROOT / "overlays/usr/lib/spaced-linux/migrate-desktop.py")
migration = importlib.util.module_from_spec(spec)
spec.loader.exec_module(migration)


def ini_values(text):
    """Every 'key = value' assignment in the Compiz profile."""
    return re.findall(r"(?m)^([a-z0-9_]+)\s*=\s*(.+?)\s*$", text)


def seed_plugin_list(text):
    match = re.search(r"(?m)^as_active_plugins\s*=\s*(.+?)\s*$", text)
    plugins = match.group(1).split(";")
    assert plugins[-1] == "", "the seeded active list is unterminated"
    return plugins[:-1]


class ShippedProfileTests(unittest.TestCase):
    def setUp(self):
        self.text = PROFILE.read_text(encoding="utf-8")

    def test_grid_is_active_exactly_once_before_workarounds(self):
        plugins = seed_plugin_list(self.text)
        self.assertEqual(plugins.count("grid"), 1,
                         "the seeded profile does not activate grid once")
        self.assertEqual(plugins[plugins.index("workarounds") - 1], "grid",
                         "grid is not in the position CCSM and the migration write")

    def test_the_profile_carries_no_grid_section(self):
        # Grid's upstream defaults are the shipped bindings; writing a section
        # would freeze them and hide future upstream changes.
        self.assertFalse(re.search(r"(?m)^\[grid\]", self.text),
                         "the seeded profile should not hard-code grid options")

    def test_no_kp_chord_is_claimed_by_any_other_action(self):
        # Grid's defaults are Ctrl+Alt+KP_0..KP_9; the seeded profile must
        # leave every one of them free.
        claimants = [key for key, value in ini_values(self.text) if "KP_" in value]
        self.assertEqual(claimants, [],
                         "another Compiz action claims a Grid numpad binding")


class ShippedDocsTests(unittest.TestCase):
    def test_the_documented_plugin_list_names_grid_and_matches_the_seed(self):
        docs = DOCS.read_text(encoding="utf-8")
        block = re.search(r"The active plugin list is:\n\n```text\n(.+?)\n```",
                          docs, re.S)
        self.assertIsNotNone(block, "COMPIZ.md no longer lists the active plugins")
        documented = block.group(1).split()
        self.assertIn("grid", documented, "the docs do not name the grid plug-in")
        self.assertEqual(documented, seed_plugin_list(PROFILE.read_text(encoding="utf-8")),
                         "the docs plugin list no longer matches the seeded profile")


class GridMigrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.profile = Path(self.temp.name) / "compiz/compizconfig/Default.ini"
        self.profile.parent.mkdir(parents=True)

    def write(self, text):
        self.profile.write_text(text, encoding="utf-8")

    def plugins(self):
        return migration.read_ini(self.profile)["core"]["as_active_plugins"].split(";")

    def test_a_profile_without_grid_gets_it_once_before_workarounds(self):
        self.write("[core]\nas_active_plugins=core;ccp;workarounds;cube;\n")
        migration.migrate_compiz_grid(self.profile)
        self.assertEqual(self.plugins(),
                         ["core", "ccp", "grid", "workarounds", "cube", ""])

    def test_the_migration_is_idempotent(self):
        self.write("[core]\nas_active_plugins=core;ccp;workarounds;\n")
        migration.migrate_compiz_grid(self.profile)
        before = self.profile.read_bytes()
        migration.migrate_compiz_grid(self.profile)
        self.assertEqual(self.profile.read_bytes(), before)

    def test_a_profile_that_already_lists_grid_is_left_alone(self):
        self.write("[core]\nas_active_plugins=core;ccp;grid;workarounds;\n")
        before = self.profile.read_bytes()
        migration.migrate_compiz_grid(self.profile)
        self.assertEqual(self.profile.read_bytes(), before)

    def test_the_seeded_profile_needs_no_grid_migration(self):
        self.profile.write_bytes(PROFILE.read_bytes())
        before = self.profile.read_bytes()
        migration.migrate_compiz_grid(self.profile)
        self.assertEqual(self.profile.read_bytes(), before)

    def test_grid_still_lands_last_without_workarounds(self):
        self.write("[core]\nas_active_plugins=core;ccp;svg;\n")
        migration.migrate_compiz_grid(self.profile)
        self.assertEqual(self.plugins(), ["core", "ccp", "svg", "grid", ""])

    def test_grid_is_appended_when_the_list_has_no_trailing_semicolon(self):
        self.write("[core]\nas_active_plugins=core;ccp\n")
        migration.migrate_compiz_grid(self.profile)
        self.assertEqual(self.plugins(), ["core", "ccp", "grid"])

    def test_a_missing_profile_is_left_missing(self):
        migration.migrate_compiz_grid(self.profile)
        self.assertFalse(self.profile.exists())

    def test_a_profile_without_core_is_left_untouched(self):
        self.write("[decoration]\nas_command=emerald --replace\n")
        before = self.profile.read_bytes()
        migration.migrate_compiz_grid(self.profile)
        self.assertEqual(self.profile.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
