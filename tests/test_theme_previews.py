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
    """#476: the chooser grid must stay one uniform, compact grid, and sharp on
    a 4K screen.  Every card - shipped tile, cached thumbnail or stock mockup -
    takes the room of 128 px at every screen scale and holds as many pixels as
    the screen shows there; the renderer gets a surface that knows its scale."""

    PATCH = ROOT / "patches" / "mate-control-center" / "0003-show-shipped-theme-previews.patch"

    def setUp(self):
        self.patch = self.PATCH.read_text(encoding="utf-8")

    def test_every_card_is_scaled_to_the_shipped_tile_size(self):
        self.assertIn("theme_scale_to_card", self.patch)
        self.assertIn("#define THEME_CARD_SIZE 128", self.patch)
        self.assertIn("card = THEME_CARD_SIZE * MAX(theme_desktop_scale(), 1)", self.patch)

    def test_the_cards_and_the_wallpapers_are_drawn_as_scaled_surfaces(self):
        wallpapers = (self.PATCH.parent / "0004-sharp-wallpaper-thumbnails.patch").read_text(encoding="utf-8")
        for patch, size in ((self.patch, "THEME_CARD_SIZE"), (wallpapers, "LIST_IMAGE_SIZE")):
            with self.subTest(size=size):
                self.assertRegex(patch, rf"gdk_cairo_surface_create_from_pixbuf ?\(pixbuf, MAX ?\(bigger / {size}, 1\), NULL\)")
                self.assertRegex(patch, r'(?m)^-\s+"pixbuf", (COL_THUMBNAIL|0),')
        self.assertIn("MATE_DESKTOP_THUMBNAIL_SIZE_LARGE", wallpapers)

    def test_a_colour_scheme_is_compared_with_every_channel_set(self):
        """An alpha left uninitialised made equal schemes differ: two "Custom" themes (#608)."""
        patch = (self.PATCH.parent / "0005-recognise-the-theme-in-use.patch").read_text(encoding="utf-8")
        self.assertRegex(patch, r"(?m)^\+\s+colors\[i\]\.alpha = 1;")

    def test_a_theme_change_that_is_halfway_is_not_a_custom_theme(self):
        """A theme is several settings: between them none matched, and the
        "Custom" card that made stayed for good."""
        patch = (self.PATCH.parent / "0006-no-custom-theme-halfway-a-change.patch").read_text(encoding="utf-8")
        self.assertRegex(patch, r"(?m)^\+\s+data->theme_change_id = g_timeout_add \(500, theme_details_changed, data\);")
        self.assertRegex(patch, r"(?m)^\+\s+theme_remove_custom \(icon_view, data\);")

    def test_the_build_and_stage_scripts_agree_on_the_version(self):
        versions = [(ROOT / "scripts/iso" / f"{step}-mate-control-center.sh").read_text(encoding="utf-8")
                    .split("\nVERSION=")[1].split("\n")[0] for step in ("build", "stage")]
        self.assertEqual(versions[0], versions[1])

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