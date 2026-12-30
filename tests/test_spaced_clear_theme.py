"""Spaced Clear (#466): the neutral clear-glass theme that is the default for
new users and installs — Hyprland-style translucent panel and Brisk menu in
pure greys, the Roman Carina Nebula wallpaper, and its own skybox."""

import json
import math
import os
import re
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

# The helper scripts have no .py suffix; dont_write_bytecode keeps the overlay
# free of __pycache__ pollution, which check.sh rejects as leaked bytecode.
sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parents[1]
OVERLAY = ROOT / "overlays"
THEME_ROOT = OVERLAY / "usr/share/themes"
ICON_ROOT = OVERLAY / "usr/share/icons"
BIN = OVERLAY / "usr/local/bin"
REGISTRY = OVERLAY / "usr/share/spaced-themes/themes.json"
SCHEMA_OVERRIDE = (OVERLAY / "usr/share/glib-2.0/schemas"
                   / "90_spaced-linux.gschema.override")
MONITOR = BIN / "spaced-theme-monitor"
WALLPAPERS = ("/usr/share/backgrounds/spaced/roman-carina-nebula.jpg",
              "/usr/share/backgrounds/spaced/roman-orion-nebula.jpg")

# The decorative palette must stay hue-free; only the semantic feedback
# colours (info/warning/question/error/success) are allowed to carry hue.
NEUTRAL_DECORATIONS = (
    "theme_bg_color", "theme_fg_color", "theme_base_color",
    "theme_selected_bg_color", "theme_tooltip_bg_color",
    "titlebar_bg_color", "menubar_bg_color", "toolbar_bg_color",
    "menu_bg_color", "panel_bg_color", "tab_checked_color",
    "osd_base", "link_color", "link_visited_color", "wm_bg",
    "wm_title_focused", "wm_title_unfocused", "light_shadow", "dark_shadow",
)


def relative_luminance(color):
    channels = [int(color[index:index + 2], 16) / 255 for index in (1, 3, 5)]
    channels = [value / 12.92 if value <= 0.04045
                else math.pow((value + 0.055) / 1.055, 2.4)
                for value in channels]
    return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2]


def contrast(first, second):
    light, dark = sorted((relative_luminance(first), relative_luminance(second)),
                         reverse=True)
    return (light + 0.05) / (dark + 0.05)


def is_grey(color):
    if len(color) == 4:
        color = "#" + "".join(channel * 2 for channel in color[1:])
    return color[1] == color[3] == color[5]


