"""Spaced Clear glass proof (#466, task r1262t): the Win7 Aero vocabulary the
frame ships.  The proof is a schematic composite (scripts/render-theme-proof.
py), not a live GTK/Metacity render, so the checks are pixel measurements on
the shipped PNGs plus a guard that the metacity theme carries the same gloss
the proof draws.

Geometry mirrors scripts/render-theme-proof.py at 1x: a 1280x720 scene, a
460x260 window frame centred horizontally at y = 0.30 * height, a 34 px
titlebar whose top third is the glass highlight band.
"""

import re
import sys
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

# dont_write_bytecode keeps overlays free of __pycache__ pollution, which
# check.sh rejects as bytecode leaking into the image.
sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parents[1]
PROOF = ROOT / "docs" / "themes" / "spaced-clear-glass"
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

    def test_the_metacity_theme_carries_the_same_gloss(self):
        # The proof draws the metacity titlebar_glass_highlight vocabulary;
        # the theme must ship it (the fade and the bright top edge) on the focused,
        # unfocused and attached titlebars.
        text = METACITY.read_text(encoding="utf-8")
        highlight = re.search(
            r'<draw_ops name="titlebar_glass_highlight">(.*?)</draw_ops>',
            text, re.S)
        self.assertIsNotNone(highlight, "titlebar_glass_highlight draw_ops")
        ops = highlight.group(1)
        self.assertRegex(ops, r'<gradient type="vertical" x="0" y="0" width="width" height="height">')
        # One continuous fade (#499): no block or streak that ends inside the titlebar.
        self.assertNotIn("<rectangle", ops)
        self.assertEqual(ops.count("<line"), 1)
        self.assertIn('x1="0" y1="0" x2="width" y2="0"', ops)
        for fill in ("titlebar_fill_focused", "titlebar_fill_unfocused",
                     "titlebar_fill_attached_focused"):
            body = re.search(
                rf'<draw_ops name="{fill}">(.*?)</draw_ops>', text, re.S)
            self.assertIsNotNone(body, fill)
            with self.subTest(fill=fill):
                self.assertIn('<include name="titlebar_glass_highlight" />',
                              body.group(1))
        # The light 1 px inner border over the dark outer border.
        for border in ("border_focused", "rounded_border_focused"):
            body = re.search(
                rf'<draw_ops name="{border}">(.*?)</draw_ops>', text, re.S)
            self.assertIsNotNone(body, border)
            with self.subTest(border=border):
                self.assertIn('<rectangle color="#545454"', body.group(1))


if __name__ == "__main__":
    unittest.main()