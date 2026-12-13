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
THEME_ROOT = OVERLAY / "usr/share/themes"
BIN = OVERLAY / "usr/local/bin"
REGISTRY = OVERLAY / "usr/share/spaced-themes/themes.json"

# JPEG frame headers carry the pixel dimensions; Pillow is not a test
# dependency, so read the segment table directly.
JPEG_SOF_MARKERS = (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7,
                    0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF)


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


class HyprSpacedThemeTests(unittest.TestCase):
    """HyprSpaced (#462): the Hyprland colour palette on the standard Spaced
    bottom panel, with the Oxidized S nebula wallpaper and its own skybox."""

    @classmethod
    def setUpClass(cls):
        cls.registry = json.loads(REGISTRY.read_text(encoding="utf-8"))["themes"]
        cls.themes = {theme["id"]: theme for theme in cls.registry}

    def test_registry_entry_wears_hyprland_colours_on_the_bottom_panel(self):
        entry = self.themes["hyprspaced"]
        self.assertEqual("HyprSpaced", entry["name"])
        self.assertEqual("Spaced-HyprSpaced", entry["gtk_theme"])
        self.assertEqual("/usr/share/backgrounds/spaced/spaced-oxidized-s-nebula.jpg",
                         entry["wallpaper"])
        self.assertEqual("spaced-linux", entry["panel_layout"])
        self.assertEqual("bottom", entry["panel_position"])
        self.assertEqual(30, entry["panel_size"])
        self.assertEqual("#0d0a14", entry["panel_color"])
        self.assertEqual(20000, entry["panel_opacity"])
        self.assertTrue(entry["panel_dark"])
        self.assertFalse(entry["cairo_dock"])
        self.assertTrue(entry["dark"])

    def test_panel_colours_are_shared_with_hyprland(self):
        hyprland = self.themes["hyprland"]
        hyprspaced = self.themes["hyprspaced"]
        self.assertEqual(hyprland["panel_color"], hyprspaced["panel_color"])
        self.assertEqual(hyprland["panel_opacity"], hyprspaced["panel_opacity"])
        self.assertEqual(hyprland["gtk_theme"].replace("Hyprland", "HyprSpaced"),
                         hyprspaced["gtk_theme"])

    def test_theme_assets_exist(self):
        theme_root = THEME_ROOT / "Spaced-HyprSpaced"
        for relative in ("index.theme", "gtk-2.0/gtkrc", "gtk-3.0/gtk.css",
                         "gtk-3.0/index.theme", "metacity-1/index.theme",
                         "metacity-1/metacity-theme-1.xml",
                         "metacity-1/metacity-theme-3.xml", "preview.png"):
            with self.subTest(relative=relative):
                self.assertTrue((theme_root / relative).is_file(), relative)
        self.assertTrue((OVERLAY / "usr/share/icons/Spaced-Icons-HyprSpaced"
                         / "index.theme").is_file())

    def test_theme_identity_is_not_inherited_from_hyprland(self):
        theme_root = THEME_ROOT / "Spaced-HyprSpaced"
        metatheme = (theme_root / "index.theme").read_text(encoding="utf-8")
        self.assertIn("Name=HyprSpaced", metatheme)
        self.assertIn("GtkTheme=Spaced-HyprSpaced", metatheme)
        self.assertIn("MetacityTheme=Spaced-HyprSpaced", metatheme)
        self.assertIn("IconTheme=Spaced-Icons-HyprSpaced", metatheme)
        for name in ("metacity-theme-1.xml", "metacity-theme-3.xml"):
            text = (theme_root / "metacity-1" / name).read_text(encoding="utf-8")
            with self.subTest(name=name):
                self.assertIn("<name>Spaced-HyprSpaced</name>", text)
                self.assertNotIn("Hyprland", text)
        icon = (OVERLAY / "usr/share/icons/Spaced-Icons-HyprSpaced"
                / "index.theme").read_text(encoding="utf-8")
        self.assertIn("Name=Spaced HyprSpaced folder icons", icon)
        self.assertNotIn("Hyprland", icon)

    def test_wallpaper_is_4k_and_catalogued(self):
        wallpaper = OVERLAY / "usr/share/backgrounds/spaced/spaced-oxidized-s-nebula.jpg"
        width, height = jpeg_size(wallpaper)
        # r1262e ships every wallpaper at 4K; the nebula is 16:9.
        self.assertGreaterEqual(width, 3840)
        self.assertEqual(width * 9, height * 16)
        catalog = (OVERLAY / "usr/share/mate-background-properties"
                   / "spaced-linux.xml").read_text(encoding="utf-8")
        self.assertIn("/usr/share/backgrounds/spaced/spaced-oxidized-s-nebula.jpg", catalog)

    def test_skybox_is_equirectangular_16k_with_an_8k_sibling(self):
        skybox = OVERLAY / "usr/share/backgrounds/spaced/skybox/hyprspaced-cavity.jpg"
        sibling = OVERLAY / "usr/share/backgrounds/spaced/skybox/hyprspaced-cavity-8k.jpg"
        width, height = jpeg_size(skybox)
        # 2:1 equirectangular so the cube's skydome maps it without stretch:
        # the 16k primary and its 8k fall-back sibling (task r1262s 3c).
        self.assertEqual((16384, 8192), (width, height))
        self.assertEqual((8192, 4096), jpeg_size(sibling))
        # The shipped-picture cap is 6 MiB at 8192x4096, scaled by pixel
        # count - the same cap the renderers enforce.
        self.assertLess(skybox.stat().st_size, 24 * 1024 * 1024)
        self.assertLess(sibling.stat().st_size, 6 * 1024 * 1024)

    def test_skydome_spec_names_the_skybox_picture(self):
        entry = self.themes["hyprspaced"]
        self.assertEqual("/usr/share/backgrounds/spaced/skybox/hyprspaced-cavity.jpg",
                         entry["skydome_image"])
        # Still picture now (task r1262s 3c): rhY wants the higher-res sky
        # without the slow rotation.
        self.assertFalse(entry["skydome_animated"])

    def test_the_default_theme_is_spaced_clear(self):
        # r1262k promoted Spaced Clear to the registry default; HyprSpaced
        # (#462) stays a selectable theme and is not flagged default.
        self.assertEqual("spaced-clear", self.registry[0]["id"])
        self.assertEqual("Spaced", self.registry[0]["name"])
        self.assertFalse(self.themes["hyprspaced"].get("default"))

    def test_switch_theme_gives_hyprspaced_the_translucent_terminal(self):
        script = (BIN / "spaced-switch-theme").read_text(encoding="utf-8")
        self.assertRegex(script, r"win7\|win7-aero-dark\|hyprland\|hyprspaced\|spaced-clear\)")

    def test_opacity_helper_treats_hyprspaced_as_frosted_and_translucent(self):
        module = load_opacity_helper("spaced_theme_opacity_hyprspaced")
        self.assertIn("hyprspaced", module.TRANSLUCENT_THEME_IDS)
        self.assertIn("hyprspaced", module.FROSTED_THEME_IDS)
        self.assertIn("hyprland", module.FROSTED_THEME_IDS)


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


