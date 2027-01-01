"""Roadmap rows a03-4, a03-5 and a03-10: the theme switcher must skip
toplevels the session does not have, report a broken theme registry with its
own message and exit status, and never overwrite a picture mode the user
chose. The real switcher runs against a disposable registry and a
store-based fake gsettings; nothing touches the real desktop."""
import json
import os
import subprocess
import tempfile
import time
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SWITCHER = ROOT / "overlays/usr/local/bin/spaced-switch-theme"
REGISTRY = ROOT / "overlays/usr/share/spaced-themes/themes.json"


class SwitcherHarness(unittest.TestCase):
    """Run the real switcher against a disposable registry and fake gsettings."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.home = self.root / "home"
        self.config = self.home / ".config"
        self.config.mkdir(parents=True)
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.state = self.root / "state"
        self.state.mkdir()
        self.themes_dir = self.root / "themes"
        self.themes_dir.mkdir()
        (self.themes_dir / "themes.json").write_text(
            REGISTRY.read_text(encoding="utf-8"), encoding="utf-8")
        # A store-based gsettings: writable fails so the guarded blocks stay
        # skipped, list-keys succeeds so the toplevel body runs, and the two
        # keys these rows read come from per-test state files. Every set is
        # recorded for the assertions below.
        for name, body in (
            ("gsettings",
             '#!/bin/bash\n'
             'case "$1" in\n'
             '  writable) exit 1 ;;\n'
             '  list-keys) exit 0 ;;\n'
             '  get)\n'
             '    case "$2 $3" in\n'
             '      "org.mate.panel toplevel-id-list")\n'
             '        cat "$TEST_STATE/toplevels" 2>/dev/null ;;\n'
             '      "org.mate.background picture-options")\n'
             '        cat "$TEST_STATE/picture-options" 2>/dev/null ;;\n'
             '      "org.mate.Marco.general button-layout")\n'
             '        cat "$TEST_STATE/button-layout" 2>/dev/null ;;\n'
             '    esac\n'
             '    ;;\n'
             '  set|reset) printf "%s\\n" "$*" >> "$TEST_STATE/settings-writes" ;;\n'
             'esac\n'),
            ("logger",
             '#!/bin/bash\nprintf "%s\\n" "$*" >> "$TEST_STATE/logger-calls"\n'),
            ("pgrep", '#!/bin/bash\nexit 1\n'),
            ("pkill", '#!/bin/bash\nexit 0\n'),
        ):
            path = self.bin / name
            path.write_text(body, encoding="utf-8")
            path.chmod(0o755)
        # An isolated copy of the real switcher: the registry is the disposable
        # one above and every absolute helper path becomes a log stub, so no
        # shipped helper or dock ever runs for real.
        script = SWITCHER.read_text(encoding="utf-8")
        script = script.replace("/usr/share/spaced-themes", str(self.themes_dir))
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
        script = script.replace("/usr/lib/spaced-linux/spaced-tiling",
                                str(self.bin / "spaced-tiling"))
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
        return subprocess.run(["bash", str(self.script), theme_id],
                              env=self.env, capture_output=True, text=True,
                              timeout=60)

    def writes(self):
        path = self.state / "settings-writes"
        return path.read_text(encoding="utf-8").splitlines() if path.exists() else []


class SwitcherToplevelTests(SwitcherHarness):
    """a03-4: the panel switch must skip toplevels the session does not have."""

    def test_a_single_toplevel_session_is_not_forced_into_the_other_edge(self):
        (self.state / "toplevels").write_text("['bottom']\n", encoding="utf-8")
        result = self.switch("spaced-clear")
        self.assertEqual(result.returncode, 0, result.stderr)
        writes = self.writes()
        self.assertTrue(any("toplevels/bottom/" in line for line in writes),
                        f"the main toplevel was never themed: {writes}")
        self.assertFalse(any("toplevels/top/" in line for line in writes),
                         "the switcher wrote into a toplevel the session does not have")

    def test_a_second_toplevel_keeps_its_own_settings(self):
        (self.state / "toplevels").write_text("['bottom', 'top']\n", encoding="utf-8")
        result = self.switch("macos")
        self.assertEqual(result.returncode, 0, result.stderr)
        writes = self.writes()
        self.assertTrue(any("toplevels/bottom/ orientation" in line for line in writes),
                        f"the main toplevel never received the theme orientation: {writes}")
        self.assertFalse(any("/toplevels/top/" in line for line in writes),
                         "a second toplevel was forced onto the theme's edge")

    def test_an_unreadable_toplevel_list_falls_back_to_bottom(self):
        result = self.switch("spaced-clear")
        self.assertEqual(result.returncode, 0, result.stderr)
        writes = self.writes()
        self.assertTrue(any("toplevels/bottom/" in line for line in writes),
                        f"the fallback toplevel was never themed: {writes}")


class TilingTests(SwitcherHarness):
    """#680: tiles are for the Hyprland theme, and gone before the next one."""

    def setUp(self):
        super().setUp()
        tiling = self.bin / "spaced-tiling"
        tiling.write_text('#!/bin/bash\necho tiling >> "$TEST_STATE/helper-calls"\n'
                          'ls -l /proc/$$/fd > "$TEST_STATE/tiling-files"\n')
        tiling.chmod(0o755)
        (self.bin / "pkill").write_text(
            '#!/bin/bash\n[[ $* == *spaced-tiling* ]] && echo stop-tiling >> "$TEST_STATE/helper-calls"\n')
        (self.bin / "spaced-theme-opacity").write_text(
            '#!/bin/bash\necho "compiz $1" >> "$TEST_STATE/helper-calls"\n')

    def calls(self, theme):
        path = self.state / "helper-calls"
        path.unlink(missing_ok=True)
        self.assertEqual(self.switch(theme).returncode, 0)
        for _ in range(50):
            calls = path.read_text().splitlines()
            if theme != "hyprland" or "tiling" in calls:
                break
            time.sleep(0.1)
        return [c for c in calls if "tiling" in c or c.startswith("compiz")]

    def test_hyprland_tiles_after_compiz_has_its_keys(self):
        self.assertEqual(self.calls("hyprland"), ["compiz hyprland", "tiling"])
        time.sleep(0.2)
        self.assertNotIn("spaced-switch-theme.lock", (self.state / "tiling-files").read_text())

    def test_every_other_theme_stops_the_tiles_first(self):
        for theme in json.loads(REGISTRY.read_text())["themes"]:
            if theme["id"] != "hyprland":
                with self.subTest(theme=theme["id"]):
                    self.assertEqual(self.calls(theme["id"]), ["stop-tiling", f"compiz {theme['id']}"])


