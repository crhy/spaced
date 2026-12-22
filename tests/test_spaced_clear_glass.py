"""Spaced Clear glass proof (#466, task r1262t): the Win7 Aero vocabulary the
frame ships.  The proof is a schematic composite (scripts/render-theme-proof.
py), not a live GTK/Metacity render, so the checks are pixel measurements on
the shipped PNGs plus a guard that the metacity theme carries the same gloss
the proof draws.

Geometry mirrors scripts/render-theme-proof.py at 1x: a 1280x720 scene, a
460x260 window frame centred horizontally at y = 0.30 * height, a 34 px
titlebar whose top third is the glass highlight band.
"""

import importlib.machinery
import importlib.util
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

# dont_write_bytecode keeps overlays free of __pycache__ pollution, which
# check.sh rejects as bytecode leaking into the image.
sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parents[1]
PROOF = ROOT / "docs" / "themes" / "spaced-clear-glass"
SHARE = ROOT / "overlays" / "usr" / "share"
SCALER = ROOT / "overlays/usr/lib/spaced-linux/spaced-window-frame-scale"
METACITY = ROOT / "overlays" / "usr" / "share" / "themes" / "Spaced-Clear" / \
    "metacity-1" / "metacity-theme-3.xml"

# The proof scene geometry (scripts/render-theme-proof.py at 1x).
SCENE_W, SCENE_H = 1280, 720
FRAME_W, FRAME_H = 460, 260
X0 = (SCENE_W - FRAME_W) // 2
Y0 = int(SCENE_H * 0.30)
TITLE_H = 34


def load_proof(variant):
    """A shipped proof PNG as a float RGB array."""
    path = PROOF / f"spaced-clear-{variant}-1x.png"
    return np.asarray(Image.open(path).convert("RGB"), dtype=np.float64)


class GlassProofTests(unittest.TestCase):
    def test_titlebar_top_band_reads_brighter_than_the_bottom(self):
        # Win7 Aero glass: light from above fades out over the titlebar, so
        # the top rows read clearly brighter than the bottom rows (task
        # r1262t, rhY: the frame must "look like Windows 7 glass").
        after = load_proof("after")
        self.assertEqual((SCENE_H, SCENE_W, 3), after.shape)
        top = after[Y0:Y0 + 7, X0:X0 + FRAME_W].mean()
        bottom = after[Y0 + TITLE_H - 6:Y0 + TITLE_H, X0:X0 + FRAME_W].mean()
        self.assertGreaterEqual(top - bottom, 18)

    def test_the_titlebar_has_no_seam(self):
        # Issue #499: a hard edge a third of the way down made the frame look
        # like two frames. Below the top edge no row may jump from the last.
        column = load_proof("after")[Y0 + 3:Y0 + TITLE_H, X0 + 200:X0 + 340].mean(axis=(1, 2))
        self.assertLessEqual(np.abs(np.diff(column)).max(), 5)

    def test_the_frame_gloss_changed_the_titlebar(self):
        # The before/after proofs must differ visibly on the titlebar: the
        # gloss is not a subtle tweak (task r1262t).
        before = load_proof("before")
        after = load_proof("after")
        crop_before = before[Y0:Y0 + TITLE_H, X0:X0 + FRAME_W]
        crop_after = after[Y0:Y0 + TITLE_H, X0:X0 + FRAME_W]
        rmse = float(np.sqrt(((crop_after - crop_before) ** 2).mean())) / 255
        self.assertGreaterEqual(rmse, 0.04)

    def draw_ops(self, name):
        body = re.search(rf'<draw_ops name="{name}">(.*?)</draw_ops>',
                         METACITY.read_text(encoding="utf-8"), re.S)
        self.assertIsNotNone(body, name)
        return body.group(1)

    def test_every_titlebar_is_one_fade_into_the_menu_bar(self):
        # One continuous fade (#499) that ends in the colour of the menu bar
        # below it, so the frame and the application read as one piece.
        css = (METACITY.parents[1] / "gtk-3.0/gtk.css").read_text(encoding="utf-8")
        menubar = re.search(r"menubar_bg_color (#\w+);", css).group(1)
        for state in ("focused", "attached_focused", "unfocused"):
            with self.subTest(state=state):
                ops = self.draw_ops(f"titlebar_fill_{state}")
                self.assertEqual(ops.count("<gradient"), 1)
                self.assertIn('type="vertical" x="0" y="0" width="width" height="height"', ops)
                self.assertNotIn("<rectangle", ops)
                stops = [int(stop, 16) for stop in re.findall(r'value="#(\w\w)', ops)]
                self.assertEqual(stops, sorted(stops, reverse=True))
                self.assertEqual(re.findall(r'value="(#\w+)"', ops)[-1], menubar)

    def test_the_frame_never_depends_on_the_gtk_theme(self):
        # The decorator can start before it knows the GTK theme. gtk:custom()
        # colours then gave white borders and an unreadable title.
        text = re.sub(r"<!--.*?-->", "", METACITY.read_text(encoding="utf-8"), flags=re.S)
        self.assertNotIn("gtk:", text)

    def test_the_drawn_corner_matches_the_clipped_corner(self):
        text = METACITY.read_text(encoding="utf-8")
        corner = re.search(r'name="PxCorner" value="(\d+)"', text).group(1)
        for geometry in ("normal", "normal_unfocused"):
            self.assertRegex(text, rf'<frame_geometry name="{geometry}"[^>]*'
                             rf'rounded_top_left="{corner}" rounded_top_right="{corner}"')

    def test_hidpi_scales_the_drawing_and_uses_the_themes_own_glyphs(self):
        with tempfile.TemporaryDirectory() as home:
            subprocess.run([sys.executable, "-B", str(SCALER), "--scale", "2", "--themes",
                            str(SHARE / "themes"), "--assets",
                            str(SHARE / "spaced-themes/hidpi-2x"), "--home", home,
                            "--export-root", f"{home}/none"], check=True, timeout=60)
            variant = Path(home) / ".themes/Spaced-Clear/metacity-1"
            text = (variant / "metacity-theme-3.xml").read_text(encoding="utf-8")
            self.assertIn('name="PxCorner" value="16"', text)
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

    def test_inactive_frames_recede(self):
        # rhY, 2026-12-22: inactive windows a bit more translucent.
        loader = importlib.machinery.SourceFileLoader(
            "spaced_theme_opacity_glass", str(ROOT / "overlays/usr/local/bin/spaced-theme-opacity"))
        module = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
        loader.exec_module(module)
        for blur in (False, True):
            active, inactive = module.frame_opacity(True, True, blur, "spaced-clear")
            _, others = module.frame_opacity(True, True, blur, "hyprland")
            self.assertLess(inactive, others)
            self.assertGreaterEqual(active - inactive, 0.15)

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
