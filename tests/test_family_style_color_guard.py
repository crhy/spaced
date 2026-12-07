"""Offline, in-process guards for the Spaced app-family colour primitives.

overlays/usr/lib/spaced-linux/spaced_family_style.py is the single set of colour
tokens the GPU Manager and Sound Manager share (FAMILY-LOOK.md). None of its
colour/palette primitives had a single assertion pinning a number they produce
(_hex, css_colour, rgba, lightness, _lin, _status_colour, pill_fill_and_text and
active_tab_fill_and_text had zero refs in tests/, and the only
relative_luminance/contrast_ratio names there are local defs in other tests).

These tests import the module the same way test_sound_manager.py does and pin the
concrete output of every primitive, so the tokens and the WCAG maths can never
drift. Pure and offline: no GTK theme, network or device is touched, and the
module itself is not edited.
"""

from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "overlays/usr/lib/spaced-linux"))

import spaced_family_style as family  # noqa: E402


def _assert_tuple(test, got, expected, places=6):
    test.assertEqual(len(got), len(expected))
    for g, e in zip(got, expected):
        test.assertAlmostEqual(g, e, places=places)


class HexTests(unittest.TestCase):
    """_hex: '#rrggbb' / 'rrggbb' -> 0-1 float (r,g,b), leading '#' optional."""

    def test_known_dark_window_value(self):
        got = family._hex("#0b1220")
        _assert_tuple(self, got,
                      (0x0b / 255, 0x12 / 255, 0x20 / 255))
        self.assertAlmostEqual(got[0], 0.043137254901960784)
        self.assertAlmostEqual(got[1], 0.07058823529411765)
        self.assertAlmostEqual(got[2], 0.12549019607843137)

    def test_hash_prefixed_and_bare_match(self):
        self.assertEqual(family._hex("#0b1220"), family._hex("0b1220"))
        self.assertEqual(family._hex("#ffffff"), (1.0, 1.0, 1.0))
        self.assertEqual(family._hex("000000"), (0.0, 0.0, 0.0))


class CssColourTests(unittest.TestCase):
    """css_colour: (r,g,b) floats -> '#rrggbb' with each channel clamped."""

    def test_pure_black_and_white(self):
        self.assertEqual(family.css_colour((0.0, 0.0, 0.0)), "#000000")
        self.assertEqual(family.css_colour((1.0, 1.0, 1.0)), "#ffffff")

    def test_out_of_range_clamps_to_byte_boundaries(self):
        # r -> 0 (00), g -> clamped to 1 (ff), b -> 0.5 -> round(127.5) = 128 (80).
        self.assertEqual(family.css_colour((-0.5, 2.0, 0.5)), "#00ff80")

    def test_rounds_to_nearest_byte(self):
        self.assertEqual(family.css_colour((0x11 / 255, 0x1a / 255, 0x2e / 255)),
                         "#111a2e")


class RgbaTests(unittest.TestCase):
    """rgba: clamps to byte but passes the alpha through verbatim."""

    def test_alpha_passed_through_verbatim(self):
        self.assertEqual(family.rgba((0.0, 0.0, 0.0), 0.18),
                         "rgba(0,0,0,0.18)")

    def test_channels_clamped_alpha_untouched(self):
        self.assertEqual(family.rgba((-0.5, 2.0, 0.5), 0.42),
                         "rgba(0,255,128,0.42)")


class MixTests(unittest.TestCase):
    """mix: linear blend of base towards target by amount, elementwise."""

    def test_amount_zero_returns_base(self):
        self.assertEqual(family.mix((0.2, 0.4, 0.6), (0.8, 0.8, 0.8), 0.0),
                         (0.2, 0.4, 0.6))

    def test_amount_one_returns_target(self):
        self.assertEqual(family.mix((0.2, 0.4, 0.6), (0.8, 0.8, 0.8), 1.0),
                         (0.8, 0.8, 0.8))

    def test_amount_half_is_midpoint(self):
        _assert_tuple(self,
                      family.mix((0.2, 0.4, 0.6), (0.8, 0.8, 0.8), 0.5),
                      (0.5, 0.6, 0.7))


class LightnessTests(unittest.TestCase):
    """lightness: 0.299r + 0.587g + 0.114b; dark tokens read < 0.5."""

    def test_white_black_and_dark_token(self):
        self.assertAlmostEqual(family.lightness((1.0, 1.0, 1.0)), 1.0)
        self.assertEqual(family.lightness((0.0, 0.0, 0.0)), 0.0)
        self.assertLess(family.lightness(family._hex("#0b1220")), 0.5)

    def test_formula(self):
        got = family.lightness((0.2, 0.4, 0.6))
        self.assertAlmostEqual(got, 0.299 * 0.2 + 0.587 * 0.4 + 0.114 * 0.6)


