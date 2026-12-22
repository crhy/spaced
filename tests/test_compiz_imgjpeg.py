"""The .jpg skyboxes need the Compiz imgjpeg plug-in active (#466).

Every shipped skybox picture is a JPEG; Compiz cannot decode a skydome
image whose plug-in is not active, so the cube showed no skybox at all.
The plug-in list is only ever edited textually - compizconfig's
plugin_list_autosort re-sorts the whole list and can drop ccp when a
plug-in is enabled through the API (measured 2026-12-12: the cursor
disappeared until `compiz ccp --replace`) - and the login repair runs
before Compiz starts. No running desktop.
"""
import importlib.machinery
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

# The helper scripts have no .py suffix and are loaded with SourceFileLoader;
# dont_write_bytecode keeps overlays free of __pycache__ pollution, which
# check.sh rejects as bytecode leaking into the image.
sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parents[1]
SEED = ROOT / "overlays/etc/skel/.config/compiz/compizconfig/Default.ini"
THEMES_JSON = ROOT / "overlays/usr/share/spaced-themes/themes.json"
BIN = ROOT / "overlays/usr/local/bin"
MIGRATION = ROOT / "overlays/usr/lib/spaced-linux/migrate-desktop.py"
FRAGMENT = ROOT / "overlays/etc/X11/Xsession.d/12spaced-compiz-imgjpeg"

spec = importlib.util.spec_from_file_location("migration", MIGRATION)
migration = importlib.util.module_from_spec(spec)
spec.loader.exec_module(migration)

# The Compiz image plug-in that decodes each skydome picture extension.
IMAGE_PLUGINS = {".png": "png", ".jpg": "imgjpeg", ".jpeg": "imgjpeg", ".svg": "svg"}


