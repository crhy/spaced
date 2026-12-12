"""12.26.2 removed the ESA Euclid wallpapers (rhY replaced them with his own
imagery). An account that still had one selected must fall back to its theme's
default wallpaper instead of pointing at a missing file."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
MIGRATION = ROOT / "overlays/usr/lib/spaced-linux/migrate-desktop.py"

spec = importlib.util.spec_from_file_location("migration_removed", MIGRATION)
migration = importlib.util.module_from_spec(spec)
spec.loader.exec_module(migration)

SPACED = "/usr/share/backgrounds/spaced"


class RemovedBackgroundTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.config = Path(self.temp.name) / "config"
        self.set_calls = []
        self.picture = None
        migration.get_picture_filename = lambda: self.picture
        migration.set_picture_filename = self.set_calls.append
        self.gtk_theme = "Spaced-Linux-Dark"
        migration.get_gtk_theme = lambda: self.gtk_theme
        # Hermetic: never read this machine's real themes.json.
        self.themes_json = Path(self.temp.name) / "themes.json"
        saved = migration.THEMES_JSON
        migration.THEMES_JSON = self.themes_json
        self.addCleanup(setattr, migration, "THEMES_JSON", saved)
        self.write_themes()

    def write_themes(self, themes=None):
        if themes is None:
            themes = [
                {"id": "linux-dark", "gtk_theme": "Spaced-Linux-Dark",
                 "wallpaper": f"{SPACED}/SpacedBack.jpg"},
                {"id": "win11-dark", "gtk_theme": "Spaced-Win11-Dark",
                 "wallpaper": f"{SPACED}/win11dark.jpg"},
            ]
        self.themes_json.write_text(json.dumps({"themes": themes}),
                                    encoding="utf-8")

    def test_a_removed_selection_moves_to_the_theme_default(self):
        self.picture = f"{SPACED}/euclid-galaxy-garland.jpg"
        migration.migrate_removed_backgrounds(self.config)
        self.assertEqual(self.set_calls, [f"{SPACED}/SpacedBack.jpg"])

    def test_every_removed_path_falls_back(self):
        for removed in sorted(migration.REMOVED_BACKGROUNDS):
            self.set_calls.clear()
            self.picture = removed
            migration.migrate_removed_backgrounds(self.config)
            self.assertEqual(self.set_calls, [f"{SPACED}/SpacedBack.jpg"],
                             removed)

    def test_the_fallback_follows_the_active_theme(self):
        self.gtk_theme = "Spaced-Win11-Dark"
        self.picture = f"{SPACED}/euclid-ic-342.jpg"
        migration.migrate_removed_backgrounds(self.config)
        self.assertEqual(self.set_calls, [f"{SPACED}/win11dark.jpg"])

    def test_a_normal_selection_is_left_alone(self):
        for picture in (None, "", f"{SPACED}/SpacedBack.jpg",
                        "/home/rhy/Pictures/tunnel.png"):
            self.picture = picture
            migration.migrate_removed_backgrounds(self.config)
        self.assertEqual(self.set_calls, [])

    def test_an_unknown_theme_or_missing_registry_falls_back_to_the_default(self):
        self.picture = f"{SPACED}/euclidgalacticcore.jpg"
        self.gtk_theme = "Some-Other-Theme"
        migration.migrate_removed_backgrounds(self.config)
        self.assertEqual(self.set_calls, [migration.DEFAULT_BACKGROUND])
        self.set_calls.clear()
        self.gtk_theme = "Spaced-Linux-Dark"
        self.themes_json.unlink()
        migration.migrate_removed_backgrounds(self.config)
        self.assertEqual(self.set_calls, [migration.DEFAULT_BACKGROUND])


if __name__ == "__main__":
    unittest.main()