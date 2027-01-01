"""The default Spaced theme's window frame (#466, #499): one even pane of clear
glass with the application, big crisp buttons, the same on a 4K screen. See
docs/dev/THEME-POLISH.md; scripts/render-desktop-live.sh photographs the result."""

import importlib.machinery
import importlib.util
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

import numpy as np
from PIL import Image

# dont_write_bytecode keeps overlays free of __pycache__ pollution, which
# check.sh rejects as bytecode leaking into the image.
sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parents[1]
SHARE = ROOT / "overlays" / "usr" / "share"
SCALER = ROOT / "overlays/usr/lib/spaced-linux/spaced-window-frame-scale"
OPACITY = ROOT / "overlays/usr/local/bin/spaced-theme-opacity"
METACITY = ROOT / "overlays" / "usr" / "share" / "themes" / "Spaced-Clear" / \
    "metacity-1" / "metacity-theme-3.xml"


class SpacedClearGlassTests(unittest.TestCase):
    def draw_ops(self, name):
        body = re.search(rf'<draw_ops name="{name}">(.*?)</draw_ops>',
                         METACITY.read_text(encoding="utf-8"), re.S)
        self.assertIsNotNone(body, name)
        return body.group(1)

    def test_the_titlebar_is_one_even_sheet_in_the_menu_bar_colour(self):
        # rhY, 2026-12-22: the whole window glassy, no fade. Frame and
        # application read as one pane.
        css = (METACITY.parents[1] / "gtk-3.0/gtk.css").read_text(encoding="utf-8")
        menubar = re.search(r"menubar_bg_color (#\w+);", css).group(1)
        for state in ("focused", "attached_focused", "unfocused"):
            with self.subTest(state=state):
                ops = self.draw_ops(f"titlebar_fill_{state}")
                self.assertNotIn('type="vertical"', ops)
                self.assertEqual(re.findall(r'<rectangle color="(#\w+)"', ops), [menubar])

    def test_the_frame_never_depends_on_the_gtk_theme(self):
        # The decorator can start before it knows the GTK theme. gtk:custom()
        # colours then gave white borders and an unreadable title.
        text = re.sub(r"<!--.*?-->", "", METACITY.read_text(encoding="utf-8"), flags=re.S)
        self.assertNotIn("gtk:", text)

    def test_hidpi_scales_the_drawing_and_uses_the_themes_own_glyphs(self):
        with tempfile.TemporaryDirectory() as home:
            subprocess.run([sys.executable, "-B", str(SCALER), "--scale", "2", "--themes",
                            str(SHARE / "themes"), "--assets",
                            str(SHARE / "spaced-themes/hidpi-2x"), "--home", home], check=True, timeout=60)
            variant = Path(home) / ".themes/Spaced-Clear/metacity-1"
            text = (variant / "metacity-theme-3.xml").read_text(encoding="utf-8")
            self.assertIn('name="PxHair" value="2"', text)
            glyphs = list(METACITY.parent.glob("*.png"))
            self.assertEqual(len(glyphs), 24)
            for glyph in glyphs:
                with Image.open(glyph) as small, Image.open(variant / glyph.name) as large:
                    self.assertEqual(large.width, 2 * small.width, glyph.name)

    def test_the_buttons_are_easy_to_hit(self):
        text = METACITY.read_text(encoding="utf-8")
        geometry = {name: body for name, body in re.findall(
            r'<frame_geometry name="(\w+)"[^>]*[^/]>(.*?)</frame_geometry>', text, re.S)}
        value = lambda name, key: int(re.search(  # noqa: E731
            rf'name="{key}" value="(\d+)"', geometry[name]).group(1))
        self.assertGreaterEqual(value("normal", "button_width"), 36)
        self.assertGreaterEqual(value("normal", "button_height"), 28)
        # Maximized, Close reaches the corner of the screen.
        self.assertEqual(value("max", "right_titlebar_edge"), 0)
        self.assertEqual(value("max", "right_width"), 0)

    def opacity_tool(self):
        loader = importlib.machinery.SourceFileLoader("spaced_theme_opacity_glass", str(OPACITY))
        module = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
        loader.exec_module(module)
        return module

    def test_the_window_in_use_is_nearly_solid_and_the_others_clear(self):
        # rhY, 2027-01-01: the current window less clear, the others as they were.
        tool = self.opacity_tool()
        hyprspaced = dict(tool.HYPRLAND_RULES)
        for blur, others in ((True, 76), (False, 84)):
            rules, focus = dict(tool.clear_rules(blur)), tool.focus_settings(blur)
            self.assertEqual(rules.keys(), hyprspaced.keys())
            self.assertEqual((focus["windows_start"], focus["windows_count"], focus["max_opacity"]), (1, 1, 100))
            for match in tool.HYPRLAND_CLASS_MATCHES:
                self.assertIn(match, focus["window_match"])
                self.assertGreaterEqual(rules[match], 90, match)
                self.assertAlmostEqual(rules[match] * focus["min_opacity"] / 100, others, delta=0.6)
                self.assertLess(others, hyprspaced[match], match)

    def test_only_spaced_s_own_trailfocus_is_changed(self):
        tool = self.opacity_tool()

        class Setting:
            Value = "default"

            def Reset(self):
                self.Value = "default"

        def context(enabled):
            plugin = SimpleNamespace(Enabled=enabled, Screen={name: Setting() for name in tool.focus_settings(True)})
            return plugin, SimpleNamespace(Plugins={"trailfocus": plugin})

        with tempfile.TemporaryDirectory() as config:
            tool.CONFIG_DIR, tool.FOCUS_MARKER = config, config + "/marker"
            plugin, ours = context(False)
            tool.set_focus_glass(ours, True, True)
            self.assertTrue(plugin.Enabled)
            self.assertEqual(plugin.Screen["min_opacity"].Value, 83)
            tool.set_focus_glass(ours, True, False)   # applied again, now without blur
            self.assertEqual(plugin.Screen["min_opacity"].Value, 89)
            tool.set_focus_glass(ours, False, True)
            self.assertFalse(plugin.Enabled)
            self.assertEqual(plugin.Screen["min_opacity"].Value, "default")
            plugin, users = context(True)
            for wanted in (True, False):
                tool.set_focus_glass(users, wanted, True)
                self.assertTrue(plugin.Enabled)
                self.assertEqual(plugin.Screen["min_opacity"].Value, "default")

    def test_inactive_frames_recede(self):
        # rhY, 2026-12-22: inactive windows a bit more translucent.
        active, inactive = self.opacity_tool().frame_opacity(True, True, clear=True)
        self.assertGreaterEqual(active - inactive, 0.2)

    def test_the_decorator_does_not_fade_the_pane(self):
        text = OPACITY.read_text(encoding="utf-8")
        self.assertIn('"marco-theme-active-shade-opacity", False)', text)
        self.assertIn('"marco-theme-shade-opacity", False)', text)

    def test_a_maximized_window_offers_restore(self):
        styles = re.findall(r'<frame_style name="(normal_max\w*)"(.*?)</frame_style>',
                            METACITY.read_text(encoding="utf-8"), re.S)
        self.assertTrue(styles)
        for name, body in styles:
            self.assertNotIn('draw_ops="maximize_', body, name)
            self.assertIn('draw_ops="unmaximize_', body, name)

    def test_the_focused_buttons_stand_out(self):
        def brightest(name):
            with Image.open(METACITY.parent / name) as glyph:
                return np.asarray(glyph.convert("RGBA").convert("RGBa"))[..., 0].max()
        for button in ("close", "maximize", "minimize", "unmaximize"):
            self.assertGreater(int(brightest(f"{button}_focused_normal.png")),
                               int(brightest(f"{button}_unfocused.png")) + 50, button)


if __name__ == "__main__":
    unittest.main()
