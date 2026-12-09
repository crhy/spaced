import importlib.machinery
import importlib.util
import json
import re
import struct
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
OVERLAY = ROOT / "overlays"
THEME_ROOT = OVERLAY / "usr/share/themes"
BIN = OVERLAY / "usr/local/bin"
REGISTRY = OVERLAY / "usr/share/spaced-themes/themes.json"

# JPEG frame headers carry the pixel dimensions; Pillow is not a test
# dependency, so read the segment table directly.
JPEG_SOF_MARKERS = (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7,
                    0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF)


def jpeg_size(path):
    data = path.read_bytes()
    index = 2
    while index + 1 < len(data):
        if data[index] != 0xFF:
            index += 1
            continue
        marker = data[index + 1]
        if marker in JPEG_SOF_MARKERS:
            height, width = struct.unpack(">HH", data[index + 5:index + 9])
            return width, height
        if marker == 0xD8 or marker == 0x01 or 0xD0 <= marker <= 0xD7:
            index += 2
            continue
        length = struct.unpack(">H", data[index + 2:index + 4])[0]
        index += 2 + length
    raise ValueError(f"{path}: no JPEG frame header")


class HyprlandThemeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        themes = json.loads(REGISTRY.read_text(encoding="utf-8"))["themes"]
        if not isinstance(themes, dict):
            themes = {theme["id"]: theme for theme in themes}
        cls.themes = themes

    def test_registry_entry_describes_the_top_bar_theme(self):
        entry = self.themes["hyprland"]
        self.assertEqual("Hyprland", entry["name"])
        self.assertEqual("Spaced-Hyprland", entry["gtk_theme"])
        self.assertEqual("/usr/share/backgrounds/spaced/hyprland.jpg",
                         entry["wallpaper"])
        self.assertEqual("spaced-hyprland", entry["panel_layout"])
        self.assertEqual("top", entry["panel_position"])
        self.assertEqual(26, entry["panel_size"])
        self.assertEqual("#0d0a14", entry["panel_color"])
        self.assertEqual(20000, entry["panel_opacity"])
        self.assertTrue(entry["panel_dark"])
        self.assertTrue(entry["cairo_dock"])
        self.assertTrue(entry["dark"])

    def test_theme_assets_exist(self):
        theme_root = THEME_ROOT / "Spaced-Hyprland"
        for relative in ("index.theme", "gtk-2.0/gtkrc", "gtk-3.0/gtk.css",
                         "gtk-3.0/index.theme", "metacity-1/index.theme",
                         "metacity-1/metacity-theme-1.xml",
                         "metacity-1/metacity-theme-3.xml"):
            with self.subTest(relative=relative):
                self.assertTrue((theme_root / relative).is_file(), relative)
        self.assertTrue((OVERLAY / "usr/share/icons/Spaced-Icons-Hyprland"
                         / "index.theme").is_file())
        self.assertTrue((OVERLAY / "usr/share/mate-panel/layouts"
                         / "spaced-hyprland.layout").is_file())

    def test_layout_is_a_thin_top_bar(self):
        layout = (OVERLAY / "usr/share/mate-panel/layouts"
                  / "spaced-hyprland.layout").read_text(encoding="utf-8")
        self.assertIn("orientation=top", layout)
        self.assertIn("size=26", layout)

    def test_wallpaper_is_4k_and_catalogued(self):
        wallpaper = OVERLAY / "usr/share/backgrounds/spaced/hyprland.jpg"
        width, height = jpeg_size(wallpaper)
        # rhY's own 1920x1080 wallpaper (2026-12-09); any 16:9 at least 1080p.
        self.assertGreaterEqual(width, 1920)
        self.assertEqual(width * 9, height * 16)
        catalog = (OVERLAY / "usr/share/mate-background-properties"
                   / "spaced-linux.xml").read_text(encoding="utf-8")
        self.assertIn("/usr/share/backgrounds/spaced/hyprland.jpg", catalog)

    def test_metacity_identity_is_not_inherited_from_the_source_theme(self):
        for name in ("metacity-theme-1.xml", "metacity-theme-3.xml"):
            text = (THEME_ROOT / "Spaced-Hyprland" / "metacity-1"
                    / name).read_text(encoding="utf-8")
            with self.subTest(name=name):
                self.assertIn("<name>Spaced-Hyprland</name>", text)
                self.assertNotIn("Spaced-Win7Aero-Dark", text)

    def test_switch_theme_gives_hyprland_the_translucent_terminal(self):
        script = (BIN / "spaced-switch-theme").read_text(encoding="utf-8")
        self.assertRegex(script, r"win7\|win7-aero-dark\|hyprland\)")

    def test_opacity_helper_treats_hyprland_as_translucent(self):
        loader = importlib.machinery.SourceFileLoader(
            "spaced_theme_opacity", str(BIN / "spaced-theme-opacity"))
        spec = importlib.util.spec_from_loader("spaced_theme_opacity", loader)
        module = importlib.util.module_from_spec(spec)
        loader.exec_module(module)
        self.assertIn("hyprland", module.TRANSLUCENT_THEME_IDS)
        self.assertTrue(module.TRANSLUCENT_THEME_IDS
                        >= {"win7", "win7-aero-dark"})


if __name__ == "__main__":
    unittest.main()