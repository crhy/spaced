"""Menus draw their own glass where the original has it (#619).

Brhysk paints tinted panes in an alpha window; Compiz blurs behind them. A
whole-window opacity rule would also fade the text, so Windows 7 has none.
"""
import importlib.machinery
import importlib.util
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "overlays/usr/local/bin/spaced-theme-opacity"
THEMES = ROOT / "overlays/usr/share/themes"


def load():
    # Loading a script from the overlay must not leave bytecode in the image.
    sys.dont_write_bytecode = True
    loader = importlib.machinery.SourceFileLoader("spaced_theme_opacity", str(SCRIPT))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


class MenuGlassTests(unittest.TestCase):
    def test_windows_7_menu_is_not_faded_as_a_whole(self):
        self.assertNotIn("class=Brisk-menu", dict(load().WIN7_RULES))

    def test_glass_originals_get_blur(self):
        glass = load().GLASS_MENU_THEME_IDS
        for theme in ("win7", "win7-aero-dark", "win11-light", "win11-dark", "macos", "ubuntu",
                      "android"):
            self.assertIn(theme, glass)
        for theme in ("winxp", "mint", "win311", "geoworks"):
            self.assertNotIn(theme, glass)

    def test_translucent_panes_only_under_a_compositor(self):
        # Without a compositor an alpha background would draw over black.
        for theme, layout in (("Spaced-Win7", "win7"), ("Spaced-Win11-Light", "win11"),
                              ("Spaced-Win11-Dark", "win11"), ("Spaced-MacOS", "macos"),
                              ("Spaced-Ubuntu", "ubuntu"), ("Spaced-Android", "android")):
            css = (THEMES / theme / "gtk-3.0/gtk.css").read_text(encoding="utf-8")
            with self.subTest(theme=theme):
                self.assertIn(f"window.brisk-menu.brisk-layout.{layout}.composited {{", css)
                opaque = css.split(f"window.brisk-menu.brisk-layout.{layout} {{", 1)[1].split("}", 1)[0]
                self.assertNotIn("rgba(", opaque.split("background-color:", 1)[1].split(";", 1)[0])

    def test_both_windows_7_themes_draw_a_flat_white_program_list(self):
        # Aero Dark once inherited its own boxed buttons in the white pane.
        for theme in ("Spaced-Win7", "Spaced-Win7Aero-Dark"):
            css = (THEMES / theme / "gtk-3.0/gtk.css").read_text(encoding="utf-8")
            with self.subTest(theme=theme):
                self.assertIn("window.brisk-menu.brisk-layout.win7 .apps-list button.flat", css)
                self.assertIn("window.brisk-menu.brisk-layout.win7 box#layout-start-left", css)


if __name__ == "__main__":
    unittest.main()
