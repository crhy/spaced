"""Every Spaced theme's window frame and chrome (#499, #502): generated from one
template, easy to hit, the same quality at 1x and 2x, consistent inside. The
rules are in docs/dev/THEME-POLISH.md."""
import importlib.util
import json
import re
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ElementTree
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
SHARE = ROOT / "overlays/usr/share"
THEMES = SHARE / "themes"
SCALER = ROOT / "overlays/usr/lib/spaced-linux/spaced-window-frame-scale"
sys.dont_write_bytecode = True


def load_generator():
    spec = importlib.util.spec_from_file_location(
        "render_window_frames", ROOT / "scripts/render-window-frames.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def frame_text(theme):
    return (THEMES / theme / "metacity-1/metacity-theme-3.xml").read_text(encoding="utf-8")


def palette(theme):
    css = (THEMES / theme / "gtk-3.0/gtk.css").read_text(encoding="utf-8")
    return dict(re.findall(r"@define-color\s+(\w+)\s+(#[0-9a-fA-F]{3,6})\s*;", css))


def luminance(color):
    digits = color.lstrip("#")
    if len(digits) == 3:
        digits = "".join(digit * 2 for digit in digits)
    channels = [int(digits[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    channels = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2]


def contrast(first, second):
    light, dark = sorted((luminance(first), luminance(second)), reverse=True)
    return (light + 0.05) / (dark + 0.05)


class WindowFrameTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.generator = load_generator()
        cls.frames = cls.generator.FRAMES

    def test_every_theme_has_a_frame_and_it_is_the_generated_one(self):
        shipped = {path.parent.name for path in THEMES.glob("Spaced-*/metacity-1")}
        self.assertEqual(shipped, set(self.frames))
        for theme, _look in self.frames.items():
            with self.subTest(theme=theme):
                self.assertEqual(frame_text(theme), self.generator.frame_xml(theme),
                                 "regenerate with scripts/render-window-frames.py")
                ElementTree.fromstring(frame_text(theme))

    def test_no_frame_depends_on_the_gtk_theme(self):
        for theme, _look in self.frames.items():
            with self.subTest(theme=theme):
                text = re.sub(r"<!--.*?-->", "", frame_text(theme), flags=re.S)
                self.assertNotIn("gtk:", text)

    def test_the_titles_can_be_read(self):
        for theme, look in self.frames.items():
            with self.subTest(theme=theme):
                for state, bar in enumerate((look["bar"], look["bar2"])):
                    wanted = 2.5 if state else 4.5      # an inactive title may be faint
                    middle = bar[len(bar) // 2]
                    self.assertGreaterEqual(contrast(look["title"][state], middle), wanted)

    def test_a_dark_or_light_frame_joins_the_menu_bar(self):
        # A flat titlebar in the menu bar's own tone must be exactly its colour.
        for theme, look in self.frames.items():
            with self.subTest(theme=theme):
                if len(look["bar"]) > 1 or "frame" in look:
                    continue
                menubar = palette(theme).get("theme_bg_color")
                if menubar and contrast(look["bar"][0], menubar) < 1.35:
                    self.assertEqual(look["bar"][0], menubar.lower())

    def test_the_buttons_are_crisp_and_fit_their_hitbox_at_both_scales(self):
        with tempfile.TemporaryDirectory() as home:
            subprocess.run([sys.executable, "-B", str(SCALER), "--scale", "2", "--themes", str(THEMES),
                            "--assets", str(SHARE / "spaced-themes/hidpi-2x"), "--home", home,
                            "--export-root", f"{home}/none"], check=True, timeout=60)
            for theme, look in self.frames.items():
                with self.subTest(theme=theme):
                    scaled = Path(home) / ".themes" / theme / "metacity-1"
                    text = (scaled / "metacity-theme-3.xml").read_text(encoding="utf-8")
                    self.assertIn('<distance name="button_width" value="72"/>', text)
                    self.assertIn('name="PxHair" value="2"', text)
                    for button in self.generator.BUTTONS:
                        for state in self.generator.STATES:
                            name = f"{button}_{state}.png"
                            with Image.open(THEMES / theme / "metacity-1" / name) as small, \
                                    Image.open(scaled / name) as large:
                                self.assertEqual(large.size, (2 * small.width, 2 * small.height))
                                self.assertLessEqual(small.width, 36)
                                self.assertLessEqual(small.height, 28)

    def test_corners_keep_their_shape_on_a_hidpi_screen(self):
        # Marco cuts a corner of value r along a circle of radius r + sqrt(r),
        # and does not scale it: at 2x the corners were half the size they
        # should be and the drawn outline missed them.
        with tempfile.TemporaryDirectory() as home:
            subprocess.run([sys.executable, "-B", str(SCALER), "--scale", "2", "--themes", str(THEMES),
                            "--assets", str(SHARE / "spaced-themes/hidpi-2x"), "--home", home,
                            "--export-root", f"{home}/none"], check=True, timeout=60)
            for theme, look in self.frames.items():
                with self.subTest(theme=theme):
                    if not look["radius"]:
                        self.assertIn('rounded_top_left="false"', frame_text(theme))
                        continue
                    for text in (frame_text(theme), (Path(home) / ".themes" / theme / "metacity-1"
                                                     / "metacity-theme-3.xml").read_text(encoding="utf-8")):
                        cut = int(re.search(r'name="normal"[^>]*rounded_top_left="(\d+)"', text).group(1))
                        drawn = int(re.search(r'name="PxCorner" value="(\d+)"', text).group(1))
                        self.assertLessEqual(abs(cut + cut ** 0.5 - drawn), 1.0)


class ThemeConsistencyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.themes = json.loads((SHARE / "spaced-themes/themes.json").read_text(encoding="utf-8"))["themes"]
        cls.overrides = (THEMES / "Spaced-Dark/gtk-3.0/spaced-overrides.css").read_text(encoding="utf-8")

    def test_edge_lines_stay_soft(self):
        # dark_shadow draws the lines beside scrollbars and tabs. Black in the
        # light theme and near-white in the dark glass themes cut hard lines
        # across Caja and Pluma.
        for theme in self.themes:
            colors = palette(theme["gtk_theme"])
            with self.subTest(theme=theme["id"]):
                self.assertLessEqual(contrast(colors["dark_shadow"], colors["theme_bg_color"]), 3.2)

    def test_the_panel_is_one_surface(self):
        # Without a picture or colour of the user's own, the panel window and
        # each applet plug paint the panel colour, and nothing between them does.
        for rule, value in ((r"\.background\.gnome-panel-menu-bar:not\(\.mate-custom-panel-background\)", "@panel_bg_color"),
                            (r"#PanelPlug:not\(\.mate-custom-panel-background\)", "@panel_bg_color"),
                            (r"\.gnome-panel-menu-bar > grid", "transparent")):
            with self.subTest(rule=rule):
                self.assertRegex(self.overrides, rule + r" \{\s*background-color: " + value)

    def test_watchers_do_not_run_out(self):
        # Appearance Preferences lists only themes it can watch.
        name = "etc/sysctl.d/70-spaced-watchers.conf"
        text = (ROOT / "overlays" / name).read_text(encoding="utf-8")
        self.assertRegex(text, r"(?m)^fs\.inotify\.max_user_instances = 1024$")
        self.assertIn(name, (ROOT / "scripts/iso/build-local-packages.sh").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