class SkydomeImageTests(unittest.TestCase):
    """The per-theme skydome picture mechanism (#462): a theme carrying a
    skydome_image turns the Compiz cube's skydome to that Spaced skybox
    picture (animated as the theme says); a theme without one restores the
    two-colour gradient; a picture the user chose themselves is never
    replaced."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        picture = self.tmp / "hyprspaced-cavity.jpg"
        picture.write_bytes(b"\xff\xd8\xff\xe0")  # any file on disk works
        self.registry = self.tmp / "themes.json"
        self.registry.write_text(json.dumps({"themes": [
            {"id": "skybox-theme", "skydome": ["#bea0c1", "#150d1a"],
             "skydome_image": str(picture), "skydome_animated": True},
            {"id": "gradient-theme", "skydome": ["#5b2d91", "#000000"]},
            {"id": "missing-image-theme", "skydome": ["#bea0c1", "#150d1a"],
             "skydome_image": str(self.tmp / "gone.jpg")},
        ]}))
        self.module = load_opacity_helper("spaced_theme_opacity_skydome_image")

    def screen(self, context):
        return context.Plugins["cube"].Screens[0]

    def test_a_theme_with_a_skybox_picture_sets_the_cube_image(self):
        context = FakeContext()
        self.module.set_skydome(context, "skybox-theme", str(self.registry))
        screen = self.screen(context)
        self.assertTrue(screen["skydome"].Value)
        self.assertEqual(str(self.tmp / "hyprspaced-cavity.jpg"),
                         screen["skydome_image"].Value)
        self.assertTrue(screen["skydome_animated"].Value)

    def test_a_theme_without_a_picture_restores_the_gradient(self):
        # Coming from a Spaced skybox theme, the picture on the cube is one
        # of Spaced's own files, so the gradient theme may replace it.
        context = FakeContext(
            skydome_image="/usr/share/backgrounds/spaced/skybox/hyprspaced-cavity.jpg")
        self.module.set_skydome(context, "gradient-theme", str(self.registry))
        screen = self.screen(context)
        self.assertTrue(screen["skydome"].Value)
        self.assertEqual("", screen["skydome_image"].Value)
        self.assertFalse(screen["skydome_animated"].Value)
        self.assertEqual([0x5b * 257, 0x2d * 257, 0x91 * 257, 65535],
                         screen["skydome_gradient_start_color"].Value)
        self.assertEqual([0, 0, 0, 65535],
                         screen["skydome_gradient_end_color"].Value)

    def test_a_picture_the_user_chose_themselves_is_never_replaced(self):
        own = "/home/user/Pictures/my-cube-sky.jpg"
        context = FakeContext(skydome_image=own)
        self.module.set_skydome(context, "skybox-theme", str(self.registry))
        screen = self.screen(context)
        self.assertEqual(own, screen["skydome_image"].Value)
        self.assertFalse(screen["skydome"].Value)

    def test_a_missing_skybox_file_falls_back_to_the_gradient(self):
        context = FakeContext()
        self.module.set_skydome(context, "missing-image-theme", str(self.registry))
        screen = self.screen(context)
        self.assertEqual("", screen["skydome_image"].Value)
        self.assertFalse(screen["skydome_animated"].Value)
        self.assertEqual([0xbe * 257, 0xa0 * 257, 0xc1 * 257, 65535],
                         screen["skydome_gradient_start_color"].Value)

    def test_is_spaced_skybox_only_accepts_shipped_skybox_files(self):
        module = self.module
        self.assertTrue(module.is_spaced_skybox(
            "/usr/share/backgrounds/spaced/skybox/hyprspaced-cavity.jpg"))
        self.assertFalse(module.is_spaced_skybox("/home/user/my-cube.jpg"))
        self.assertFalse(module.is_spaced_skybox(
            "/usr/share/backgrounds/spaced/spaced-oxidized-s-nebula.jpg"))
        self.assertFalse(module.is_spaced_skybox(""))

    def test_skydome_spec_of_an_unknown_theme_is_none(self):
        self.assertIsNone(self.module.skydome_spec("no-such-theme", str(self.registry)))


if __name__ == "__main__":
    unittest.main()