def load_opacity_helper(module_name):
    """Load the extensionless spaced-theme-opacity helper (same technique as
    the other tests)."""
    loader = importlib.machinery.SourceFileLoader(
        module_name, str(BIN / "spaced-theme-opacity"))
    spec = importlib.util.spec_from_loader(module_name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


def plugins_of(parser):
    return parser["core"]["as_active_plugins"].split(";")


def write_profile(text):
    temp = tempfile.TemporaryDirectory()
    profile = Path(temp.name) / "Default.ini"
    profile.write_text(text, encoding="utf-8")
    return temp, profile


class SeedProfileTests(unittest.TestCase):
    """The seed profile activates imgjpeg so new accounts decode .jpg skyboxes."""

    def setUp(self):
        self.parser = migration.read_ini(SEED)
        self.plugins = plugins_of(self.parser)

    def test_seed_activates_imgjpeg_right_after_png(self):
        self.assertEqual(self.plugins.count("imgjpeg"), 1)
        self.assertEqual(self.plugins.index("imgjpeg"), self.plugins.index("png") + 1)

    def test_seed_line_matches_the_shipped_format(self):
        line = SEED.read_text(encoding="utf-8").splitlines()[1]
        self.assertRegex(line, r"^as_active_plugins = .*imgjpeg")

    def test_docs_plugin_list_names_imgjpeg(self):
        docs = (ROOT / "docs/dev/COMPIZ.md").read_text(encoding="utf-8")
        after = docs.split("The active plugin list is:", 1)[1]
        block = after.split("```text", 1)[1].split("```", 1)[0]
        self.assertIn("imgjpeg", block.split())


class ThemeImagePluginTests(unittest.TestCase):
    """Every skydome picture themes.json names must be decodable with the
    seed profile's active image plug-ins."""

    def test_every_skydome_extension_has_its_plugin_active(self):
        plugins = plugins_of(migration.read_ini(SEED))
        themes = json.loads(THEMES_JSON.read_text(encoding="utf-8"))["themes"]
        named = [theme for theme in themes if theme.get("skydome_image")]
        self.assertTrue(named, "themes.json names no skydome images")
        for theme in named:
            image = theme["skydome_image"]
            extension = os.path.splitext(image)[1].lower()
            plugin = IMAGE_PLUGINS.get(extension)
            with self.subTest(theme=theme.get("id"), image=image):
                self.assertIsNotNone(plugin, f"no Compiz image plugin for {extension}")
                self.assertIn(plugin, plugins)


class MigrateCompizImgjpegTests(unittest.TestCase):
    def test_inserts_imgjpeg_once_right_after_png(self):
        temp, profile = write_profile(
            "[core]\nas_active_plugins=core;ccp;fade;png;regex;workarounds;cube;\n")
        self.addCleanup(temp.cleanup)
        migration.migrate_compiz_imgjpeg(profile)
        self.assertEqual(
            migration.read_ini(profile)["core"]["as_active_plugins"],
            "core;ccp;fade;png;imgjpeg;regex;workarounds;cube;")

    def test_keeps_ccp_and_the_whole_order(self):
        temp, profile = write_profile("[core]\nas_active_plugins=core;ccp;png;regex;\n")
        self.addCleanup(temp.cleanup)
        migration.migrate_compiz_imgjpeg(profile)
        plugins = plugins_of(migration.read_ini(profile))
        self.assertEqual(plugins, ["core", "ccp", "png", "imgjpeg", "regex", ""])
        self.assertEqual(plugins.count("ccp"), 1)

    def test_is_idempotent(self):
        temp, profile = write_profile("[core]\nas_active_plugins=core;ccp;png;\n")
        self.addCleanup(temp.cleanup)
        migration.migrate_compiz_imgjpeg(profile)
        once = profile.read_bytes()
        migration.migrate_compiz_imgjpeg(profile)
        self.assertEqual(profile.read_bytes(), once)

    def test_leaves_a_profile_that_already_has_imgjpeg_byte_identical(self):
        temp, profile = write_profile("[core]\nas_active_plugins=core;png;imgjpeg;\n")
        self.addCleanup(temp.cleanup)
        before = profile.read_bytes()
        migration.migrate_compiz_imgjpeg(profile)
        self.assertEqual(profile.read_bytes(), before)

    def test_leaves_a_profile_without_png_byte_identical(self):
        # No insertion anchor: the user's list is never reordered or trimmed.
        temp, profile = write_profile("[core]\nas_active_plugins=core;svg;cube;\n")
        self.addCleanup(temp.cleanup)
        before = profile.read_bytes()
        migration.migrate_compiz_imgjpeg(profile)
        self.assertEqual(profile.read_bytes(), before)

    def test_missing_file_stays_missing(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        profile = Path(temp.name) / "Default.ini"
        migration.migrate_compiz_imgjpeg(profile)
        self.assertFalse(profile.exists())

    def test_file_without_core_section_is_untouched(self):
        temp, profile = write_profile(
            "[decoration]\nas_command=spaced-window-decorator\n")
        self.addCleanup(temp.cleanup)
        before = profile.read_bytes()
        migration.migrate_compiz_imgjpeg(profile)
        self.assertEqual(profile.read_bytes(), before)

    def test_seeded_file_needs_no_migration(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        profile = Path(temp.name) / "Default.ini"
        profile.write_bytes(SEED.read_bytes())
        before = profile.read_bytes()
        migration.migrate_compiz_imgjpeg(profile)
        self.assertEqual(profile.read_bytes(), before)


class ImgjpegMarkerTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.config = Path(temp.name)
        profile = self.config / "compiz/compizconfig/Default.ini"
        profile.parent.mkdir(parents=True)
        profile.write_text("[core]\nas_active_plugins=core;ccp;png;cube;\n")
        self.profile = profile

    def test_runs_once_behind_its_marker(self):
        migration.migrate_imgjpeg_once(self.config)
        self.assertEqual(
            migration.read_ini(self.profile)["core"]["as_active_plugins"],
            "core;ccp;png;imgjpeg;cube;")
        marker = self.config / "spaced/desktop-migration-12.26.2-imgjpeg-v1"
        self.assertTrue(marker.exists())
        self.assertEqual(marker.read_text(), "12.26.2\n")
        before = self.profile.read_bytes()
        migration.migrate_imgjpeg_once(self.config)
        self.assertEqual(self.profile.read_bytes(), before)

    def test_cli_flag_runs_only_the_imgjpeg_repair(self):
        # The Xsession fragment calls the script with --imgjpeg before the
        # session starts; it must not run the whole migration.
        result = subprocess.run(
            [sys.executable, str(MIGRATION), "--imgjpeg"],
            env=dict(os.environ, XDG_CONFIG_HOME=str(self.config),
                     HOME=str(self.config.parent)),
            capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            migration.read_ini(self.profile)["core"]["as_active_plugins"],
            "core;ccp;png;imgjpeg;cube;")
        self.assertFalse(
            (self.config / "spaced/desktop-migration-9.26.2-v1").exists())


class XsessionFragmentTests(unittest.TestCase):
    def test_fragment_runs_the_repair_before_the_session(self):
        self.assertTrue(FRAGMENT.is_file())
        text = FRAGMENT.read_text(encoding="utf-8")
        self.assertIn("migrate-desktop.py --imgjpeg", text)

    def test_fragment_ships_to_upgraded_systems(self):
        # test_overlay_packaging requires every overlay file to be listed.
        build = (ROOT / "scripts/iso/build-local-packages.sh").read_text(
            encoding="utf-8")
        self.assertIn("etc/X11/Xsession.d/12spaced-compiz-imgjpeg", build)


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


class EnableImgjpegPluginTests(unittest.TestCase):
    """The helper set_skydome uses: a textual insert, never compizconfig's
    plug-in API (the fake context below carries no imgjpeg plug-in, so any
    Plugins[...] access would fail)."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.temp = Path(temp.name)
        self.module = load_opacity_helper("spaced_theme_opacity_imgjpeg_helper")

    def write(self, text):
        profile = self.temp / "Default.ini"
        profile.write_text(text, encoding="utf-8")
        return profile

    def test_inserts_after_png_keeping_the_format(self):
        profile = self.write("[core]\nas_active_plugins = core;png;cube;\n")
        self.module.enable_imgjpeg_plugin(str(profile))
        self.assertEqual(profile.read_text(encoding="utf-8"),
                         "[core]\nas_active_plugins = core;png;imgjpeg;cube;\n")

    def test_already_active_is_a_no_op(self):
        profile = self.write("[core]\nas_active_plugins=core;png;imgjpeg;\n")
        before = profile.read_bytes()
        self.module.enable_imgjpeg_plugin(str(profile))
        self.assertEqual(profile.read_bytes(), before)

    def test_no_png_anchor_is_a_no_op(self):
        profile = self.write("[core]\nas_active_plugins=core;svg;\n")
        before = profile.read_bytes()
        self.module.enable_imgjpeg_plugin(str(profile))
        self.assertEqual(profile.read_bytes(), before)

    def test_missing_profile_is_a_no_op(self):
        profile = self.temp / "gone.ini"
        self.module.enable_imgjpeg_plugin(str(profile))
        self.assertFalse(profile.exists())

    def test_default_path_follows_xdg_config_home(self):
        config = self.temp / "config"
        directory = config / "compiz" / "compizconfig"
        directory.mkdir(parents=True)
        profile = directory / "Default.ini"
        profile.write_text("[core]\nas_active_plugins=core;png;\n", encoding="utf-8")
        with patch.dict(os.environ, {"XDG_CONFIG_HOME": str(config)}):
            self.module.enable_imgjpeg_plugin()
        self.assertEqual(profile.read_text(encoding="utf-8"),
                         "[core]\nas_active_plugins=core;png;imgjpeg;\n")


class SkydomeImgjpegTests(unittest.TestCase):
    """set_skydome activates imgjpeg when it sets a .jpg picture (#466)."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.temp = Path(temp.name)
        picture = self.temp / "sky.jpg"
        picture.write_bytes(b"\xff\xd8\xff\xe0")  # any file on disk works
        self.registry = self.temp / "themes.json"
        self.registry.write_text(json.dumps({"themes": [
            {"id": "skybox-theme", "skydome": ["#000000", "#ffffff"],
             "skydome_image": str(picture), "skydome_animated": True},
            {"id": "gradient-theme", "skydome": ["#000000", "#ffffff"]},
        ]}))
        directory = self.temp / "config" / "compiz" / "compizconfig"
        directory.mkdir(parents=True)
        self.profile = directory / "Default.ini"
        self.profile.write_text(
            "[core]\nas_active_plugins = core;ccp;png;regex;cube;\n",
            encoding="utf-8")
        self.module = load_opacity_helper("spaced_theme_opacity_imgjpeg")

    def screen(self, context):
        return context.Plugins["cube"].Screens[0]

    def test_a_jpg_skydome_picture_activates_imgjpeg_after_png(self):
        context = FakeContext()
        with patch.dict(os.environ,
                        {"XDG_CONFIG_HOME": str(self.temp / "config")}):
            self.module.set_skydome(context, "skybox-theme", str(self.registry))
        self.assertEqual(self.profile.read_text(encoding="utf-8"),
                         "[core]\nas_active_plugins = core;ccp;png;imgjpeg;regex;cube;\n")
        self.assertEqual(str(self.temp / "sky.jpg"),
                         self.screen(context)["skydome_image"].Value)

    def test_a_gradient_theme_leaves_the_profile_alone(self):
        context = FakeContext()
        with patch.dict(os.environ,
                        {"XDG_CONFIG_HOME": str(self.temp / "config")}):
            self.module.set_skydome(context, "gradient-theme", str(self.registry))
        self.assertEqual(self.profile.read_text(encoding="utf-8"),
                         "[core]\nas_active_plugins = core;ccp;png;regex;cube;\n")


if __name__ == "__main__":
    unittest.main()