class SwitcherStuckStepTests(SwitcherHarness):
    """A step that never comes back (it waited for the X server while holding
    the switch lock) froze that switch and every later one."""

    def test_a_stuck_step_is_stopped_and_tried_once_more(self):
        stub = self.bin / "spaced-theme-opacity"
        stub.write_text('#!/bin/bash\n'
                        'printf "opacity\\n" >> "$TEST_STATE/helper-calls"\n'
                        'exec sleep 300\n', encoding="utf-8")
        self.env["SPACED_SWITCH_STEP_LIMIT"] = "1"
        result = self.switch("winxp")
        self.assertEqual(result.returncode, 0, result.stderr)
        calls = (self.state / "helper-calls").read_text(encoding="utf-8")
        self.assertEqual(calls.count("opacity\n"), 2)
        self.assertIn("did not finish", (self.state / "logger-calls").read_text())


class SwitcherButtonLayoutTests(SwitcherHarness):
    """macOS puts its window buttons on the left (#502); every other theme puts
    them back, and a layout of the user's own is never touched."""

    DEFAULT = "'menu:minimize,maximize,close'"
    MACOS = "'close,minimize,maximize:'"

    def layout_writes(self, current, theme):
        (self.state / "button-layout").write_text(current + "\n", encoding="utf-8")
        result = self.switch(theme)
        self.assertEqual(result.returncode, 0, result.stderr)
        return [line for line in self.writes() if "button-layout" in line]

    def test_macos_moves_the_buttons_to_the_left(self):
        self.assertEqual(self.layout_writes(self.DEFAULT, "macos"),
                         ["set org.mate.Marco.general button-layout close,minimize,maximize:"])

    def test_leaving_macos_puts_them_back(self):
        self.assertEqual(self.layout_writes(self.MACOS, "spaced-clear"),
                         ["reset org.mate.Marco.general button-layout"])

    def test_the_users_own_layout_survives(self):
        for theme in ("macos", "spaced-clear"):
            self.assertEqual(self.layout_writes("'menu:close'", theme), [])


