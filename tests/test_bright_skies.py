"""Task r1262s: the bright blue skies, a sky without a horizon and
the Spaced Clear glass.  The pixel assertions need an image library, so
this file uses Pillow (as tests/test_sound_manager.py already does) and
numpy (as the skybox renderers do) for the per-column statistics.

The sky tests read the shipped 16k primaries - the pictures the cube loads
on a desktop that can hold them - and the metrics match the 8k siblings
(verified 2026-12-12).  "Mean hue" is the hue of the upper half's mean RGB:
per-pixel hues over white cloud are undefined, and the mean-RGB hue is what
the eye reads as the sky's colour (circular mean hues measured 2026-12-12
sit within 3 degrees of these and stay under 225 too).
"""

import hashlib
import importlib.machinery
import importlib.util
import json
import math
import re
import subprocess
import sys
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

# dont_write_bytecode keeps overlays free of __pycache__ pollution, which
# check.sh rejects as bytecode leaking into the image.
sys.dont_write_bytecode = True

# The 16k skyboxes are 134 MP; Pillow's decompression-bomb guard would
# reject them, so lift it for these reads.
Image.MAX_IMAGE_PIXELS = None

ROOT = Path(__file__).resolve().parents[1]
OVERLAY = ROOT / "overlays"
BIN = OVERLAY / "usr/local/bin"
REGISTRY = OVERLAY / "usr/share/spaced-themes/themes.json"
SKYBOX = OVERLAY / "usr/share/backgrounds/spaced/skybox"
CLEAR_GTK = OVERLAY / "usr/share/themes/Spaced-Clear/gtk-3.0/gtk.css"

# The four sky themes whose skydome is a still picture now (task r1262s
# 3c): rhY wants the higher-resolution sky without the slow rotation.
STILL_SKY_THEMES = ("winxp", "win7", "win7-aero-dark", "hyprspaced")
SKYBOXES = {
    "winxp": "winxp-clouds.jpg",
    "win7": "win7-clouds.jpg",
    "win7-aero-dark": "win7-dark-moonlit.jpg",
    "hyprspaced": "hyprspaced-cavity.jpg",
}

# Measured with Pillow over roman-carina-nebula.jpg on 2026-12-12: the mean
# RGB of the whole wallpaper, which is what a translucent frame averages
# over across a typical window.
CARINA_MEAN_RGB = (98, 88, 94)

_images = {}


def load_rgb(path):
    """The picture as a float RGB array, decoded once per path."""
    if path not in _images:
        _images[path] = np.asarray(Image.open(path).convert("RGB"),
                                   dtype=np.float64)
    return _images[path]


def region_mean_hsv(im, row_start, row_stop):
    """HSV of the mean RGB of rows [row_start, row_stop) of an array."""
    mean = im[row_start:row_stop].reshape(-1, 3).mean(axis=0)
    hue, saturation, value = _rgb_to_hsv(mean)
    return hue, saturation, value


def _rgb_to_hsv(rgb):
    r, g, b = (channel / 255 for channel in rgb)
    high, low = max(r, g, b), min(r, g, b)
    delta = high - low
    if delta == 0:
        return 0.0, 0.0, high
    if high == r:
        hue = (g - b) / delta
    elif high == g:
        hue = 2 + (b - r) / delta
    else:
        hue = 4 + (r - g) / delta
    hue = (hue / 6) % 1
    return hue * 360, delta / high, high


def luma(im):
    return im @ np.array([0.299, 0.587, 0.114])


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


