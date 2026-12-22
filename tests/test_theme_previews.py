import hashlib
import importlib.util
import io
import json
import shutil
import unittest
from pathlib import Path

from PIL import Image


ROOT = Path(__file__).resolve().parents[1]
THEME_ROOT = ROOT / "overlays" / "usr/share/themes"
REGISTRY = ROOT / "overlays/usr/share/spaced-themes/themes.json"
GENERATOR = ROOT / "scripts" / "render-theme-previews.py"
SIZES = {1: 128, 2: 256}


def load_generator():
    spec = importlib.util.spec_from_file_location("render_theme_previews", GENERATOR)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class ThemeChooserCardTests(unittest.TestCase):
    """#476: the chooser grid must stay one uniform, compact grid.  The patch
    scales every card - shipped tile, cached thumbnail or stock mockup - to the
    128 px shipped tile at every screen scale (GtkIconView magnifies a pixbuf
    by the screen scale, so a scale-aware card still filled only two columns
    on the 4K machine), and reads the desktop scale from a borrowed monitor
    reference it never unrefs."""

    PATCH = ROOT / "patches" / "mate-control-center" / "0003-show-shipped-theme-previews.patch"

    def setUp(self):
        self.patch = self.PATCH.read_text(encoding="utf-8")

    def test_every_card_is_scaled_to_the_shipped_tile_size(self):
        self.assertIn("theme_scale_to_card", self.patch)
        self.assertIn("const gint card = 128", self.patch)

    def test_all_three_thumbnail_paths_go_through_the_card(self):
        # the definition plus the shipped-tile, cached-thumbnail and mockup
        # call sites
        self.assertEqual(4, self.patch.count("theme_scale_to_card"))

    def test_the_monitor_reference_is_borrowed_and_never_unrefed(self):
        # gdk_display_get_monitor returns transfer-none; unreffing it frees
        # the display's monitor and corrupts every later scale lookup (#476).
        self.assertIn("theme_desktop_scale", self.patch)
        self.assertNotIn("g_object_unref(monitor)", self.patch)
        self.assertNotIn("g_object_unref (monitor)", self.patch)


class ThemePreviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.themes = json.loads(REGISTRY.read_text(encoding="utf-8"))["themes"]

    def test_every_theme_ships_matching_square_tiles_at_two_scales(self):
        # The chooser shows one tile per theme; rhY asked for matching squares
        # at 1x and 2x so 4K screens get a crisp card (#461).
        for theme in self.themes:
            for scale, size in SIZES.items():
                name = "preview.png" if scale == 1 else f"preview@{scale}x.png"
                with self.subTest(theme=theme["id"], scale=scale):
                    path = THEME_ROOT / theme["gtk_theme"] / name
                    self.assertTrue(path.is_file(), path)
                    with Image.open(path) as image:
                        self.assertEqual(image.size, (size, size))

    def test_a_frosted_theme_shows_the_wallpaper_through_its_window(self):
        # The empty area left of the folder icon, inside the window.
        def spread(gtk_theme):
            with Image.open(THEME_ROOT / gtk_theme / "preview@2x.png") as tile:
                patch = tile.convert("L").crop((62, 100, 92, 190))
                low, high = patch.getextrema()
                return high - low
        self.assertGreaterEqual(spread("Spaced-Clear"), 12)
        self.assertLessEqual(spread("Spaced-Linux-Dark"), 2)

    @unittest.skipUnless(shutil.which("rsvg-convert"),
                         "rsvg-convert rasterises the folder icons")
    def test_committed_tiles_match_the_generator(self):
        # The tiles come from themes.json, never from hand editing, so the
        # committed bytes must equal what the generator produces (#461).
        generator = load_generator()
        for theme in self.themes:
            for scale, name in ((1, "preview.png"), (2, "preview@2x.png")):
                with self.subTest(theme=theme["id"], scale=scale):
                    buffer = io.BytesIO()
                    generator.render_tile(theme, scale).save(buffer, "PNG")
                    committed = (THEME_ROOT / theme["gtk_theme"] / name).read_bytes()
                    self.assertEqual(
                        hashlib.sha256(buffer.getvalue()).hexdigest(),
                        hashlib.sha256(committed).hexdigest(),
                        f"{theme['gtk_theme']}/{name} drifted; regenerate with "
                        "scripts/render-theme-previews.py")


if __name__ == "__main__":
    unittest.main()