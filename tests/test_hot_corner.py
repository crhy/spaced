"""Issue #464: the top-left hot corner belongs only to themes with a top panel.

The registry, the switcher and the one-time migration are exercised against a
disposable profile and a fake desktop; nothing touches the real HOME, the real
themes.json or any running desktop service. The corner stays configurable
through the same compizconfig backend ccsm uses, which this module drives when
it is installed.
"""
import configparser
import importlib.util
import itertools
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SKEL_INI = ROOT / "overlays/etc/skel/.config/compiz/compizconfig/Default.ini"
REGISTRY = ROOT / "overlays/usr/share/spaced-themes/themes.json"
SWITCHER = ROOT / "overlays/usr/local/bin/spaced-switch-theme"

spec = importlib.util.spec_from_file_location(
    'migration', ROOT / 'overlays/usr/lib/spaced-linux/migrate-desktop.py')
migration = importlib.util.module_from_spec(spec)
spec.loader.exec_module(migration)

try:
    import compizconfig
except ImportError:
    compizconfig = None


def read_profile(path):
    parser = configparser.ConfigParser(interpolation=None, strict=False)
    parser.optionxform = str
    parser.read(path, encoding="utf-8")
    return parser


class HotCornerRegistryTests(unittest.TestCase):
    def themes(self):
        return json.loads(REGISTRY.read_text(encoding="utf-8"))["themes"]

    def test_every_theme_declares_hot_corner(self):
        for theme in self.themes():
            self.assertIsInstance(theme.get("hot_corner"), bool, theme["id"])

    def test_hot_corner_is_true_exactly_for_top_panel_themes(self):
        for theme in self.themes():
            self.assertEqual(
                theme["hot_corner"], theme.get("panel_position") == "top",
                f"{theme['id']}: hot_corner must follow the panel position")

    def test_named_defaults_have_no_hot_corner(self):
        by_id = {theme["id"]: theme for theme in self.themes()}
        for theme_id in ("spaced-clear", "linux-dark", "win7"):
            self.assertFalse(by_id[theme_id]["hot_corner"])

    def test_skel_profile_has_no_corner_action(self):
        parser = read_profile(SKEL_INI)
        self.assertEqual(parser["scale"].get("as_initiate_edge", "missing"), "")
        self.assertEqual(parser["expo"].get("as_expo_edge", "missing"), "")