def load_opacity_helper(module_name):
    """Load the extensionless spaced-theme-opacity helper (same technique as
    the other tests; dont_write_bytecode keeps the overlay free of .pyc)."""
    loader = importlib.machinery.SourceFileLoader(
        module_name, str(BIN / "spaced-theme-opacity"))
    spec = importlib.util.spec_from_loader(module_name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


def wm_rgb(color):
    return [int(color[index:index + 2], 16) for index in (1, 3, 5)]


class BrightSkiesTests(unittest.TestCase):
    """The bright blue day skies for Windows XP and Windows 7 Light (task
    r1262s 3/3b), a sky without a horizon, the Spaced Clear glass
    titles, and the 16k/8k picture policy of 3c."""

    @classmethod
    def setUpClass(cls):
        cls.themes = {theme["id"]: theme
                      for theme in json.loads(REGISTRY.read_text(
                          encoding="utf-8"))["themes"]}

    def test_winxp_sky_is_a_bright_blue_day(self):
        im = load_rgb(SKYBOX / "winxp-clouds.jpg")
        height = im.shape[0]
        hue, saturation, value = region_mean_hsv(im, 0, height // 2)
        # The upper half reads as a saturated mid-blue day sky (190-225
        # degrees), not a washed-out grey. White clouds are part of the mean.
        self.assertGreaterEqual(hue, 190)
        self.assertLessEqual(hue, 225)
        self.assertGreaterEqual(saturation, 0.4)
        self.assertGreaterEqual(value, 0.6)

    def test_win7_sky_is_a_bright_blue_day(self):
        im = load_rgb(SKYBOX / "win7-clouds.jpg")
        height = im.shape[0]
        hue, saturation, value = region_mean_hsv(im, 0, height // 2)
        self.assertGreaterEqual(hue, 190)
        self.assertLessEqual(hue, 225)
        self.assertGreaterEqual(saturation, 0.4)
        self.assertGreaterEqual(value, 0.6)

    def small(self, theme_id):
        """The 2k picture: enough to see a horizon, and quick to read."""
        return load_rgb(SKYBOX / SKYBOXES[theme_id].replace(".jpg", "-2k.jpg"))

    def test_the_sky_has_no_horizon(self):
        # rhY, 2027-01-01: "just blue sky and clouds, not the strange
        # reflection style". The pictures had a line all round at half height,
        # with the sky upside down below it: across it they changed 2.6 to 3.7
        # times as much as nearby, now at most 1.3 times.
        for theme_id in ("winxp", "win7", "win7-aero-dark"):
            light = luma(self.small(theme_id))
            change = np.abs(light[12:] - light[:-12]).mean(axis=1)
            middle = len(light) // 2
            with self.subTest(theme=theme_id):
                self.assertLess(change[middle - 16:middle + 4].max(),
                                2 * np.median(change[middle - 120:middle + 120]))

    def test_the_horizon_band_is_blue_sky_and_cloud(self):
        # The horizon band is what the cube shows most: it must be blue sky
        # with white cloud, not grey haze.  The moonlit sky keeps its night
        # grade, so this check is for the two day skies only.
        for theme_id in ("winxp", "win7"):
            im = load_rgb(SKYBOX / SKYBOXES[theme_id])
            height = im.shape[0]
            hue, saturation, _value = region_mean_hsv(
                im, int(height * 0.45), int(height * 0.55))
            with self.subTest(theme=theme_id):
                self.assertGreaterEqual(hue, 190)
                self.assertLessEqual(hue, 225)
                self.assertGreaterEqual(saturation, 0.3)

    def test_there_is_one_moon(self):
        # The mirrored half had a second one, and both stood in a dark ring.
        light = luma(load_rgb(SKYBOX / "win7-dark-moonlit-4k.jpg"))
        rows, cols = np.nonzero(light > 200)
        row, col = int(np.median(rows)), int(np.median(cols))
        disc = (np.abs(rows - row) < 40) & (np.abs(cols - col) < 40)
        self.assertGreater(disc.sum(), 30)
        self.assertLess((~disc).sum(), 10)  # a bright star at most
        away = np.hypot(*np.ogrid[-90:91, -90:91])
        around = light[row - 90:row + 91, col - 90:col + 91]
        ring = around[(away > 35) & (away < 60)].mean()
        self.assertGreater(ring, 0.85 * around[away > 80].mean())

    def test_the_bottom_is_not_a_mirror_of_the_top(self):
        for theme_id in ("winxp", "win7", "win7-aero-dark"):
            light = np.diff(luma(self.small(theme_id)), axis=1)  # the clouds' edges
            half = len(light) // 2
            lower, upper = light[half:].ravel(), light[:half][::-1].ravel()
            with self.subTest(theme=theme_id):
                self.assertLess(np.corrcoef(lower, upper)[0, 1], 0.5)

    def test_spaced_clear_glass_titles_clear_4_5_1_over_carina(self):
        # The default theme is one clear pane (#499), so the title is
        # see-through as well, and the opacity of the frame and that of the
        # application multiply. It must still read over the Carina wallpaper.
        module = load_opacity_helper("spaced_theme_opacity_bright_skies")
        frame_xml = (CLEAR_GTK.parents[1] / "metacity-1/metacity-theme-3.xml").read_text(encoding="utf-8")
        title = re.search(r'name="C_title_focused" value="(#\w+)"', frame_xml).group(1)
        pane = re.search(r'name="titlebar_fill_focused">\s*<rectangle color="(#\w+)"', frame_xml).group(1)
        for blur in (False, True):
            alpha = (module.frame_opacity(True, True, clear=True)[0]
                     * module.CLEAR_GLASS_IN_USE[blur] / 100)
            title_seen, pane_seen = (
                "#" + "".join(f"{round(alpha * channel + (1 - alpha) * wall):02x}"
                              for channel, wall in zip(wm_rgb(color), CARINA_MEAN_RGB))
                for color in (title, pane))
            with self.subTest(blur=blur):
                self.assertGreaterEqual(contrast(title_seen, pane_seen), 4.5)

    def test_spaced_space_skybox_is_untouched(self):
        # rhY: "The Spaced one is perfect though, let's leave that skybox as
        # is."  Byte-identical to origin/main's copy.
        rel = "overlays/usr/share/backgrounds/spaced/skybox/spaced-space.jpg"
        try:
            base = subprocess.run(["git", "show", f"origin/main:{rel}"],
                                  capture_output=True, check=True).stdout
        except (OSError, subprocess.CalledProcessError):
            self.skipTest("git history unavailable")
        here = hashlib.sha256((SKYBOX / "spaced-space.jpg").read_bytes()).hexdigest()
        self.assertEqual(hashlib.sha256(base).hexdigest(), here)

    def test_the_four_sky_themes_are_still_pictures(self):
        # rhY 2026-12-12: "Maybe the skyboxes should be higher res and not
        # animated? The Spaced one is perfect though, let's leave that
        # skybox as is."
        for theme_id in STILL_SKY_THEMES:
            entry = self.themes[theme_id]
            with self.subTest(theme=theme_id):
                self.assertFalse(entry["skydome_animated"])
                self.assertEqual(f"/usr/share/backgrounds/spaced/skybox/{SKYBOXES[theme_id]}",
                                 entry["skydome_image"])
        # rhY 2027-01-01: Hyprland has the same sky as HyprSpaced.
        for key in ("skydome_image", "skydome_animated"):
            self.assertEqual(self.themes["hyprland"][key], self.themes["hyprspaced"][key])
        self.assertTrue(self.themes["spaced-clear"]["skydome_animated"])
        self.assertEqual("/usr/share/backgrounds/spaced/skybox/spaced-space.jpg",
                         self.themes["spaced-clear"]["skydome_image"])

    def test_every_skybox_ships_16k_and_8k(self):
        # One 16384x8192 picture plus its 8192x4096 fall-back sibling for
        # each of the four still skyboxes (task r1262s 3c).
        for theme_id, name in SKYBOXES.items():
            primary = SKYBOX / name
            sibling = SKYBOX / (Path(name).stem + "-8k.jpg")
            with self.subTest(theme=theme_id):
                self.assertTrue(primary.is_file(), name)
                self.assertTrue(sibling.is_file(), sibling.name)
                self.assertEqual((16384, 8192), Image.open(primary).size)
                self.assertEqual((8192, 4096), Image.open(sibling).size)


if __name__ == "__main__":
    unittest.main()