class LinTests(unittest.TestCase):
    """_lin: sRGB -> linear, x/12.92 at or below 0.0392, else gamma."""

    def test_zero_is_zero(self):
        self.assertEqual(family._lin(0.0), 0.0)

    def test_below_threshold_uses_linear_division(self):
        x = 0.03  # <= 0.0392
        self.assertAlmostEqual(family._lin(x), x / 12.92)

    def test_above_threshold_uses_gamma(self):
        x = 0.5  # > 0.0392
        self.assertAlmostEqual(family._lin(x), ((x + 0.055) / 1.055) ** 2.4)


class RelativeLuminanceTests(unittest.TestCase):
    """relative_luminance: 0.2126r + 0.7152g + 0.0722b over _lin channels."""

    def test_white_is_one_black_is_zero(self):
        self.assertAlmostEqual(family.relative_luminance((1.0, 1.0, 1.0)), 1.0)
        self.assertEqual(family.relative_luminance((0.0, 0.0, 0.0)), 0.0)


class ContrastRatioTests(unittest.TestCase):
    """contrast_ratio: WCAG (max(l)+.05)/(min(l)+.05), symmetric, 1..21."""

    def test_black_over_white_is_21(self):
        self.assertAlmostEqual(
            family.contrast_ratio((0.0, 0.0, 0.0), (1.0, 1.0, 1.0)), 21.0)

    def test_identical_colours_is_one(self):
        self.assertAlmostEqual(
            family.contrast_ratio((0.3, 0.3, 0.3), (0.3, 0.3, 0.3)), 1.0)

    def test_symmetric(self):
        a, b = family._hex("#0b1220"), family._hex("#e6ecf5")
        self.assertAlmostEqual(family.contrast_ratio(a, b),
                               family.contrast_ratio(b, a))


class PaletteTokensTests(unittest.TestCase):
    """palette_for + the navy DARK / white LIGHT window and card tokens."""

    def test_palette_for_selects_dark_or_light(self):
        self.assertIs(family.palette_for(True), family.DARK)
        self.assertIs(family.palette_for(False), family.LIGHT)

    def test_dark_window_is_navy_not_grey(self):
        _assert_tuple(self, family.palette_for(True).window,
                      family._hex("#0b1220"))
        r, g, b = family.palette_for(True).window
        self.assertLess(r, 0.5)
        self.assertLess(g, 0.5)
        self.assertLess(b, 0.5)
        # navy: blue dominates red, so it is not a grey.
        self.assertGreater(b, r)

    def test_light_card_is_white(self):
        self.assertEqual(family.palette_for(False).card, (1.0, 1.0, 1.0))

    def test_bg_and_meter_track_properties(self):
        for pal in (family.DARK, family.LIGHT):
            self.assertEqual(pal.bg, pal.window)
            self.assertEqual(pal.meter_track, pal.track)


class StatusColourTests(unittest.TestCase):
    """_status_colour maps each kind to the matching palette token."""

    def test_all_kinds_map_to_palette(self):
        for pal in (family.DARK, family.LIGHT):
            self.assertEqual(family._status_colour(pal, "ok"), pal.ok)
            self.assertEqual(family._status_colour(pal, "warn"), pal.warn)
            self.assertEqual(family._status_colour(pal, "ai"), pal.ai)
            self.assertEqual(family._status_colour(pal, "off"), pal.off)
            self.assertEqual(family._status_colour(pal, "games"), pal.accent)


class PillFillTests(unittest.TestCase):
    """pill_fill_and_text: card tinted 18% toward the status colour, text kept."""

    def test_fill_is_18_percent_tint_and_text_is_palette_text(self):
        for pal in (family.DARK, family.LIGHT):
            for kind in family.PILL_KINDS:
                fill, text = family.pill_fill_and_text(pal, kind)
                status = family._status_colour(pal, kind)
                _assert_tuple(self, fill,
                              family.mix(pal.card, status, 0.18))
                self.assertEqual(text, pal.text)


class ActiveTabTests(unittest.TestCase):
    """active_tab_fill_and_text: white text on the darker accent_ink fill."""

    def test_fill_accent_ink_text_white(self):
        for pal in (family.DARK, family.LIGHT):
            fill, text = family.active_tab_fill_and_text(pal)
            self.assertEqual(fill, pal.accent_ink)
            self.assertEqual(text, (1.0, 1.0, 1.0))


class ContrastPairsTests(unittest.TestCase):
    """contrast_pairs: exactly 6 pairs, each clearing WCAG 4.5 via the module."""

    def test_exactly_six_pairs(self):
        for pal in (family.DARK, family.LIGHT):
            pairs = family.contrast_pairs(pal)
            self.assertEqual(len(pairs), 6)
            names = [p[0] for p in pairs]
            self.assertEqual(names,
                             ["tab-active"] +
                             ["pill-" + k for k in family.PILL_KINDS])

    def test_every_pair_clears_wcag_45(self):
        for pal in (family.DARK, family.LIGHT):
            for name, text, fill in family.contrast_pairs(pal):
                ratio = family.contrast_ratio(text, fill)
                self.assertGreaterEqual(
                    ratio, 4.5,
                    "%s: %.2f < 4.5" % (name, ratio))


if __name__ == "__main__":
    unittest.main()