class SwitcherHotCornerTests(unittest.TestCase):
    """Run the real switcher against a disposable home and profile."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.home = self.root / "home"
        self.config = self.home / ".config"
        self.profile_dir = self.config / "compiz" / "compizconfig"
        self.profile_dir.mkdir(parents=True)
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.state = self.root / "state"
        self.state.mkdir()
        # Stub every command the switcher calls by bare name. writable and
        # list-keys fail so the guarded gsettings blocks stay skipped.
        for name, body in (
            ("gsettings",
             '#!/bin/bash\ncase "$1" in\n'
             '  writable|list-keys) exit 1 ;;\n'
             'esac\nprintf "%s\\n" "$*" >> "$TEST_STATE/settings-writes"\n'),
            ("logger",
             '#!/bin/bash\nprintf "%s\\n" "$*" >> "$TEST_STATE/logger-calls"\n'),
            ("pgrep", '#!/bin/bash\nexit 1\n'),
            ("pkill", '#!/bin/bash\nexit 0\n'),
        ):
            path = self.bin / name
            path.write_text(body, encoding="utf-8")
            path.chmod(0o755)
        # An isolated copy of the real switcher: the registry is the
        # checkout's themes.json and every absolute helper path becomes a log
        # stub, so no shipped helper, dock or desktop setting ever runs for
        # real. cairo-dock is installed on build hosts, so the dock probe can
        # never find it.
        script = SWITCHER.read_text(encoding="utf-8")
        script = script.replace("/usr/share/spaced-themes",
                                str(ROOT / "overlays/usr/share/spaced-themes"))
        for helper in ("spaced-panel-arrange", "spaced-theme-palette",
                       "spaced-theme-opacity", "spaced-flatpak-theme-migration"):
            stub = self.bin / helper
            stub.write_text(
                '#!/bin/bash\nprintf "%s\\n" "$*" >> "$TEST_STATE/helper-calls"\n',
                encoding="utf-8")
            stub.chmod(0o755)
            script = script.replace(f"/usr/local/bin/{helper}", str(stub))
        script = script.replace("/usr/lib/spaced-linux/spaced-dock-preset",
                                str(self.bin / "spaced-dock-preset"))
        script = script.replace("command -v cairo-dock",
                                "command -v spaced-dock-absent")
        self.script = self.root / "spaced-switch-theme"
        self.script.write_text(script, encoding="utf-8")
        self.env = dict(
            os.environ,
            HOME=str(self.home),
            XDG_CONFIG_HOME=str(self.config),
            XDG_CACHE_HOME=str(self.root / "cache"),
            XDG_RUNTIME_DIR=str(self.root / "runtime"),
            TEST_STATE=str(self.state),
            PATH=f"{self.bin}:/usr/bin:/bin")

    def switch(self, theme_id):
        result = subprocess.run(["bash", str(self.script), theme_id],
                                env=self.env, capture_output=True, text=True,
                                timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)

    def seed_skel(self):
        shutil.copy2(SKEL_INI, self.profile_dir / "Default.ini")

    def seed_text(self, text):
        (self.profile_dir / "Default.ini").write_text(text, encoding="utf-8")

    def set_edge(self, key, value):
        path = self.profile_dir / "Default.ini"
        text = path.read_text(encoding="utf-8")
        updated, count = re.subn(rf"^{key} *=.*$", f"{key} = {value}", text,
                                 count=1, flags=re.M)
        self.assertEqual(count, 1, f"{key} not found in the seeded profile")
        path.write_text(updated, encoding="utf-8")

    def corner(self):
        parser = read_profile(self.profile_dir / "Default.ini")
        return parser["scale"].get("as_initiate_edge", "missing")

    def test_default_theme_leaves_the_corner_off(self):
        self.seed_skel()
        self.switch("spaced-clear")
        parser = read_profile(self.profile_dir / "Default.ini")
        self.assertEqual(self.corner(), "")
        self.assertEqual(parser["expo"].get("as_expo_edge", "missing"), "")
        self.assertIn("scale",
                      parser["core"].get("as_active_plugins", "").split(";"))

    def test_top_panel_theme_sets_the_corner(self):
        self.seed_skel()
        self.switch("macos")
        parser = read_profile(self.profile_dir / "Default.ini")
        self.assertEqual(self.corner(), "TopLeft")
        self.assertIn("scale",
                      parser["core"].get("as_active_plugins", "").split(";"))

    def test_the_profile_is_written_into_and_never_replaced(self):
        # The running Compiz watches the file itself: after a replacement it
        # ignored every later theme's sky, blur and opacity (#685).
        self.seed_skel()
        path = self.profile_dir / "Default.ini"
        before = path.stat().st_ino
        self.switch("macos")
        self.assertEqual(self.corner(), "TopLeft")
        self.assertEqual(path.stat().st_ino, before)
        self.switch("linux-dark")  # the shorter text leaves no old tail behind
        self.assertEqual(self.corner(), "")
        self.assertEqual(path.stat().st_ino, before)
        self.assertEqual([p.name for p in self.profile_dir.iterdir()], ["Default.ini"])

    def test_switching_to_a_bottom_panel_theme_clears_the_corner(self):
        self.seed_skel()
        self.switch("macos")
        self.switch("linux-dark")
        self.assertEqual(self.corner(), "")

    def test_keyboard_shortcuts_survive_every_switch(self):
        self.seed_skel()
        shipped = read_profile(SKEL_INI)
        self.switch("macos")
        self.switch("spaced-clear")
        parser = read_profile(self.profile_dir / "Default.ini")
        self.assertEqual(dict(parser["commands"]), dict(shipped["commands"]))

    def test_a_corner_the_user_set_survives_every_switch(self):
        self.seed_skel()
        self.set_edge("as_initiate_edge", "TopRight")
        self.switch("spaced-clear")
        self.assertEqual(self.corner(), "TopRight")
        self.switch("macos")
        self.assertEqual(self.corner(), "TopRight")

    def test_spaceds_own_top_left_corner_follows_the_theme(self):
        self.seed_skel()
        self.set_edge("as_initiate_edge", "TopLeft")
        self.switch("spaced-clear")
        self.assertEqual(self.corner(), "")
        self.switch("macos")
        self.assertEqual(self.corner(), "TopLeft")

    def test_profile_without_a_scale_section_is_left_alone(self):
        text = "[core]\nas_active_plugins = core;scale;\n"
        self.seed_text(text)
        self.switch("macos")
        self.assertEqual((self.profile_dir / "Default.ini").read_text(
            encoding="utf-8"), text)

    @unittest.skipIf(compizconfig is None,
                     "requires the compizconfig backend ccsm uses")
    def test_the_corner_stays_configurable_through_the_ccsm_backend(self):
        self.seed_skel()
        self.switch("spaced-clear")
        path = self.profile_dir / "Default.ini"
        parser = read_profile(path)
        self.assertIn("scale",
                      parser["core"].get("as_active_plugins", "").split(";"))
        self.assertEqual(self.corner(), "")
        setting = None
        with mock.patch.dict(os.environ,
                             {"XDG_CONFIG_HOME": str(self.config)}):
            context = compizconfig.Context()
            plugin = context.Plugins["scale"]
            for _, value in plugin.Groups.items():
                for _, pair in value[1].items():
                    group = pair[1]
                    for candidate in itertools.chain(
                            group.Screens[0].values(), group.Display.values()):
                        if candidate.Name == "initiate_edge":
                            setting = candidate
            self.assertIsNotNone(setting)
            self.assertFalse(setting.ReadOnly,
                             "ccsm must be able to edit the corner")
            self.assertEqual(setting.Value, "")
            setting.Value = "TopLeft"
            context.Write()
        self.assertIn("as_initiate_edge = TopLeft",
                      path.read_text(encoding="utf-8"))


class MigrationHotCornerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.config = Path(self.temp.name)

    def profile(self, text):
        path = self.config / "compiz/compizconfig/Default.ini"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def read(self, path):
        return migration.read_ini(path)

    def test_old_top_left_corner_is_cleared_for_bottom_panel_themes(self):
        path = self.profile(
            "[expo]\nas_expo_edge = TopLeft\n[scale]\nas_initiate_edge =\n")
        migration.migrate_hot_corner(path, False)
        parser = self.read(path)
        self.assertEqual(parser["expo"].get("as_expo_edge", "missing"), "")
        self.assertEqual(parser["scale"].get("as_initiate_edge", "missing"), "")

    def test_top_panel_theme_gets_the_corner(self):
        path = self.profile(
            "[expo]\nas_expo_edge = TopLeft\n[scale]\nas_initiate_edge =\n")
        migration.migrate_hot_corner(path, True)
        parser = self.read(path)
        self.assertEqual(parser["scale"].get("as_initiate_edge", "missing"),
                         "TopLeft")
        self.assertEqual(parser["expo"].get("as_expo_edge", "missing"), "")

    def test_a_user_chosen_corner_is_kept(self):
        path = self.profile(
            "[expo]\nas_expo_edge = BottomRight\n"
            "[scale]\nas_initiate_edge = TopRight\n")
        migration.migrate_hot_corner(path, False)
        parser = self.read(path)
        self.assertEqual(parser["expo"].get("as_expo_edge", "missing"),
                         "BottomRight")
        self.assertEqual(parser["scale"].get("as_initiate_edge", "missing"),
                         "TopRight")

    def test_missing_profile_is_a_no_op(self):
        migration.migrate_hot_corner(
            self.config / "compiz/compizconfig/Default.ini", False)
        self.assertFalse((self.config / "compiz").exists())

    def test_current_theme_hot_corner_follows_the_active_theme(self):
        bin_dir = self.config / "bin"
        bin_dir.mkdir()
        gsettings = bin_dir / "gsettings"
        gsettings.write_text("#!/bin/bash\nprintf \"'Spaced-Clear'\\n\"\n")
        gsettings.chmod(0o755)
        registry = self.config / "themes.json"
        registry.write_text(json.dumps({"themes": [
            {"id": "spaced-clear", "gtk_theme": "Spaced-Clear",
             "hot_corner": False},
            {"id": "macos", "gtk_theme": "Spaced-MacOS", "hot_corner": True},
        ]}), encoding="utf-8")
        with mock.patch.object(migration, "THEMES_JSON", registry), \
                mock.patch.dict(os.environ,
                                {"PATH": f"{bin_dir}:{os.environ.get('PATH', '')}"}):
            self.assertFalse(migration.current_theme_hot_corner())
            gsettings.write_text("#!/bin/bash\nprintf \"'Spaced-MacOS'\\n\"\n")
            self.assertTrue(migration.current_theme_hot_corner())

    def test_a_theme_table_without_hot_corner_waits(self):
        bin_dir = self.config / "bin"
        bin_dir.mkdir()
        gsettings = bin_dir / "gsettings"
        gsettings.write_text("#!/bin/bash\nprintf \"'Spaced-Clear'\\n\"\n")
        gsettings.chmod(0o755)
        registry = self.config / "themes.json"
        registry.write_text(json.dumps({"themes": [
            {"id": "spaced-clear", "gtk_theme": "Spaced-Clear"},
        ]}), encoding="utf-8")
        with mock.patch.object(migration, "THEMES_JSON", registry), \
                mock.patch.dict(os.environ,
                                {"PATH": f"{bin_dir}:{os.environ.get('PATH', '')}"}):
            self.assertIsNone(migration.current_theme_hot_corner())

    def test_migrate_applies_the_corner_once_behind_its_marker(self):
        path = self.profile(
            "[core]\nas_active_plugins = core;scale;\n"
            "[expo]\nas_expo_edge = TopLeft\n[scale]\nas_initiate_edge =\n")
        bin_dir = self.config / "bin"
        bin_dir.mkdir()
        gsettings = bin_dir / "gsettings"
        gsettings.write_text(
            '#!/bin/bash\n'
            'case "$1 $2 $3" in\n'
            '  "get org.mate.interface gtk-theme") printf "'"'"'Spaced-Clear'"'"'\\n" ;;\n'
            '  "get org.mate.background picture-filename") printf "\\n" ;;\n'
            '  *) exit 1 ;;\n'
            'esac\n')
        gsettings.chmod(0o755)
        registry = self.config / "themes.json"
        registry.write_text(json.dumps({"themes": [
            {"id": "spaced-clear", "gtk_theme": "Spaced-Clear",
             "hot_corner": False},
        ]}), encoding="utf-8")
        with mock.patch.object(migration, "THEMES_JSON", registry), \
                mock.patch.dict(os.environ,
                                {"PATH": f"{bin_dir}:{os.environ.get('PATH', '')}"}):
            migration.migrate(self.config)
        parser = self.read(path)
        self.assertEqual(parser["expo"].get("as_expo_edge", "missing"), "")
        self.assertEqual(parser["scale"].get("as_initiate_edge", "missing"), "")
        marker = self.config / "spaced/desktop-migration-12.26.2-hot-corner-v1"
        self.assertTrue(marker.exists())
        # One-time: a corner the user sets afterwards is never touched again.
        parser["scale"]["as_initiate_edge"] = "TopRight"
        with open(path, "w", encoding="utf-8") as stream:
            parser.write(stream)
        with mock.patch.object(migration, "THEMES_JSON", registry), \
                mock.patch.dict(os.environ,
                                {"PATH": f"{bin_dir}:{os.environ.get('PATH', '')}"}):
            migration.migrate(self.config)
        parser = self.read(path)
        self.assertEqual(parser["scale"].get("as_initiate_edge", "missing"),
                         "TopRight")


if __name__ == "__main__":
    unittest.main()