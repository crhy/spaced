import importlib.machinery
import importlib.util
import json
import struct
import sys
import tempfile
import unittest
from pathlib import Path

# The helper scripts have no .py suffix and are loaded with SourceFileLoader;
# dont_write_bytecode keeps overlays free of __pycache__ pollution, which
# check.sh rejects as bytecode leaking into the image.
sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parents[1]
OVERLAY = ROOT / "overlays"
BIN = OVERLAY / "usr/local/bin"
REGISTRY = OVERLAY / "usr/share/spaced-themes/themes.json"
SKYBOX = OVERLAY / "usr/share/backgrounds/spaced/skybox"

# JPEG frame headers carry the pixel dimensions; Pillow is not a test
# dependency, so read the segment table directly.
JPEG_SOF_MARKERS = (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7,
                    0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF)

# The three Poly Haven sky themes (task r1262l): skybox file, and the
# gradient kept as the fallback while the picture is missing.
SKY_THEMES = {
    "winxp": ("winxp-clouds.jpg", "#6fa8ff", "#ece9d8"),
    "win7": ("win7-clouds.jpg", "#a8d4ff", "#edf4fa"),
    "win7-aero-dark": ("win7-dark-moonlit.jpg", "#1f4f7a", "#05080c"),
}


def jpeg_size(path):
    data = path.read_bytes()
    index = 2
    while index + 1 < len(data):
        if data[index] != 0xFF:
            index += 1
            continue
        marker = data[index + 1]
        if marker in JPEG_SOF_MARKERS:
            height, width = struct.unpack(">HH", data[index + 5:index + 9])
            return width, height
        if marker == 0xD8 or marker == 0x01 or 0xD0 <= marker <= 0xD7:
            index += 2
            continue
        length = struct.unpack(">H", data[index + 2:index + 4])[0]
        index += 2 + length
    raise ValueError(f"{path}: no JPEG frame header")


def load_opacity_helper(module_name):
    """Load the extensionless spaced-theme-opacity helper (same technique as
    the other tests; dont_write_bytecode keeps the overlay free of .pyc)."""
    loader = importlib.machinery.SourceFileLoader(
        module_name, str(BIN / "spaced-theme-opacity"))
    spec = importlib.util.spec_from_loader(module_name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


class FakeSetting:
    def __init__(self, value):
        self.Value = value


class FakeScreen:
    def __init__(self, skydome_image=""):
        self._settings = {
            "skydome": FakeSetting(False),
            "skydome_image": FakeSetting(skydome_image),
            "skydome_animated": FakeSetting(False),
            "skydome_gradient_start_color": FakeSetting(None),
            "skydome_gradient_end_color": FakeSetting(None),
        }

    def __getitem__(self, key):
        return self._settings[key]


class FakeCube:
    def __init__(self, screen):
        self.Screens = [screen]


class FakeContext:
    def __init__(self, skydome_image=""):
        self.Plugins = {"cube": FakeCube(FakeScreen(skydome_image))}


class SkySkyboxTests(unittest.TestCase):
    """The three Poly Haven cloud skyboxes (task r1262l): sunny cumulus for
    Windows 7 Light and Windows XP, moonlight through clouds for Windows 7
    Dark, each wired into its theme with the gradient kept as fallback."""

    @classmethod
    def setUpClass(cls):
        cls.themes = {theme["id"]: theme
                      for theme in json.loads(REGISTRY.read_text(
                          encoding="utf-8"))["themes"]}

    def setUp(self):
        # The shipped paths do not exist on a test machine, so the registry
        # under test points at the same files inside the overlay tree.
        self.tmp = Path(tempfile.mkdtemp())
        self.registry = self.tmp / "themes.json"
        self.registry.write_text(json.dumps({"themes": [
            {"id": theme_id,
             "skydome": [start, end],
             "skydome_image": str(SKYBOX / name),
             "skydome_animated": True}
            for theme_id, (name, start, end) in SKY_THEMES.items()
        ]}))
        self.module = load_opacity_helper("spaced_theme_opacity_sky_skyboxes")

    def screen(self, context):
        return context.Plugins["cube"].Screens[0]

    def test_render_script_exists(self):
        self.assertTrue((ROOT / "scripts/render-skybox-sky.py").is_file())

    def test_skyboxes_are_equirectangular_8k_and_small(self):
        for theme_id, (name, _start, _end) in SKY_THEMES.items():
            skybox = SKYBOX / name
            with self.subTest(theme=theme_id):
                self.assertTrue(skybox.is_file(), name)
                # 2:1 equirectangular so the cube's skydome maps it without
                # stretch, and under the 6 MiB shipped-picture cap.
                self.assertEqual((8192, 4096), jpeg_size(skybox))
                self.assertLess(skybox.stat().st_size, 6 * 1024 * 1024)

    def test_themes_name_their_skybox_and_keep_the_gradient(self):
        for theme_id, (name, start, end) in SKY_THEMES.items():
            entry = self.themes[theme_id]
            with self.subTest(theme=theme_id):
                self.assertEqual(f"/usr/share/backgrounds/spaced/skybox/{name}",
                                 entry["skydome_image"])
                self.assertTrue(entry["skydome_animated"])
                self.assertEqual([start, end], entry["skydome"])

    def test_switching_to_a_sky_theme_sets_the_cube_picture(self):
        for theme_id, (name, _start, _end) in SKY_THEMES.items():
            context = FakeContext()
            self.module.set_skydome(context, theme_id, str(self.registry))
            screen = self.screen(context)
            with self.subTest(theme=theme_id):
                self.assertTrue(screen["skydome"].Value)
                self.assertEqual(str(SKYBOX / name),
                                 screen["skydome_image"].Value)
                self.assertTrue(screen["skydome_animated"].Value)

    def test_a_picture_the_user_chose_themselves_is_never_replaced(self):
        own = "/home/user/Pictures/my-cube-sky.jpg"
        context = FakeContext(skydome_image=own)
        self.module.set_skydome(context, "win7", str(self.registry))
        screen = self.screen(context)
        self.assertEqual(own, screen["skydome_image"].Value)
        self.assertFalse(screen["skydome"].Value)

    def test_credits_name_the_poly_haven_sources(self):
        credits = (SKYBOX / "CREDITS.md").read_text(encoding="utf-8")
        for name in ("Kloofendal 48d Partly Cloudy (Pure Sky)",
                     "Sunflowers (Pure Sky)",
                     "Kloofendal 38d Partly Cloudy (Pure Sky)"):
            with self.subTest(name=name):
                self.assertIn(name, credits)
        self.assertIn("https://polyhaven.com", credits)
        self.assertIn("CC0", credits)
        # The space skybox credits stay intact.
        self.assertIn("Scientific Visualization Studio", credits)


if __name__ == "__main__":
    unittest.main()