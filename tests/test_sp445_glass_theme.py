#!/usr/bin/env python3
"""Issue 445: the Glass theme assets and the compositor rules they own.

The static checks cover the metatheme wiring, the violet palette, the rounded
thin-bordered metacity frames and the registry/background lists. The
behavioural checks run the shipped spaced-theme-opacity in a scratch HOME —
compizconfig persists under XDG_CACHE_HOME and gsettings runs against the
memory backend — so the host session is never touched, and read the rules
back through a fresh compizconfig context.
"""

import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
OVERLAY = ROOT / "overlays"
THEME_ROOT = OVERLAY / "usr/share/themes/Spaced-Glass"
ICON_ROOT = OVERLAY / "usr/share/icons/Spaced-Icons-Glass"
REGISTRY = OVERLAY / "usr/share/spaced-themes/themes.json"
OPACITY_SCRIPT = OVERLAY / "usr/local/bin/spaced-theme-opacity"
SWITCH_SCRIPT = OVERLAY / "usr/local/bin/spaced-switch-theme"
GLASS_CONTRAST = ROOT / "tests/glass_contrast.py"

GLASS_RULES = (("type=Normal", 84), ("type=Dialog", 88))


def load_opacity_module():
    from importlib.machinery import SourceFileLoader

    loader = SourceFileLoader("spaced_theme_opacity", str(OPACITY_SCRIPT))
    spec = importlib.util.spec_from_loader("spaced_theme_opacity", loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


class GlassThemeAssetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        themes = json.loads(REGISTRY.read_text(encoding="utf-8"))["themes"]
        cls.theme = next(theme for theme in themes if theme["id"] == "glass")

    def test_registry_entry_matches_the_theme_files(self):
        self.assertEqual("Spaced-Glass", self.theme["gtk_theme"])
        self.assertEqual("top", self.theme["panel_position"])
        self.assertTrue(self.theme["dark"])
        self.assertTrue(self.theme["cairo_dock"])
        self.assertEqual("#241a38", self.theme["panel_color"])
        self.assertLess(self.theme["panel_opacity"], 65535)
        wallpaper = Path(self.theme["wallpaper"])
        self.assertEqual(Path("/usr/share/backgrounds/spaced"), wallpaper.parent)
        self.assertTrue((OVERLAY / wallpaper.relative_to("/")).is_file())

    def test_metatheme_and_gtk_assets_exist(self):
        metatheme = (THEME_ROOT / "index.theme").read_text(encoding="utf-8")
        self.assertIn("GtkTheme=Spaced-Glass", metatheme)
        self.assertIn("MetacityTheme=Spaced-Glass", metatheme)
        self.assertIn("IconTheme=Spaced-Icons-Glass", metatheme)
        gtk_index = (THEME_ROOT / "gtk-3.0/index.theme").read_text(encoding="utf-8")
        self.assertIn('gtk-theme-name = "Spaced-Glass"', gtk_index)
        for relative in ("gtk-2.0/gtkrc", "gtk-3.0/gtk.css", "preview.png",
                         "metacity-1/index.theme"):
            self.assertTrue((THEME_ROOT / relative).is_file(), relative)

    def test_glass_palette_is_dark_violet(self):
        css = (THEME_ROOT / "gtk-3.0/gtk.css").read_text(encoding="utf-8")
        colors = dict(re.findall(r"@define-color\s+(\w+)\s+(#[0-9a-fA-F]{6})", css))
        rgb = tuple(int(colors["theme_bg_color"][i:i + 2], 16)
                    for i in (1, 3, 5))
        self.assertGreater(rgb[2], rgb[0], "blue must lead for violet")
        self.assertGreater(rgb[0], rgb[1], "green must trail for violet")

    def test_icon_theme_inherits_the_dark_menu_stack(self):
        metadata = (ICON_ROOT / "index.theme").read_text(encoding="utf-8")
        inherits = re.search(r"^Inherits=(.+)$", metadata, re.MULTILINE).group(1)
        self.assertEqual("Spaced-Menu-On-Dark,Papirus-Dark,hicolor", inherits)

    def test_metacity_frames_are_rounded_and_thin(self):
        theme3 = ET.parse(
            THEME_ROOT / "metacity-1/metacity-theme-3.xml").getroot()
        self.assertEqual("Spaced-Glass", theme3.find("./info/name").text)
        geometry = next(node for node in theme3.findall("frame_geometry")
                        if node.get("name") == "normal")
        self.assertEqual("8", geometry.get("rounded_top_left"))
        self.assertEqual("8", geometry.get("rounded_top_right"))
        distances = {node.get("name"): node.get("value")
                     for node in geometry.findall("distance")}
        for edge in ("left_width", "right_width", "bottom_height"):
            self.assertEqual("2", distances[edge], f"{edge} must stay thin")
        theme1 = ET.parse(
            THEME_ROOT / "metacity-1/metacity-theme-1.xml").getroot()
        self.assertEqual("Spaced-Glass", theme1.find("./info/name").text)

    def test_border_constants_are_literal_violet(self):
        xml = (THEME_ROOT / "metacity-1/metacity-theme-3.xml").read_text(
            encoding="utf-8")
        constants = dict(re.findall(
            r'<constant name="(C_border_\w+)" value="([^"]+)"', xml))
        self.assertEqual("#a78bda", constants["C_border_focused"])
        self.assertEqual("#6f5f96", constants["C_border_unfocused"])

    def test_wallpaper_is_offered_by_the_background_picker(self):
        xml = (OVERLAY / "usr/share/mate-background-properties"
                        / "spaced-linux.xml").read_text(encoding="utf-8")
        self.assertIn("/usr/share/backgrounds/spaced/glass.jpg", xml)

    def test_switch_theme_gives_glass_a_translucent_terminal(self):
        script = SWITCH_SCRIPT.read_text(encoding="utf-8")
        self.assertRegex(script, r"win7\|win7-aero-dark\|glass\)")

    def test_glass_opacity_rules_stay_readable(self):
        module = load_opacity_module()
        self.assertEqual(list(GLASS_RULES), list(module.GLASS_RULES))
        for match, value in module.GLASS_RULES:
            self.assertGreaterEqual(value, 75, f"{match} below the readable bound")


class GlassCompositorRuleTests(unittest.TestCase):
    """Run the shipped script in a scratch HOME and read the rules back."""

    @classmethod
    def setUpClass(cls):
        try:
            import compizconfig  # noqa: F401
        except ImportError:
            raise unittest.SkipTest("compizconfig bindings are not installed")

    def scratch_env(self, scratch):
        env = dict(os.environ)
        env.update({
            "HOME": scratch,
            "XDG_CONFIG_HOME": os.path.join(scratch, "config"),
            "XDG_CACHE_HOME": os.path.join(scratch, "cache"),
            "XDG_DATA_HOME": os.path.join(scratch, "data"),
            "GSETTINGS_BACKEND": "memory",
        })
        return env

    def compiz_call(self, scratch, code, stdin=""):
        return subprocess.run([sys.executable, "-c", code], input=stdin,
                              env=self.scratch_env(scratch),
                              capture_output=True, text=True, check=True)

    def seed_rules(self, scratch, rules):
        code = """
import json, sys
import compizconfig
rules = json.load(sys.stdin)
context = compizconfig.Context()
screen = context.Plugins["obs"].Screens[0]
screen["opacity_matches"].Value = [match for match, value in rules]
screen["opacity_values"].Value = [value for match, value in rules]
context.Write()
"""
        self.compiz_call(scratch, code, stdin=json.dumps(rules))

    def read_state(self, scratch):
        code = """
import json
import compizconfig
context = compizconfig.Context()
screen = context.Plugins["obs"].Screens[0]
state = {
    "rules": [[match, value] for match, value in zip(
        screen["opacity_matches"].Value, screen["opacity_values"].Value)],
    "blur_enabled": bool(context.Plugins["blur"].Enabled),
    "animation_enabled": bool(context.Plugins["animation"].Enabled),
}
print(json.dumps(state))
"""
        result = self.compiz_call(scratch, code)
        return json.loads(result.stdout.strip().splitlines()[-1])

    def run_script(self, scratch, theme_id):
        result = subprocess.run(
            [sys.executable, str(OPACITY_SCRIPT), theme_id],
            env=self.scratch_env(scratch), capture_output=True, text=True)
        self.assertEqual(0, result.returncode, result.stderr)

    def test_glass_rules_apply_and_leaving_glass_removes_only_them(self):
        with tempfile.TemporaryDirectory() as scratch:
            self.seed_rules(scratch, [("class=Foo", 50)] + list(GLASS_RULES))
            self.run_script(scratch, "glass")
            state = self.read_state(scratch)
            self.assertIn(["class=Foo", 50], state["rules"],
                          "a user rule must survive the Glass switch")
            for match, value in GLASS_RULES:
                self.assertIn([match, value], state["rules"])
            self.assertTrue(state["blur_enabled"], "Glass needs the blur plugin")

            self.run_script(scratch, "linux-dark")
            state = self.read_state(scratch)
            self.assertIn(["class=Foo", 50], state["rules"],
                          "a user rule must survive leaving Glass")
            for match, value in GLASS_RULES:
                self.assertNotIn([match, value], state["rules"],
                                 "leaving Glass must remove its own rules")
            self.assertFalse(state["blur_enabled"],
                             "another theme restores the blur default")


class GlassContrastToolTests(unittest.TestCase):
    """The screenshot measurement must report real ink, not a decile average.

    A decile mean blends the text with the frosted surface and understates the
    ratio whenever the text is a small part of the crop, which is exactly the
    case the Glass shot is in.
    """

    @staticmethod
    def write_image(path, background, ink, rows):
        from PIL import Image, ImageDraw

        image = Image.new("RGB", (400, 200), background)
        draw = ImageDraw.Draw(image)
        for index in range(rows):
            draw.text((12, 12 + index * 18),
                      "Readable glass text 0123456789", fill=ink)
        image.save(path)

    def measure(self, path):
        return subprocess.run(
            [sys.executable, str(GLASS_CONTRAST), str(path), "0", "0", "400", "200"],
            capture_output=True, text=True)

    @unittest.skipUnless(importlib.util.find_spec("PIL"), "needs Pillow")
    def test_readable_ink_is_reported_above_the_threshold(self):
        with tempfile.TemporaryDirectory() as scratch:
            path = Path(scratch) / "readable.png"
            self.write_image(path, (28, 20, 40), (230, 224, 242), 6)
            result = self.measure(path)
            self.assertEqual(0, result.returncode, result.stdout + result.stderr)
            ratio = float(re.search(r"-> ([0-9.]+):1", result.stdout).group(1))
            self.assertGreaterEqual(ratio, 4.5, result.stdout)

    @unittest.skipUnless(importlib.util.find_spec("PIL"), "needs Pillow")
    def test_dim_ink_is_reported_below_the_threshold(self):
        with tempfile.TemporaryDirectory() as scratch:
            path = Path(scratch) / "dim.png"
            self.write_image(path, (40, 36, 48), (70, 66, 78), 6)
            result = self.measure(path)
            self.assertEqual(1, result.returncode,
                             "dim ink must not pass: " + result.stdout)


if __name__ == "__main__":
    unittest.main()