"""The Compiz Grid plug-in is enabled by default (#446); no running desktop.

Grid ships in compiz-plugins-extra and its upstream defaults already carry the
Ctrl+Alt+Numpad bindings, so the seed profile only activates the plug-in and
must never write a [grid] section or claim a KP_* chord.
"""
import importlib.util
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.dont_write_bytecode = True
SEED = ROOT / "overlays/etc/skel/.config/compiz/compizconfig/Default.ini"
DOCS = ROOT / "docs/dev/COMPIZ.md"

spec = importlib.util.spec_from_file_location(
    "migration", ROOT / "overlays/usr/lib/spaced-linux/migrate-desktop.py")
migration = importlib.util.module_from_spec(spec)
spec.loader.exec_module(migration)


def plugins_of(parser):
    return parser["core"]["as_active_plugins"].split(";")


def write_profile(text):
    temp = tempfile.TemporaryDirectory()
    profile = Path(temp.name) / "Default.ini"
    profile.write_text(text, encoding="utf-8")
    return temp, profile


class SeedProfileTests(unittest.TestCase):
    def setUp(self):
        self.parser = migration.read_ini(SEED)
        self.plugins = plugins_of(self.parser)

    def test_grid_is_activated_once_directly_before_workarounds(self):
        self.assertEqual(self.plugins.count("grid"), 1)
        grid_at = self.plugins.index("grid")
        self.assertEqual(self.plugins[grid_at + 1], "workarounds")

    def test_seed_writes_no_grid_section(self):
        self.assertFalse(self.parser.has_section("grid"))

    def test_no_seeded_assignment_claims_a_numpad_chord(self):
        for section in self.parser.sections():
            for key, value in self.parser[section].items():
                self.assertNotIn("KP_", key)
                self.assertNotIn("KP_", value)

    def test_docs_plugin_list_matches_seed_and_names_grid(self):
        docs = DOCS.read_text(encoding="utf-8")
        after = docs.split("The active plugin list is:", 1)[1]
        block = after.split("```text", 1)[1].split("```", 1)[0]
        docs_words = block.split()
        self.assertEqual(docs_words, [p for p in self.plugins if p])
        self.assertIn("grid", docs_words)


class MigrateCompizGridTests(unittest.TestCase):
    def test_inserts_grid_once_before_workarounds(self):
        temp, profile = write_profile(
            "[core]\nas_active_plugins=core;ccp;thumbnail;workarounds;cube;\n")
        self.addCleanup(temp.cleanup)
        migration.migrate_compiz_grid(profile)
        plugins = plugins_of(migration.read_ini(profile))
        self.assertEqual(plugins.count("grid"), 1)
        self.assertEqual(plugins.index("grid") + 1, plugins.index("workarounds"))
        self.assertEqual(
            migration.read_ini(profile)["core"]["as_active_plugins"],
            "core;ccp;thumbnail;grid;workarounds;cube;")

    def test_is_idempotent(self):
        temp, profile = write_profile(
            "[core]\nas_active_plugins=core;ccp;thumbnail;workarounds;cube;\n")
        self.addCleanup(temp.cleanup)
        migration.migrate_compiz_grid(profile)
        once = profile.read_bytes()
        migration.migrate_compiz_grid(profile)
        self.assertEqual(profile.read_bytes(), once)

    def test_leaves_profile_that_already_has_grid_byte_identical(self):
        temp, profile = write_profile(
            "[core]\nas_active_plugins=core;ccp;grid;workarounds;cube;\n")
        self.addCleanup(temp.cleanup)
        before = profile.read_bytes()
        migration.migrate_compiz_grid(profile)
        self.assertEqual(profile.read_bytes(), before)

    def test_seeded_file_needs_no_migration(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        profile = Path(temp.name) / "Default.ini"
        profile.write_bytes(SEED.read_bytes())
        before = profile.read_bytes()
        migration.migrate_compiz_grid(profile)
        self.assertEqual(profile.read_bytes(), before)

    def test_appends_before_terminating_semicolon_without_workarounds(self):
        temp, profile = write_profile(
            "[core]\nas_active_plugins=core;ccp;thumbnail;\n")
        self.addCleanup(temp.cleanup)
        migration.migrate_compiz_grid(profile)
        self.assertEqual(
            migration.read_ini(profile)["core"]["as_active_plugins"],
            "core;ccp;thumbnail;grid;")

    def test_appends_when_list_has_no_trailing_semicolon(self):
        temp, profile = write_profile("[core]\nas_active_plugins=core;ccp\n")
        self.addCleanup(temp.cleanup)
        migration.migrate_compiz_grid(profile)
        self.assertEqual(
            migration.read_ini(profile)["core"]["as_active_plugins"],
            "core;ccp;grid")

    def test_missing_file_stays_missing(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        profile = Path(temp.name) / "Default.ini"
        migration.migrate_compiz_grid(profile)
        self.assertFalse(profile.exists())

    def test_file_without_core_section_is_untouched(self):
        temp, profile = write_profile("[decoration]\nas_command=spaced-window-decorator\n")
        self.addCleanup(temp.cleanup)
        before = profile.read_bytes()
        migration.migrate_compiz_grid(profile)
        self.assertEqual(profile.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