def load_opacity_helper(module_name):
    import importlib.machinery
    import importlib.util
    loader = importlib.machinery.SourceFileLoader(
        module_name, str(BIN / "spaced-theme-opacity"))
    spec = importlib.util.spec_from_loader(module_name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


class SpacedClearThemeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.themes = {theme["id"]: theme
                      for theme in json.loads(REGISTRY.read_text(encoding="utf-8"))["themes"]}

    def test_registry_entry_is_the_default_theme(self):
        entry = self.themes["spaced-clear"]
        self.assertEqual("Spaced", entry["name"])
        self.assertEqual("Spaced-Clear", entry["gtk_theme"])
        self.assertEqual(WALLPAPERS[0], entry["wallpaper"])
        self.assertEqual("spaced-linux", entry["panel_layout"])
        self.assertEqual("bottom", entry["panel_position"])
        self.assertEqual(30, entry["panel_size"])
        self.assertEqual("#161616", entry["panel_color"])
        self.assertEqual(40000, entry["panel_opacity"])
        self.assertTrue(entry["panel_dark"])
        self.assertFalse(entry["cairo_dock"])
        self.assertTrue(entry["dark"])
        self.assertEqual("/usr/share/backgrounds/spaced/skybox/spaced-space.jpg",
                         entry["skydome_image"])
        self.assertTrue(entry["skydome_animated"])
        self.assertEqual(["spaced-clear"],
                         [theme["id"] for theme in self.themes.values()
                          if theme.get("default") is True])

    def test_theme_assets_exist(self):
        theme_root = THEME_ROOT / "Spaced-Clear"
        for relative in ("index.theme", "gtk-2.0/gtkrc", "gtk-3.0/gtk.css",
                         "gtk-3.0/index.theme", "metacity-1/index.theme",
                         "metacity-1/metacity-theme-1.xml",
                         "metacity-1/metacity-theme-3.xml", "preview.png"):
            with self.subTest(relative=relative):
                self.assertTrue((theme_root / relative).is_file(), relative)
        icon = ICON_ROOT / "Spaced-Icons-Clear" / "index.theme"
        self.assertTrue(icon.is_file())
        self.assertIn("Name=Spaced Clear folder icons", icon.read_text(encoding="utf-8"))

    def test_palette_is_neutral_grey(self):
        css = (THEME_ROOT / "Spaced-Clear/gtk-3.0/gtk.css").read_text(encoding="utf-8")
        defined = dict(re.findall(r"@define-color\s+(\w+)\s+(#[0-9a-fA-F]{3,6})\s*;", css))
        for name in NEUTRAL_DECORATIONS:
            with self.subTest(color=name):
                self.assertIn(name, defined)
                self.assertTrue(is_grey(defined[name]), f"{name} is {defined[name]}")
        gtkrc = (THEME_ROOT / "Spaced-Clear/gtk-2.0/gtkrc").read_text(encoding="utf-8")
        for color in re.findall(r"#[0-9a-fA-F]{3,6}", gtkrc):
            with self.subTest(gtkrc=color):
                self.assertTrue(is_grey(color), f"gtk-2 palette leaks hue: {color}")
        for name in ("metacity-theme-1.xml", "metacity-theme-3.xml"):
            metacity = (THEME_ROOT / "Spaced-Clear/metacity-1" / name).read_text(encoding="utf-8")
            for color in re.findall(r"#[0-9a-fA-F]{3,6}", metacity):
                with self.subTest(metacity=name, color=color):
                    self.assertTrue(is_grey(color), f"{name} leaks hue: {color}")

    def test_no_foreign_theme_identity_leaks(self):
        theme_root = THEME_ROOT / "Spaced-Clear"
        files = [theme_root / "index.theme", theme_root / "gtk-2.0/gtkrc",
                 theme_root / "gtk-3.0/gtk.css"]
        files += [theme_root / "metacity-1" / name
                  for name in ("metacity-theme-1.xml", "metacity-theme-3.xml")]
        for path in files:
            text = path.read_text(encoding="utf-8").lower()
            with self.subTest(path=path.name):
                self.assertNotIn("violet", text)
                self.assertNotIn("hypr", text)

    def test_panel_text_clears_4_5_1_over_both_roman_wallpapers(self):
        # Measured with Pillow on 2026-12-12: the brightest pixel in the
        # bottom 60 rows of both Roman wallpapers — the strip the 30 px panel
        # covers on a 1080p screen — is a saturated star: (255,255,255) for
        # Carina, (254,255,255) for Orion. X11 has no colour management, so
        # MATE blends the panel over the wallpaper in sRGB space; the
        # composited background must keep >= 4.5:1 against the white panel
        # text even on that worst pixel.
        entry = self.themes["spaced-clear"]
        self.assertEqual("#ffffff", (THEME_ROOT / "Spaced-Clear/gtk-3.0/gtk.css")
                         .read_text(encoding="utf-8")
                         .split("@define-color panel_fg_color ")[1].split(";")[0])
        panel = [int(entry["panel_color"][index:index + 2], 16) for index in (1, 3, 5)]
        alpha = entry["panel_opacity"] / 65535
        for worst in ((255, 255, 255), (254, 255, 255)):
            blended = tuple(round(alpha * panel_channel + (1 - alpha) * pixel)
                            for panel_channel, pixel in zip(panel, worst))
            blended_hex = "#" + "".join(f"{channel:02x}" for channel in blended)
            with self.subTest(worst=worst):
                self.assertGreaterEqual(contrast("#ffffff", blended_hex), 4.5)

    def test_both_roman_wallpapers_are_catalogued(self):
        catalog = (OVERLAY / "usr/share/mate-background-properties"
                   / "spaced-linux.xml").read_text(encoding="utf-8")
        for wallpaper in WALLPAPERS:
            with self.subTest(wallpaper=wallpaper):
                self.assertIn(wallpaper, catalog)
                self.assertTrue((OVERLAY / "usr/share/backgrounds/spaced"
                                 / Path(wallpaper).name).is_file())

    def test_new_user_defaults_come_from_the_schema_override(self):
        override = SCHEMA_OVERRIDE.read_text(encoding="utf-8")
        self.assertIn("gtk-theme='Spaced-Clear'", override)
        self.assertIn("icon-theme='Spaced-Icons-Clear'", override)
        self.assertIn("theme='Spaced-Clear'", override)
        self.assertIn(f"picture-filename='{WALLPAPERS[0]}'", override)
        self.assertIn(f"picture-uri='file://{WALLPAPERS[0]}'", override)
        self.assertEqual(2, override.count("primary-color='#161616'"))

    def test_skybox_is_equirectangular_8k_and_small(self):
        skybox = OVERLAY / "usr/share/backgrounds/spaced/skybox/spaced-space.jpg"
        self.assertTrue(skybox.is_file())
        # 2:1 equirectangular so the cube's skydome maps it without stretch.
        data = skybox.read_bytes()
        index = 2
        while index + 1 < len(data):
            if data[index] != 0xFF:
                index += 1
                continue
            marker = data[index + 1]
            if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7,
                          0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                height, width = struct.unpack(">HH", data[index + 5:index + 9])
                self.assertEqual((8192, 4096), (width, height))
                break
            index += 2
        else:
            self.fail(f"{skybox}: no JPEG frame header")
        self.assertLess(skybox.stat().st_size, 6 * 1024 * 1024)

    def test_skybox_credit_names_the_svs_source(self):
        credits = (OVERLAY / "usr/share/backgrounds/spaced/skybox"
                   / "CREDITS.md").read_text(encoding="utf-8")
        self.assertIn("Scientific Visualization Studio", credits)
        self.assertIn("https://svs.gsfc.nasa.gov/4851", credits)
        self.assertIn("Gaia DR2", credits)


class SpacedClearDefaultProfileTests(unittest.TestCase):
    """Task 1b: a fresh profile gets Spaced Clear and the Carina wallpaper;
    an existing profile keeps its theme and wallpaper. The monitor runs in
    isolation (disposable registry, stubbed switcher/palette, fake gsettings)
    exactly like the supervision tests in test_desktop_reliability.py."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.state = Path(self.temp.name)
        self.bin = self.state / "bin"
        self.bin.mkdir()
        self.script = self.state / "spaced-theme-monitor"
        self.env = dict(os.environ, HOME=str(self.state),
                        XDG_CONFIG_HOME=str(self.state / "config"),
                        XDG_RUNTIME_DIR=str(self.state),
                        TEST_STATE=str(self.state),
                        PATH=f"{self.bin}:{os.environ['PATH']}")
        for name, body in (
            ("logger", "exit 0"),
            ("pgrep", "exit 1"),
            # #646: the monitor follows its keys with one dconf watch; ending
            # the stream lets the monitor exit, as the gsettings monitor did.
            ("dconf", 'case "$1" in watch) exit 0 ;; *) exit 1 ;; esac'),
        ):
            path = self.bin / name
            path.write_text("#!/bin/bash\n" + body + "\n")
            path.chmod(0o755)
        (self.bin / "gsettings").write_text(
            "#!/bin/bash\n"
            "case \"$1 $2 $3\" in\n"
            "  \"get org.mate.interface gtk-theme\") cat \"$TEST_STATE/current-gtk\" ;;\n"
            "  \"get org.mate.interface icon-theme\") cat \"$TEST_STATE/current-icon\" ;;\n"
            "  \"get org.mate.Marco.general theme\") cat \"$TEST_STATE/current-window\" ;;\n"
            "  \"get org.mate.background picture-filename\") cat \"$TEST_STATE/current-wallpaper\" ;;\n"
            "  \"monitor \"*) exit 0 ;;\n"
            "  \"set \"*) printf '%s\\n' \"$*\" >> \"$TEST_STATE/settings-writes\" ;;\n"
            "  *) exit 1 ;;\n"
            "esac\n")
        (self.bin / "gsettings").chmod(0o755)
        registry = self.state / "themes.json"
        registry.write_text(json.dumps({"themes": [
            {"id": "spaced-clear", "gtk_theme": "Spaced-Clear"},
            {"id": "hyprspaced", "gtk_theme": "Spaced-HyprSpaced"},
        ]}), encoding="utf-8")
        for name, log in (("spaced-switch-theme", "switch-calls"),
                          ("spaced-theme-palette", "palette-calls")):
            path = self.bin / name
            path.write_text("#!/bin/bash\nprintf \"%s\\n\" \"$*\" >> "
                            f"\"$TEST_STATE/{log}\"\n", encoding="utf-8")
            path.chmod(0o755)
        self.script.write_text(
            MONITOR.read_text(encoding="utf-8")
            .replace('THEMES_JSON="/usr/share/spaced-themes/themes.json"',
                     f'THEMES_JSON="{registry}"')
            .replace("/usr/local/bin/spaced-switch-theme",
                     str(self.bin / "spaced-switch-theme"))
            .replace("/usr/local/bin/spaced-theme-palette",
                     str(self.bin / "spaced-theme-palette")),
            encoding="utf-8")
        self.script.chmod(0o755)

    def _run(self):
        return subprocess.run(["bash", str(self.script)], env=self.env,
                              capture_output=True, text=True, timeout=30)

    def _lines(self, name):
        path = self.state / name
        return path.read_text(encoding="utf-8").splitlines() if path.exists() else []

    def test_a_fresh_profile_gets_spaced_clear(self):
        # No saved state: dconf serves the schema override's defaults, so the
        # login sequence applies the new default theme and rewrites nothing.
        (self.state / "current-gtk").write_text("'Spaced-Clear'\n")
        (self.state / "current-icon").write_text("'Spaced-Icons-Clear'\n")
        (self.state / "current-window").write_text("'Spaced-Clear'\n")
        (self.state / "current-wallpaper").write_text(f"'{WALLPAPERS[0]}'\n")
        result = self._run()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self._lines("switch-calls"), ["spaced-clear --login"])
        self.assertEqual(self._lines("settings-writes"), [])

    def test_an_existing_profile_keeps_its_theme_and_wallpaper(self):
        state_dir = self.state / "config" / "spaced"
        state_dir.mkdir(parents=True)
        saved = {"gtk-theme": "'Spaced-HyprSpaced'",
                 "icon-theme": "'Spaced-Icons-HyprSpaced'",
                 "window-theme": "'Spaced-HyprSpaced'",
                 "wallpaper": "'/usr/share/backgrounds/spaced/spaced-oxidized-s-nebula.jpg'"}
        for name, value in saved.items():
            (state_dir / name).write_text(value + "\n")
        (self.state / "current-gtk").write_text(saved["gtk-theme"] + "\n")
        (self.state / "current-icon").write_text(saved["icon-theme"] + "\n")
        (self.state / "current-window").write_text(saved["window-theme"] + "\n")
        (self.state / "current-wallpaper").write_text(saved["wallpaper"] + "\n")
        result = self._run()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self._lines("settings-writes"), [
            "set org.mate.interface gtk-theme 'Spaced-HyprSpaced'",
            "set org.mate.interface icon-theme 'Spaced-Icons-HyprSpaced'",
            "set org.mate.Marco.general theme 'Spaced-HyprSpaced'",
            f"set org.mate.background picture-filename {saved['wallpaper']}",
        ])
        self.assertEqual(self._lines("switch-calls"), ["hyprspaced --login"])


class SpacedClearGlassTests(unittest.TestCase):
    def test_opacity_helper_treats_spaced_clear_as_frosted_and_translucent(self):
        module = load_opacity_helper("spaced_theme_opacity_spaced_clear")
        self.assertIn("spaced-clear", module.TRANSLUCENT_THEME_IDS)
        self.assertIn("spaced-clear", module.FROSTED_THEME_IDS)

    def test_weak_gpu_4k_fallback_applies_to_spaced_clear_like_hyprland(self):
        # The blur is only turned off for weak integrated GPUs at 4K; the
        # rule is theme-independent, so Spaced Clear inherits Hyprland's
        # fallback by being in the frosted set.
        module = load_opacity_helper("spaced_theme_opacity_spaced_clear_blur")
        self.assertIn("spaced-clear", module.FROSTED_THEME_IDS)
        self.assertFalse(module.blur_on_weak_gpu([], 3840))
        self.assertFalse(module.blur_on_weak_gpu(None, 3840))


if __name__ == "__main__":
    unittest.main()