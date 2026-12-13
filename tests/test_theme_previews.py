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