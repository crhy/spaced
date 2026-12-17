"""The attached (maximized) titlebar must carry the same glass as the focused
one, in every Spaced theme (#477, #474).

mate-panel docks a maximized window's titlebar against the panel edge, and
metacity paints it from titlebar_fill_attached_focused.  When that draw op
falls back to the opaque entire_background fill, the titlebar reads as a
solid band while the rest of the frame stays translucent - the "only partly
transparent" bar rhY saw on Spaced Clear (#477) and the "plain opaque light
frames" on Windows 7 Light (#474).  Every theme's attached bar therefore
repeats its own focused titlebar glass, highlight included.

Windows 7 Light and Windows 7 Dark must keep the same translucent frame
treatment (#474): both are translucent themes with identical decoration
opacity, and the legacy metacity-theme-1 fallback wears Aero glass blue
instead of plain white.
"""
import importlib.machinery
import importlib.util
import re
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
OVERLAY = ROOT / "overlays"
THEME_ROOT = OVERLAY / "usr/share/themes"
BIN = OVERLAY / "usr/local/bin"


def load_opacity_module():
    loader = importlib.machinery.SourceFileLoader(
        "spaced_theme_opacity", str(BIN / "spaced-theme-opacity"))
    spec = importlib.util.spec_from_loader("spaced_theme_opacity", loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


def draw_ops_body(text, name):
    match = re.search(rf'<draw_ops name="{name}">(.*?)</draw_ops>', text, re.S)
    return match.group(1) if match else None


class AttachedTitlebarGlassTests(unittest.TestCase):
    def metacity_files(self):
        paths = sorted(THEME_ROOT.glob("Spaced-*/metacity-1/metacity-theme-3.xml"))
        self.assertGreaterEqual(len(paths), 16, "no Spaced metacity themes found")
        return paths

    def test_attached_titlebar_is_not_the_opaque_background_fill(self):
        for path in self.metacity_files():
            text = path.read_text(encoding="utf-8")
            body = draw_ops_body(text, "titlebar_fill_attached_focused")
            self.assertIsNotNone(body, f"{path.parts[-3]} attached fill")
            with self.subTest(theme=path.parts[-3]):
                self.assertNotIn("entire_background", body,
                                 "attached titlebar fell back to the opaque fill")

    def test_attached_titlebar_repeats_the_focused_glass(self):
        for path in self.metacity_files():
            text = path.read_text(encoding="utf-8")
            focused = draw_ops_body(text, "titlebar_fill_focused")
            attached = draw_ops_body(text, "titlebar_fill_attached_focused")
            self.assertIsNotNone(focused, f"{path.parts[-3]} focused fill")
            self.assertIsNotNone(attached, f"{path.parts[-3]} attached fill")
            with self.subTest(theme=path.parts[-3]):
                self.assertEqual(focused, attached,
                                 "attached titlebar must carry the focused glass")


class Win7TranslucentParityTests(unittest.TestCase):
    def setUp(self):
        self.opacity = load_opacity_module()

    def test_both_win7_themes_are_translucent_with_the_same_frame_opacity(self):
        for theme_id in ("win7", "win7-aero-dark"):
            with self.subTest(theme=theme_id):
                self.assertIn(theme_id, self.opacity.TRANSLUCENT_THEME_IDS)
                self.assertNotIn(theme_id, self.opacity.FROSTED_THEME_IDS)
        # A plain translucent theme keeps Win7's clearer 0.64/0.54 either way.
        self.assertEqual((0.64, 0.54),
                         self.opacity.frame_opacity(True, False, False))

    def test_win7_light_legacy_titlebar_is_aero_glass_blue(self):
        text = (THEME_ROOT / "Spaced-Win7/metacity-1/metacity-theme-1.xml").read_text(
            encoding="utf-8")
        body = draw_ops_body(text, "titlebar_gradient")
        self.assertIsNotNone(body, "titlebar_gradient")
        colors = re.findall(r'<color value="(#[0-9a-f]{6})"/>', body)
        self.assertEqual(2, len(colors), "focused gradient needs two stops")
        for color in colors:
            with self.subTest(color=color):
                self.assertNotIn(color, ("#ffffff", "#ececec"),
                                 "legacy titlebar is plain white, not Aero glass")
                self.assertGreater(int(color[3:5], 16), int(color[1:3], 16),
                                   "glass blue must dominate red")


if __name__ == "__main__":
    unittest.main()