class SwitcherRegistryTests(SwitcherHarness):
    """a03-5: a broken theme registry must not look like a typo."""

    def test_an_unknown_theme_id_keeps_the_unknown_theme_message(self):
        result = self.switch("no-such-theme")
        self.assertEqual(result.returncode, 1)
        self.assertIn("Unknown Spaced Linux theme", result.stderr)

    def test_a_missing_registry_reports_a_read_failure(self):
        (self.themes_dir / "themes.json").unlink()
        result = self.switch("spaced-clear")
        self.assertEqual(result.returncode, 3)
        self.assertIn("themes.json", result.stderr)
        self.assertNotIn("Unknown Spaced Linux theme", result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_a_corrupt_registry_reports_a_read_failure(self):
        (self.themes_dir / "themes.json").write_text("{not json", encoding="utf-8")
        result = self.switch("spaced-clear")
        self.assertEqual(result.returncode, 3)
        self.assertIn("themes.json", result.stderr)
        self.assertNotIn("Unknown Spaced Linux theme", result.stderr)
        self.assertNotIn("Traceback", result.stderr)


class SwitcherWallpaperModeTests(SwitcherHarness):
    """a03-10: a picture mode the user chose must survive a theme switch."""

    def setUp(self):
        super().setUp()
        # A self-contained registry so the wallpaper file always exists.
        self.wallpaper = self.root / "wallpaper.png"
        self.wallpaper.write_bytes(b"")
        (self.themes_dir / "themes.json").write_text(json.dumps({"themes": [{
            "id": "test-theme", "name": "Test Theme",
            "gtk_theme": "Spaced-Linux-Dark",
            "wallpaper": str(self.wallpaper),
            "panel_layout": "spaced-linux", "panel_position": "bottom",
            "panel_size": 30, "panel_color": "", "panel_opacity": 65535,
            "panel_dark": True, "cairo_dock": False, "dark": True,
            "hot_corner": False}]}, indent=2) + "\n", encoding="utf-8")

    def test_a_user_picture_mode_is_not_forced_back_to_zoom(self):
        (self.state / "picture-options").write_text("'stretch'\n", encoding="utf-8")
        result = self.switch("test-theme")
        self.assertEqual(result.returncode, 0, result.stderr)
        writes = self.writes()
        self.assertTrue(any("picture-filename" in line for line in writes),
                        f"the wallpaper itself was not applied: {writes}")
        self.assertFalse(any("picture-options" in line for line in writes),
                         "the user's picture mode was overwritten")

    def test_the_schema_default_mode_still_gets_zoom(self):
        # No picture-options state: the key holds the schema default (zoom),
        # so the switcher may keep enforcing it.
        result = self.switch("test-theme")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(any("picture-options zoom" in line for line in self.writes()),
                        f"the default mode was not enforced: {self.writes()}")

    def test_an_explicit_zoom_mode_is_left_at_zoom(self):
        (self.state / "picture-options").write_text("'zoom'\n", encoding="utf-8")
        result = self.switch("test-theme")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(any("picture-options zoom" in line for line in self.writes()))



class DockVisibilityTests(SwitcherHarness):
    def prepare_dock(self):
        default = self.root / "default-dock"
        default.mkdir()
        (default / "cairo-dock.conf").write_text("[Accessibility]\nvisibility=1\nmodules=sample\n")
        launchers = self.themes_dir / "cairo-dock/launchers"
        launchers.mkdir(parents=True)
        (launchers.parent / "hyprland.conf").write_text("[Position]\ny gap=10\n")
        for name in ("spaced-dock-absent", "spaced-dock-supervise"):
            stub = self.bin / name
            stub.write_text("#!/bin/sh\nexit 0\n")
            stub.chmod(0o755)
        preset = ROOT / "overlays/usr/lib/spaced-linux/spaced-dock-preset"
        (self.bin / "spaced-dock-preset").symlink_to(preset)
        self.script.write_text(self.script.read_text()
            .replace("/usr/share/cairo-dock/themes/Default-Single", str(default))
            .replace("/usr/lib/spaced-linux/spaced-dock-supervise",
                     str(self.bin / "spaced-dock-supervise")))

    def test_longer_running_profile_does_not_match_macos(self):
        self.prepare_dock()
        wanted = self.root / "cache/spaced/dock-wanted"
        profile = self.config / "cairo-dock"
        # The fake process must never signal a real PID.
        self.script.write_text("kill() { :; }\n" + self.script.read_text())
        stub = self.bin / "pgrep"
        for suffix in ("-hyprland", ""):
            stub.write_text('#!/bin/sh\necho "123 cairo-dock -c -f -a -d '
                            f'{profile}{suffix}"\n')
            if wanted.exists():
                wanted.unlink()
            self.assertEqual(self.switch("macos").returncode, 0)
            if suffix:
                self.assertEqual(wanted.read_text().strip(), str(profile))
            else:
                self.assertFalse(wanted.exists())

    def test_dock_preferences_survive_login_and_theme_switch(self):
        self.prepare_dock()
        for theme, profile in (("macos", "cairo-dock"), ("hyprland", "cairo-dock-hyprland")):
            with self.subTest(theme=theme):
                self.assertEqual(self.switch(theme).returncode, 0)
                path = self.config / profile / "current_theme/cairo-dock.conf"
                self.assertIn("visibility=0", path.read_text())
                path.write_text("[Accessibility]\nvisibility=3\nmodules=clock\n[Position]\ny gap=0\n")
                subprocess.run(["bash", str(self.script), theme, "--login"],
                               env=self.env, check=True, capture_output=True, timeout=30)
                self.assertIn("visibility=3", path.read_text())
                self.assertEqual(self.switch("linux-dark").returncode, 0)
                self.assertEqual(self.switch(theme).returncode, 0)
                self.assertIn("visibility=3", path.read_text())
                self.assertIn("modules=clock", path.read_text())
                if theme == "hyprland":
                    self.assertIn("y gap=10", path.read_text())
        # Upgrade a shared dock with a custom launcher, then log into each
        # desktop again. Both start with the user's settings and diverge.
        shared = self.config / "cairo-dock/current_theme"
        android = self.config / "cairo-dock-android/current_theme"
        (shared / "launchers/custom.desktop").write_text("custom")
        self.assertEqual(self.switch("android").returncode, 0)
        self.assertEqual((android / "launchers/custom.desktop").read_text(), "custom")
        conf = android / "cairo-dock.conf"
        self.assertIn("visibility=3", conf.read_text())
        conf.write_text("[Accessibility]\nvisibility=2\nmodules=battery\n")
        for theme in ("macos", "android"):
            subprocess.run(["bash", str(self.script), theme, "--login"],
                           env=self.env, check=True, capture_output=True, timeout=30)
        self.assertIn("visibility=3", (shared / "cairo-dock.conf").read_text())
        self.assertIn("modules=clock", (shared / "cairo-dock.conf").read_text())
        self.assertIn("visibility=2", conf.read_text())
        self.assertIn("modules=battery", conf.read_text())
        wanted = self.root / "cache/spaced/dock-wanted"
        self.assertEqual(wanted.read_text().strip(), str(android.parent))


class SwitcherMigrationTests(SwitcherHarness):
    def test_completed_theme_migration_does_not_launch(self):
        self.env["XDG_DATA_HOME"] = str(self.root / "data")
        flatpak = self.bin / "flatpak"
        flatpak.write_text("#!/bin/sh\nexit 0\n")
        flatpak.chmod(0o755)
        stub = self.bin / "spaced-flatpak-theme-migration"
        stub.write_text('#!/bin/sh\necho run >> "$TEST_STATE/migration"\n')
        marker = self.config / "spaced/flatpak-theme-10.26.1"
        for completed in (False, True):
            if completed:
                marker.touch()
            result = self.switch("spaced-clear")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual((self.state / "migration").read_text(), "run\n")


if __name__ == "__main__":
    unittest.main()
