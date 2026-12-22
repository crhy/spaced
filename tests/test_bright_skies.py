"""Task r1262s: the bright blue skies, the cloud-sea lower hemisphere and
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


def column_stddev(im, row_start, row_stop):
    """The mean over columns of the per-column vertical stddev of luma over
    rows [row_start, row_stop): a smeared hemisphere (the horizon row
    dragged straight down) scores near zero, a cloud sea scores high."""
    luma = (0.299 * im[..., 0] + 0.587 * im[..., 1]
            + 0.114 * im[..., 2])
    return float(luma[row_start:row_stop].std(axis=0).mean())


def vertical_gradient(im, row_start, row_stop):
    """The mean absolute vertical gradient of luma over rows
    [row_start, row_stop): the band's high-frequency edge content - a soft
    cloud-top field scores low, jagged stalactites score high (task r1262u)."""
    luma = (0.299 * im[..., 0] + 0.587 * im[..., 1]
            + 0.114 * im[..., 2])
    return float(np.abs(np.diff(luma[row_start:row_stop], axis=0)).mean())


def _connected_components(mask):
    """The 8-connected components of a boolean mask as lists of (row, col)."""
    height, width = mask.shape
    seen = np.zeros_like(mask, dtype=bool)
    components = []
    for start_y, start_x in zip(*np.nonzero(mask)):
        if seen[start_y, start_x]:
            continue
        stack = [(start_y, start_x)]
        seen[start_y, start_x] = True
        cells = []
        while stack:
            row, col = stack.pop()
            cells.append((row, col))
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    ny, nx = row + dy, col + dx
                    if (0 <= ny < height and 0 <= nx < width
                            and mask[ny, nx] and not seen[ny, nx]):
                        seen[ny, nx] = True
                        stack.append((ny, nx))
        components.append(cells)
    return components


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
    r1262s 3/3b), the cloud-sea lower hemisphere, the Spaced Clear glass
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
        # degrees), not a washed-out grey.
        self.assertGreaterEqual(hue, 190)
        self.assertLessEqual(hue, 225)
        self.assertGreaterEqual(saturation, 0.45)
        self.assertGreaterEqual(value, 0.6)

    def test_win7_sky_is_a_bright_blue_day(self):
        im = load_rgb(SKYBOX / "win7-clouds.jpg")
        height = im.shape[0]
        hue, saturation, value = region_mean_hsv(im, 0, height // 2)
        self.assertGreaterEqual(hue, 190)
        self.assertLessEqual(hue, 225)
        self.assertGreaterEqual(saturation, 0.45)
        self.assertGreaterEqual(value, 0.6)

    def test_the_lower_hemisphere_is_a_cloud_sea_not_a_smear(self):
        # The Poly Haven "Pure Sky" HDRIs have no ground; the renderer used
        # to drag the horizon row straight down, so in the cube the skybox
        # "stopped halfway down" into grey vertical streaks (rhY's screenshot
        # 2026-12-12).  The lower half is now a sea of clouds seen from
        # above: every column varies vertically.  win7-dark-moonlit.jpg
        # keeps its night grade but got the same fix.
        for theme_id in ("winxp", "win7", "win7-aero-dark"):
            im = load_rgb(SKYBOX / SKYBOXES[theme_id])
            height = im.shape[0]
            with self.subTest(theme=theme_id):
                self.assertGreaterEqual(
                    column_stddev(im, int(height * 0.55), int(height * 0.95)),
                    8.0)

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

    def test_no_second_sun_below_the_horizon(self):
        # The cloud-sea underside is lit by the sky, not by a second sun:
        # the brightest 0.1% of the whole picture all sits in the upper
        # half.  The moonlit sky's stars used to leak past the glare blank
        # onto the underside (task r1262t, rhY: "no second sun").
        for theme_id in ("winxp", "win7", "win7-aero-dark"):
            im = load_rgb(SKYBOX / SKYBOXES[theme_id])
            height = im.shape[0]
            luma = (0.299 * im[..., 0] + 0.587 * im[..., 1]
                    + 0.114 * im[..., 2])
            threshold = np.percentile(luma, 99.9)
            above = luma >= threshold
            below = above[height // 2:].sum() / max(above.sum(), 1)
            with self.subTest(theme=theme_id):
                self.assertEqual(0.0, below)

    def test_the_lower_hemisphere_is_not_a_mirror_of_the_upper(self):
        # The underside used to be the upper half dragged down - a mirror
        # with the sun in the wrong place.  A sea of cloud tops seen from
        # above has its own structure, so the correlation between the lower
        # half and the vertically flipped upper half is weak (task r1262t).
        for theme_id in ("winxp", "win7", "win7-aero-dark"):
            im = load_rgb(SKYBOX / SKYBOXES[theme_id])
            height = im.shape[0]
            luma = (0.299 * im[..., 0] + 0.587 * im[..., 1]
                    + 0.114 * im[..., 2])
            lower = luma[height // 2:].ravel()
            upper = luma[:height // 2][::-1].ravel()
            a = lower - lower.mean()
            b = upper - upper.mean()
            ncc = float((a * b).sum() / np.sqrt((a * a).sum() * (b * b).sum()))
            with self.subTest(theme=theme_id):
                self.assertLess(ncc, 0.5)

    def test_the_lower_band_has_no_strong_vertical_edges(self):
        # Kloofendal's cumulus re-elevated below the horizon used to read as
        # jagged upside-down cloud stalactites hanging from the horizon
        # (rows 50-65%, task r1262u).  The underside rows are now softened
        # by their vertical sharpness, so win7's band gradient stays within
        # 1.5x winxp's: measured 0.204 vs 0.141 on the shipped files,
        # ratio 1.45 (before the fix win7 scored 0.320, ratio 2.15).
        gradients = {}
        for theme_id in ("winxp", "win7"):
            im = load_rgb(SKYBOX / SKYBOXES[theme_id])
            height = im.shape[0]
            gradients[theme_id] = vertical_gradient(
                im, int(height * 0.50), int(height * 0.65))
        with self.subTest(sky="win7"):
            self.assertLessEqual(gradients["win7"], 1.5 * gradients["winxp"])

    def test_no_isolated_bright_disc_in_the_lower_strip(self):
        # The glare blank used to fill the underside's sample rows with a
        # flat pale patch: the half-disc at the bottom of winxp-clouds
        # (task r1262u).  A disc in the lower 15% would be a connected
        # region more than 40 levels brighter than the ring 64 px around it
        # with a circular outline; the brightest 0.1% of the strip is cloud
        # tops, whose ring excess measures under 4 levels on both skies.
        for theme_id in ("winxp", "win7"):
            im = load_rgb(SKYBOX / SKYBOXES[theme_id])
            height = im.shape[0]
            luma = (0.299 * im[..., 0] + 0.587 * im[..., 1]
                    + 0.114 * im[..., 2])
            strip = luma[int(height * 0.85):]
            # Scan on an x8 grid: a disc is far wider than 8 px, and the
            # 16k strip is 20 M pixels.
            ds = 8
            rows = strip.shape[0] // ds
            cols = strip.shape[1] // ds
            small = strip[:rows * ds, :cols * ds].reshape(
                rows, ds, cols, ds).mean(axis=(1, 3))
            mask = small >= np.percentile(small, 99.9)
            with self.subTest(theme=theme_id):
                for cells in _connected_components(mask):
                    area = len(cells)
                    if area < 4:
                        continue  # specks, not a disc
                    ys = [c[0] for c in cells]
                    xs = [c[1] for c in cells]
                    y0, y1 = min(ys), max(ys) + 1
                    x0, x1 = min(xs), max(xs) + 1
                    fill = area / ((y1 - y0) * (x1 - x0))
                    aspect = (x1 - x0) / (y1 - y0)
                    if fill < 0.55 or not 0.6 <= aspect <= 1.7:
                        continue  # ragged cloud top, not a disc outline
                    radius = math.sqrt(area * ds * ds / math.pi)
                    cy = (y0 + y1 - 1) / 2.0 * ds
                    cx = (x0 + x1 - 1) / 2.0 * ds
                    yy, xx = np.ogrid[:strip.shape[0], :strip.shape[1]]
                    d2 = (yy - cy) ** 2 + (xx - cx) ** 2
                    ring = ((d2 >= (radius + 16) ** 2)
                            & (d2 <= (radius + 80) ** 2))
                    if not ring.any():
                        continue
                    blob = float(small[y0:y1, x0:x1][
                        mask[y0:y1, x0:x1]].mean())
                    with self.subTest(at=(round(cx / ds), round(cy / ds))):
                        self.assertLess(blob - float(strip[ring].mean()), 40.0)

    def test_spaced_clear_glass_titles_clear_4_5_1_over_carina(self):
        # Spaced Clear reads as Win7 Aero glass with Compiz blur OFF (#466):
        # the frame wears Win7's 0.64 opacity and the frame art carries the
        # gloss.  The focused title text must stay readable over the Carina
        # wallpaper through the translucent frame, blur off or on.
        module = load_opacity_helper("spaced_theme_opacity_bright_skies")
        css = CLEAR_GTK.read_text(encoding="utf-8")
        wm_bg = css.split("@define-color wm_bg ")[1].split(";")[0].strip()
        title = css.split("@define-color wm_title_focused ")[1].split(";")[0].strip()
        self.assertEqual("#2a2a2a", wm_bg)
        self.assertEqual("#dedede", title)
        translucent, frosted = True, True  # spaced-clear is in both sets
        for blur, expected in ((False, 0.64), (True, 0.45)):
            active = module.frame_opacity(translucent, frosted, blur, "spaced-clear")[0]
            with self.subTest(blur=blur):
                self.assertEqual(expected, active)
                frame = tuple(round(active * channel + (1 - active) * wall)
                              for channel, wall in zip(wm_rgb(wm_bg), CARINA_MEAN_RGB))
                blended = "#" + "".join(f"{channel:02x}" for channel in frame)
                self.assertGreaterEqual(contrast(title, blended), 4.5)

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