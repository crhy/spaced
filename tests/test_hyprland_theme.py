import importlib.machinery
import importlib.util
import json
import subprocess
import os
import re
import shutil
import struct
import sys
import tempfile
import unittest
import unittest.mock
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


class HyprlandThemeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = json.loads(REGISTRY.read_text(encoding="utf-8"))["themes"]
        cls.themes = {theme["id"]: theme for theme in cls.registry}

    def test_registry_stays_a_list(self):
        # Spaced Themer, Welcome and the session scripts read "themes" as a
        # list; a keyed object would break every one of them.
        self.assertIsInstance(self.registry, list)

    def test_registry_entry_describes_the_top_bar_theme(self):
        entry = self.themes["hyprland"]
        self.assertEqual("Hyprland", entry["name"])
        self.assertEqual("Spaced-Hyprland", entry["gtk_theme"])
        self.assertEqual("/usr/share/backgrounds/spaced/hyprland.jpg",
                         entry["wallpaper"])
        self.assertEqual("spaced-hyprland", entry["panel_layout"])
        self.assertEqual("top", entry["panel_position"])
        self.assertEqual(26, entry["panel_size"])
        self.assertEqual("#0d0a14", entry["panel_color"])
        self.assertEqual(20000, entry["panel_opacity"])
        self.assertTrue(entry["panel_dark"])
        self.assertTrue(entry["cairo_dock"])
        self.assertTrue(entry["dark"])

    def test_theme_assets_exist(self):
        theme_root = THEME_ROOT / "Spaced-Hyprland"
        for relative in ("index.theme", "gtk-2.0/gtkrc", "gtk-3.0/gtk.css",
                         "gtk-3.0/index.theme", "metacity-1/index.theme",
                         "metacity-1/metacity-theme-1.xml",
                         "metacity-1/metacity-theme-3.xml"):
            with self.subTest(relative=relative):
                self.assertTrue((theme_root / relative).is_file(), relative)
        self.assertTrue((OVERLAY / "usr/share/icons/Spaced-Icons-Hyprland"
                         / "index.theme").is_file())
        self.assertTrue((OVERLAY / "usr/share/mate-panel/layouts"
                         / "spaced-hyprland.layout").is_file())

    def test_layout_is_a_thin_top_bar(self):
        layout = (OVERLAY / "usr/share/mate-panel/layouts"
                  / "spaced-hyprland.layout").read_text(encoding="utf-8")
        self.assertIn("orientation=top", layout)
        self.assertIn("size=26", layout)

    def test_the_clock_is_centred_not_parked_at_the_end(self):
        layout = (OVERLAY / "usr/share/mate-panel/layouts"
                  / "spaced-hyprland.layout").read_text(encoding="utf-8")
        clock = layout.split("[Object clock]")[1].split("[")[0]
        self.assertIn("relative-to-edge=center", clock)
        self.assertIn("position=0", clock)

    def test_wallpaper_is_4k_and_catalogued(self):
        wallpaper = OVERLAY / "usr/share/backgrounds/spaced/hyprland.jpg"
        width, height = jpeg_size(wallpaper)
        # rhY's own 1920x1080 wallpaper (2026-12-09); any 16:9 at least 1080p.
        self.assertGreaterEqual(width, 1920)
        self.assertEqual(width * 9, height * 16)
        catalog = (OVERLAY / "usr/share/mate-background-properties"
                   / "spaced-linux.xml").read_text(encoding="utf-8")
        self.assertIn("/usr/share/backgrounds/spaced/hyprland.jpg", catalog)

    def test_metacity_identity_is_not_inherited_from_the_source_theme(self):
        for name in ("metacity-theme-1.xml", "metacity-theme-3.xml"):
            text = (THEME_ROOT / "Spaced-Hyprland" / "metacity-1"
                    / name).read_text(encoding="utf-8")
            with self.subTest(name=name):
                self.assertIn("<name>Spaced-Hyprland</name>", text)
                self.assertNotIn("Spaced-Win7Aero-Dark", text)

    def test_switch_theme_gives_hyprland_the_translucent_terminal(self):
        script = (BIN / "spaced-switch-theme").read_text(encoding="utf-8")
        self.assertRegex(script, r"win7\|win7-aero-dark\|hyprland\|hyprspaced\|spaced-clear\)")

    def test_opacity_helper_treats_hyprland_as_translucent(self):
        loader = importlib.machinery.SourceFileLoader(
            "spaced_theme_opacity", str(BIN / "spaced-theme-opacity"))
        spec = importlib.util.spec_from_loader("spaced_theme_opacity", loader)
        module = importlib.util.module_from_spec(spec)
        loader.exec_module(module)
        self.assertIn("hyprland", module.TRANSLUCENT_THEME_IDS)
        self.assertTrue(module.TRANSLUCENT_THEME_IDS
                        >= {"win7", "win7-aero-dark"})


class HyprlandGlassOptInTests(unittest.TestCase):
    """Glass is opt-in by window class (#445; rhY 2026-12-09): the old
    catch-all frosted every Normal/Dialog window, so rhYciv showed the
    desktop icons through the game.  Games, video players, browsers, image
    viewers and Office must never be see-through."""

    # Window classes (WM_CLASS res_class) that suit glass.  The MATE and
    # Spaced classes were measured on the desktop with xprop under Xvfb;
    # the MATE settings dialogs share one regex; Xfce4-terminal and Tilix
    # are the task's named terminals.
    GLASS_CLASSES = (
        "Mate-terminal",
        "Xfce4-terminal",
        "Tilix",
        "Caja",
        "Pluma",
        "Mate-appearance-properties",
        "Mate-network-properties",
        "Spaced-update.py",
        "Spaced-gpu-manager.py",
        "Spaced-sound-manager.py",
        "Spaced-wallpaper-dialog",
        "Spaced System Info",
        "org.spacedlinux.Monitor",
    )
    # Games, Steam and browsers stay fully opaque.
    OPAQUE_CLASSES = (
        "rhYciv",
        "steam_app_123",
        "Brave-browser",
    )

    @staticmethod
    def frosts_class(rule, window_class):
        """Whether a Compiz opacity match rule frosts a window class:
        "class=<pattern>" rules match the class with a regex (compiz match
        expressions); every other rule (type=...) never matches a class."""
        if not rule.startswith("class="):
            return False
        return re.search(rule[len("class="):], window_class) is not None

    def rules(self):
        return load_opacity_helper("spaced_theme_opacity_glass").HYPRLAND_RULES

    def test_no_rule_frosts_every_normal_window(self):
        for match, _value in self.rules():
            self.assertNotIn("type=Normal", match)

    def test_every_glass_class_is_matched(self):
        rules = self.rules()
        for window_class in self.GLASS_CLASSES:
            with self.subTest(window_class=window_class):
                self.assertTrue(any(self.frosts_class(match, window_class)
                                    for match, _value in rules), window_class)

    def test_games_steam_browsers_stay_opaque(self):
        rules = self.rules()
        for window_class in self.OPAQUE_CLASSES:
            with self.subTest(window_class=window_class):
                self.assertFalse(any(self.frosts_class(match, window_class)
                                     for match, _value in rules), window_class)

    def test_dock_and_brisk_keep_their_glass(self):
        values = dict(self.rules())
        self.assertEqual(78, values["type=Dock"])
        self.assertEqual(85, values["class=Brisk-menu"])

    def test_the_legacy_catch_all_is_removed_and_user_rules_are_not(self):
        module = load_opacity_helper("spaced_theme_opacity_legacy")
        # The unreleased 12.26 dev rule that frosted every window:
        self.assertTrue(module.is_legacy_catch_all(
            "(type=Normal | type=Dialog) & !state=fullscreen"))
        self.assertFalse(module.is_legacy_catch_all("type=Dock"))
        self.assertFalse(module.is_legacy_catch_all("class=Mate-terminal"))
        self.assertFalse(module.is_legacy_catch_all("type=Normal"))


def weak_gpu_card(pci="0000:10:00.0", name="AMD Radeon 610M", integrated=True,
                  vram=512, driving=True):
    """Fake GPU facts shaped like spaced_gpu.discover() output."""
    return dict(pci=pci, driver="amdgpu", vendor="AMD", name=name,
                integrated=integrated, vram_total=vram,
                connectors=[dict(status="connected" if driving else "disconnected",
                                 enabled="enabled" if driving else "disabled",
                                 name="HDMI-A-2")])


def discrete_gpu_card(vram=8192, driving=True):
    return weak_gpu_card(pci="0000:01:00.0", name="NVIDIA GeForce RTX 4070",
                         integrated=False, vram=vram, driving=driving)


class HyprlandWeakGpuTests(unittest.TestCase):
    """Blur adapts to weak built-in graphics (#445; rhY 2026-12-09): the
    Radeon 610M (2 CUs, 512 MB UMA) at 3840x2160 makes Compiz blur cost
    frame rate, so blur goes off while dock/menu translucency stays; a
    user marker forces blur back on."""

    def module(self):
        return load_opacity_helper("spaced_theme_opacity_weak")

    def test_integrated_gpu_at_4k_turns_blur_off(self):
        self.assertTrue(self.module().blur_on_weak_gpu([weak_gpu_card()], 3840))

    def test_discrete_gpu_at_4k_keeps_blur(self):
        self.assertFalse(self.module().blur_on_weak_gpu([discrete_gpu_card()], 3840))

    def test_integrated_gpu_at_full_hd_keeps_blur(self):
        self.assertFalse(self.module().blur_on_weak_gpu([weak_gpu_card()], 1920))

    def test_the_width_threshold_is_wider_than_2560(self):
        module = self.module()
        self.assertFalse(module.blur_on_weak_gpu([weak_gpu_card()], 2560))
        self.assertTrue(module.blur_on_weak_gpu([weak_gpu_card()], 2561))

    def test_under_2gb_dedicated_vram_counts_as_weak(self):
        self.assertTrue(self.module().blur_on_weak_gpu(
            [discrete_gpu_card(vram=1536)], 3840))

    def test_unknown_vram_on_a_discrete_card_keeps_blur(self):
        self.assertFalse(self.module().blur_on_weak_gpu(
            [discrete_gpu_card(vram=None)], 3840))

    def test_a_card_that_drives_no_screen_never_counts(self):
        self.assertFalse(self.module().blur_on_weak_gpu(
            [weak_gpu_card(driving=False), discrete_gpu_card()], 3840))

    def test_no_gpu_facts_or_no_width_keep_blur(self):
        module = self.module()
        self.assertFalse(module.blur_on_weak_gpu([], 3840))
        self.assertFalse(module.blur_on_weak_gpu(None, 3840))
        self.assertFalse(module.blur_on_weak_gpu([weak_gpu_card()], None))

    def test_the_force_marker_overrides_the_weak_gpu_rule(self):
        with tempfile.TemporaryDirectory() as config:
            os.environ["XDG_CONFIG_HOME"] = config
            try:
                mod = load_opacity_helper("spaced_theme_opacity_force_off")
                self.assertFalse(mod.force_blur())
                marker = os.path.join(config, "spaced", "hyprland-force-blur")
                os.makedirs(os.path.dirname(marker))
                open(marker, "w", encoding="utf-8").close()
                mod = load_opacity_helper("spaced_theme_opacity_force_on")
                self.assertTrue(mod.force_blur())
                self.assertEqual(marker, mod.FORCE_BLUR_MARKER)
            finally:
                os.environ.pop("XDG_CONFIG_HOME", None)

    def test_screen_width_is_parsed_from_xdpyinfo(self):
        module = self.module()
        text = ("name extension    XKEYSYMDB\n"
                "screen number     0\n"
                "dimensions:    3840x2160 pixels (1016x571 millimeters)\n")
        self.assertEqual(3840, module.parse_screen_width(text))
        self.assertIsNone(module.parse_screen_width("screen number 0"))

    def test_screen_width_without_x_is_none(self):
        # make check runs under xvfb-run, so take the display away explicitly.
        saved = os.environ.pop("DISPLAY", None)
        try:
            self.assertIsNone(self.module().screen_width())
        finally:
            if saved is not None:
                os.environ["DISPLAY"] = saved

    def test_the_blur_notice_never_raises_when_notify_send_is_missing(self):
        old_path = os.environ.get("PATH")
        os.environ["PATH"] = ""
        try:
            self.module().notify_blur_off()
        finally:
            if old_path is None:
                os.environ.pop("PATH", None)
            else:
                os.environ["PATH"] = old_path


class PanelArrangeTests(unittest.TestCase):
    """spaced-panel-arrange against a fake gsettings/dconf store (issue #445)."""

    def setUp(self):
        import tempfile
        self.tmp = Path(tempfile.mkdtemp())
        self.store = self.tmp / "store.json"
        self.store.write_text(json.dumps({
            "org.mate.panel|object-id-list": "['brisk-menu', 'window-list', 'notification-area', 'clock', 'show-desktop']",
            "org.mate.panel|toplevel-id-list": "['bottom']",
            "org.mate.panel.object:/org/mate/panel/objects/clock/|toplevel-id": "'bottom'",
            "org.mate.panel.object:/org/mate/panel/objects/clock/|position": "66",
            "org.mate.panel.object:/org/mate/panel/objects/clock/|panel-right-stick": "true",
            "org.mate.panel.object:/org/mate/panel/objects/clock/|relative-to-edge": "'end'",
            "org.mate.panel.object:/org/mate/panel/objects/clock/|applet-iid": "'ClockAppletFactory::ClockApplet'",
            "org.mate.panel.object:/org/mate/panel/objects/window-list/|applet-iid": "'WnckletFactory::WindowListApplet'",
            "org.mate.panel.object:/org/mate/panel/objects/show-desktop/|applet-iid": "'WnckletFactory::ShowDesktopApplet'",
        }))
        bin_dir = self.tmp / "bin"
        bin_dir.mkdir()
        fake = (
            "#!/usr/bin/python3\n"
            "import json, sys\n"
            f"p = {str(self.store)!r}\n"
            "d = json.load(open(p))\n"
            "a = sys.argv[1:]\n"
            "obj = 'org.mate.panel.object:'\n"
            "if sys.argv[0].endswith('gsettings'):\n"
            "    if a[0] == 'get': print(d.get(a[1] + '|' + a[2], ''))\n"
            "    elif a[0] == 'set': d[a[1] + '|' + a[2]] = a[3]\n"
            "else:\n"
            "    path = a[-1]\n"
            "    if a[0] == 'dump':\n"
            "        keys = [k.split('|', 1)[1] + '=' + v for k, v in d.items() if k.startswith(obj + path + '|')]\n"
            "        print('[/]\\n' + '\\n'.join(keys) if keys else '')\n"
            "    elif a[0] == 'load':\n"
            "        for line in sys.stdin.read().splitlines():\n"
            "            if '=' in line: k, v = line.split('=', 1); d[obj + path + '|' + k] = v\n"
            "    elif a[0] == 'reset': d['reset|' + path] = 'yes'\n"
            "json.dump(d, open(p, 'w'))\n"
        )
        for name in ("gsettings", "dconf"):
            tool = bin_dir / name
            tool.write_text(fake)
            tool.chmod(0o755)
        self.env = dict(os.environ, PATH=f"{bin_dir}:{os.environ['PATH']}",
                        XDG_CONFIG_HOME=str(self.tmp / "config"),
                        XDG_STATE_HOME=str(self.tmp / "state"),
                        XDG_RUNTIME_DIR=str(self.tmp / "run"),
                        # spaced-panel-arrange imports spaced_panel_recovery;
                        # without this the subprocess leaves __pycache__ in
                        # overlays, which check.sh rejects as bytecode.
                        PYTHONDONTWRITEBYTECODE='1')

    def run_arrange(self, *args):
        subprocess.run([str(OVERLAY / "usr/local/bin/spaced-panel-arrange"), *args],
                       env=self.env, check=True)
        return json.loads(self.store.read_text())

    def test_hyprland_centres_clock_and_keeps_tasks_without_a_dock(self):
        d = self.run_arrange("hyprland", "26", "#0d0a14", "20000")
        self.assertEqual("['brisk-menu', 'window-list', 'notification-area', 'clock', 'show-desktop']",
                         d["org.mate.panel|object-id-list"])
        # One bar only: MATE pushes a second top panel below the first.
        self.assertEqual("['bottom']", d["org.mate.panel|toplevel-id-list"])
        clock = "org.mate.panel.object:/org/mate/panel/objects/clock/|"
        self.assertEqual("'bottom'", d[clock + "toplevel-id"])
        self.assertEqual("false", d[clock + "panel-right-stick"])
        # MATE centres it itself; a pixel position would drift with resolution.
        self.assertEqual("'center'", d[clock + "relative-to-edge"])
        self.assertEqual("0", d[clock + "position"])

    def test_an_applet_whose_settings_cannot_be_saved_stays_on_the_bar(self):
        store = json.loads(self.store.read_text())
        del store["org.mate.panel.object:/org/mate/panel/objects/show-desktop/|applet-iid"]
        self.store.write_text(json.dumps(store))
        d = self.run_arrange("hyprland", "26", "", "")
        self.assertIn("show-desktop", d["org.mate.panel|object-id-list"])

    def test_the_old_separate_centre_panel_is_removed(self):
        store = json.loads(self.store.read_text())
        store["org.mate.panel|toplevel-id-list"] = "['bottom', 'spaced-centre']"
        self.store.write_text(json.dumps(store))
        d = self.run_arrange("hyprland", "26", "", "")
        self.assertEqual("['bottom']", d["org.mate.panel|toplevel-id-list"])
        self.assertEqual("yes", d["reset|/org/mate/panel/toplevels/spaced-centre/"])

    def test_other_themes_put_everything_back_and_twice_is_harmless(self):
        self.run_arrange("hyprland", "26", "", "")
        self.run_arrange("hyprland", "26", "", "")
        d = self.run_arrange("win7")
        self.assertEqual(
            sorted(['brisk-menu', 'window-list', 'notification-area', 'clock', 'show-desktop']),
            sorted(__import__("ast").literal_eval(d["org.mate.panel|object-id-list"])))
        self.assertEqual("['bottom']", d["org.mate.panel|toplevel-id-list"])
        clock = "org.mate.panel.object:/org/mate/panel/objects/clock/|"
        self.assertEqual("'bottom'", d[clock + "toplevel-id"])
        self.assertEqual("66", d[clock + "position"])
        self.assertEqual("true", d[clock + "panel-right-stick"])
        self.assertEqual("'end'", d[clock + "relative-to-edge"])
        self.assertEqual("'WnckletFactory::WindowListApplet'",
                          d["org.mate.panel.object:/org/mate/panel/objects/window-list/|applet-iid"])

    def panel(self, d):
        return __import__("ast").literal_eval(d["org.mate.panel|object-id-list"])

    def applied(self, theme):
        marker = self.tmp / "config/spaced/applied-theme"
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.write_text(theme + "\n")

    def test_the_window_list_goes_only_while_the_taskbar_dock_runs(self):
        for theme, gone in (("win11-dark", {"window-list"}),
                            ("ubuntu", {"window-list", "show-desktop"})):
            with self.subTest(theme=theme):
                self.applied(theme)
                before = self.panel(self.run_arrange(theme))
                self.assertEqual(set(before) - gone, set(self.panel(self.run_arrange("--dock-running"))))
                # Applying the same theme again must not bring a second taskbar.
                self.assertEqual(set(before) - gone, set(self.panel(self.run_arrange(theme))))
                d = self.run_arrange("--dock-gone")
                self.assertEqual(set(before), set(self.panel(d)))
                self.assertEqual("'WnckletFactory::WindowListApplet'",
                                 d["org.mate.panel.object:/org/mate/panel/objects/window-list/|applet-iid"])

    def test_a_theme_without_a_dock_gets_the_window_list_back(self):
        self.applied("macos")
        self.run_arrange("macos")
        self.run_arrange("--dock-running")
        self.applied("winxp")
        self.assertIn("window-list", self.panel(self.run_arrange("winxp")))
        self.assertIn("window-list", self.panel(self.run_arrange("--dock-running")))

    def test_windows_11_centres_the_menu_button_and_others_put_it_back(self):
        menu = "org.mate.panel.object:/org/mate/panel/objects/brisk-menu/|"
        store = json.loads(self.store.read_text())
        store.update({menu + "toplevel-id": "'bottom'", menu + "position": "0",
                      menu + "panel-right-stick": "false", menu + "relative-to-edge": "'start'",
                      menu + "applet-iid": "'BriskMenuFactory::BriskMenu'"})
        self.store.write_text(json.dumps(store))
        self.assertEqual("'center'", self.run_arrange("win11-light")[menu + "relative-to-edge"])
        self.assertEqual("'start'", self.run_arrange("winxp")[menu + "relative-to-edge"])

    def test_borrowed_settings_go_back_unless_the_user_changed_them(self):
        label = "com.solus-project.brisk-menu|label-visible"
        date = "org.mate.panel.applet.clock:/org/mate/panel/objects/clock/prefs/|show-date"
        store = json.loads(self.store.read_text())
        store.update({label: "true", date: "false"})
        self.store.write_text(json.dumps(store))
        d = self.run_arrange("win11-dark")
        self.assertEqual(("false", "true"), (d[label], d[date]))
        d = self.run_arrange("mint")      # wants no label either, but has no date
        self.assertEqual(("false", "false"), (d[label], d[date]))
        d["com.solus-project.brisk-menu|label-text"] = "'mine'"
        self.store.write_text(json.dumps(d))
        d = self.run_arrange("winxp")
        self.assertEqual("true", d[label])
        self.assertEqual("'mine'", d["com.solus-project.brisk-menu|label-text"])


class TrayOrderMigrationTests(unittest.TestCase):
    """The one-time tray-order migration of spaced-panel-arrange against a
    fake gsettings/dconf store: a panel that already exists in the old order
    is moved once to the documented [tray] [volume] [clock] [show desktop]
    order, marked done, and never touched again (#472)."""

    def setUp(self):
        import tempfile
        self.tmp = Path(tempfile.mkdtemp())
        self.store = self.tmp / "store.json"
        self.obj = "org.mate.panel.object:/org/mate/panel/objects/"
        self.store.write_text(json.dumps({
            "org.mate.panel|object-id-list": "['brisk-menu', 'window-list', 'notification-area', 'volume-control-applet', 'clock', 'show-desktop']",
            "org.mate.panel|toplevel-id-list": "['bottom']",
            self.obj + "notification-area/|applet-iid": "'NotificationAreaAppletFactory::NotificationArea'",
            self.obj + "notification-area/|toplevel-id": "'bottom'",
            self.obj + "notification-area/|position": "63",
            self.obj + "notification-area/|relative-to-edge": "'end'",
            self.obj + "notification-area/|locked": "true",
            self.obj + "volume-control-applet/|applet-iid": "'GvcAppletFactory::GvcApplet'",
            self.obj + "volume-control-applet/|toplevel-id": "'bottom'",
            self.obj + "volume-control-applet/|position": "60",
            self.obj + "volume-control-applet/|relative-to-edge": "'end'",
            self.obj + "volume-control-applet/|locked": "true",
            self.obj + "clock/|applet-iid": "'ClockAppletFactory::ClockApplet'",
            self.obj + "clock/|toplevel-id": "'bottom'",
            self.obj + "clock/|position": "66",
            self.obj + "clock/|relative-to-edge": "'end'",
            self.obj + "clock/|locked": "true",
        }))
        bin_dir = self.tmp / "bin"
        bin_dir.mkdir()
        fake = (
            "#!/usr/bin/python3\n"
            "import json, sys\n"
            f"p = {str(self.store)!r}\n"
            "d = json.load(open(p))\n"
            "a = sys.argv[1:]\n"
            "obj = 'org.mate.panel.object:'\n"
            "if sys.argv[0].endswith('gsettings'):\n"
            "    if a[0] == 'get': print(d.get(a[1] + '|' + a[2], ''))\n"
            "    elif a[0] == 'set': d[a[1] + '|' + a[2]] = a[3]\n"
            "else:\n"
            "    path = a[-1]\n"
            "    if a[0] == 'dump':\n"
            "        keys = [k.split('|', 1)[1] + '=' + v for k, v in d.items() if k.startswith(obj + path + '|')]\n"
            "        print('[/]\\n' + '\\n'.join(keys) if keys else '')\n"
            "    elif a[0] == 'load':\n"
            "        for line in sys.stdin.read().splitlines():\n"
            "            if '=' in line: k, v = line.split('=', 1); d[obj + path + '|' + k] = v\n"
            "    elif a[0] == 'reset': d['reset|' + path] = 'yes'\n"
            "json.dump(d, open(p, 'w'))\n"
        )
        for name in ("gsettings", "dconf"):
            tool = bin_dir / name
            tool.write_text(fake)
            tool.chmod(0o755)
        self.env = dict(os.environ, PATH=f"{bin_dir}:{os.environ['PATH']}",
                        XDG_CONFIG_HOME=str(self.tmp / "config"),
                        XDG_STATE_HOME=str(self.tmp / "state"),
                        XDG_RUNTIME_DIR=str(self.tmp / "run"),
                        # spaced-panel-arrange imports spaced_panel_recovery;
                        # without this the subprocess leaves __pycache__ in
                        # overlays, which check.sh rejects as bytecode.
                        PYTHONDONTWRITEBYTECODE='1')
        self.marker = self.tmp / "config" / "spaced" / "panel-tray-order-v2"

    def run_arrange(self, *args):
        subprocess.run([str(OVERLAY / "usr/local/bin/spaced-panel-arrange"), *args],
                       env=self.env, check=True)
        return json.loads(self.store.read_text())

    def test_old_order_is_swapped_once_and_the_marker_is_written(self):
        # rhY's 12.26.1 panel: tray 63, volume 60, clock 66 - the tray sat
        # between two icons, so its drag handle strip stayed visible (#472).
        d = self.run_arrange("win7")
        self.assertEqual("66", d[self.obj + "notification-area/|position"])
        self.assertEqual("63", d[self.obj + "volume-control-applet/|position"])
        self.assertEqual("60", d[self.obj + "clock/|position"])
        self.assertTrue(self.marker.is_file())

    def test_a_centred_clock_is_left_alone_while_the_end_group_moves(self):
        # Hyprland keeps its clock centred (#445): the migration moves the
        # tray and volume but never forces the centred clock into the group.
        store = json.loads(self.store.read_text())
        store[self.obj + "clock/|relative-to-edge"] = "'center'"
        self.store.write_text(json.dumps(store))
        d = self.run_arrange("win7")
        self.assertEqual("66", d[self.obj + "notification-area/|position"])
        self.assertEqual("63", d[self.obj + "volume-control-applet/|position"])
        self.assertEqual("66", d[self.obj + "clock/|position"])
        self.assertEqual("'center'", d[self.obj + "clock/|relative-to-edge"])
        self.assertTrue(self.marker.is_file())

    def test_second_run_does_nothing(self):
        self.run_arrange("win7")
        settled = json.loads(self.store.read_text())
        d = self.run_arrange("win7")
        self.assertEqual(settled, d)
        self.assertTrue(self.marker.is_file())

    def test_missing_applet_is_untouched(self):
        store = json.loads(self.store.read_text())
        store["org.mate.panel|object-id-list"] = \
            "['brisk-menu', 'window-list', 'notification-area', 'clock', 'show-desktop']"
        self.store.write_text(json.dumps(store))
        d = self.run_arrange("win7")
        self.assertEqual("63", d[self.obj + "notification-area/|position"])
        self.assertFalse(self.marker.is_file())


if __name__ == "__main__":
    unittest.main()

class DockPresetTests(unittest.TestCase):
    def test_preset_changes_only_its_keys_and_keeps_comments(self):
        import tempfile
        conf = Path(tempfile.mkdtemp()) / "cairo-dock.conf"
        conf.write_text("[Background]\n#i+ Corner radius\ncorner radius=10\nline width=2\n"
                        "[Icons]\nlauncher size=40;40;\nzoom max=1.75\n[Labels]\nstyle=0\n")
        subprocess.run([str(OVERLAY / "usr/lib/spaced-linux/spaced-dock-preset"),
                        str(OVERLAY / "usr/share/spaced-themes/cairo-dock/hyprland.conf"),
                        str(conf)], check=True)
        text = conf.read_text()
        # nwg-dock-hyprland's look: 48 px icons, 12 px radius, no magnification.
        self.assertIn("#i+ Corner radius\ncorner radius=12\n", text)
        self.assertIn("launcher size=48;48;", text)
        self.assertIn("zoom max=1\n", text)
        self.assertIn("[Labels]\nstyle=0", text)
        self.assertIn("corner radius=12", Path(OVERLAY / "usr/share/spaced-themes/cairo-dock/hyprland.conf").read_text())
        self.assertIn("y gap=10", Path(OVERLAY / "usr/share/spaced-themes/cairo-dock/hyprland.conf").read_text())

    def test_switcher_gives_hyprland_its_own_dock_profile_and_keeps_its_log(self):
        script = (OVERLAY / "usr/local/bin/spaced-switch-theme").read_text(encoding="utf-8")
        self.assertIn('dock_config=$dock_config-$THEME_ID', script)
        self.assertIn('spaced-dock-preset', script)
        self.assertNotIn('cairo-dock -c -f -a -d "$dock_config" >/dev/null', script)


class DockSuperviseTests(unittest.TestCase):
    def setUp(self):
        # These screens have no window manager, which the dock would wait for.
        stub = tempfile.TemporaryDirectory()
        self.addCleanup(stub.cleanup)
        xprop = Path(stub.name) / "xprop"
        xprop.write_text("#!/bin/sh\n")
        xprop.chmod(0o755)
        patcher = unittest.mock.patch.dict(os.environ, PATH=f"{stub.name}:{os.environ['PATH']}")
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_empty_or_incomplete_profile_never_starts_a_dock(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            wanted = root / "dock-wanted"
            fake = root / "cairo-dock"
            fake.write_text('#!/bin/sh\ntouch "$RUNS"\nrm -f "$WANTED"\n')
            fake.chmod(0o755)
            env = dict(os.environ, PATH=f"{root}:{os.environ['PATH']}",
                       RUNS=str(root / "runs"), WANTED=str(wanted))
            for record in ("\n", "/tmp/partial"):
                with self.subTest(record=record):
                    wanted.write_text(record)
                    subprocess.run([str(OVERLAY / "usr/lib/spaced-linux/spaced-dock-supervise"),
                                    str(wanted), str(root / "log")], env=env, check=True, timeout=5)
                    self.assertFalse((root / "runs").exists())


    def test_dock_is_restarted_while_wanted_and_stops_when_not(self):
        import tempfile
        tmp = Path(tempfile.mkdtemp())
        wanted, log, runs = tmp / "dock-wanted", tmp / "dock.log", tmp / "runs"
        wanted.write_text(str(tmp / "profile") + "\n")
        bin_dir = tmp / "bin"
        bin_dir.mkdir()
        fake = bin_dir / "cairo-dock"
        # Quits at once like the real dock did; the third run stands for the
        # user leaving the dock theme (the switcher removes dock-wanted).
        fake.write_text(f"#!/bin/sh\necho run >> {runs}\n"
                        f"[ $(wc -l < {runs}) -ge 3 ] && rm -f {wanted}\nexit 0\n")
        fake.chmod(0o755)
        env = dict(os.environ, PATH=f"{bin_dir}:{os.environ['PATH']}")
        subprocess.run([str(OVERLAY / "usr/lib/spaced-linux/spaced-dock-supervise"),
                        str(wanted), str(log)], env=env, check=True, timeout=30)
        self.assertEqual(3, len(runs.read_text().splitlines()))
        self.assertEqual(3, log.read_text().count("dock exited with status 0"))

    def test_a_new_dock_starts_while_the_supervisor_before_it_is_ending(self):
        # From a theme with a dock to one without and on to Hyprland: no dock.
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            wanted, runs = root / "dock-wanted", root / "runs"
            (root / "cairo-dock").write_text(f'#!/bin/sh\necho run >> {runs}\nrm -f {wanted}\n')
            (root / "cairo-dock").chmod(0o755)
            wanted.write_text(str(root / "profile") + "\n")
            ending = subprocess.Popen(["flock", f"{wanted}.lock", "sleep", "1"])
            subprocess.run([str(OVERLAY / "usr/lib/spaced-linux/spaced-dock-supervise"), str(wanted),
                            str(root / "log")], check=True, timeout=15,
                           env=dict(os.environ, PATH=f"{root}:{os.environ['PATH']}"))
            self.assertEqual(0, ending.wait())
            self.assertEqual("run\n", runs.read_text())
        switcher = (OVERLAY / "usr/local/bin/spaced-switch-theme").read_text(encoding="utf-8")
        self.assertNotRegex(switcher, r"pgrep[^\n]*spaced-dock-supervise")

    def test_every_taskbar_dock_is_known_to_the_panel_and_reverse(self):
        loader = importlib.machinery.SourceFileLoader("panel_arrange", str(BIN / "spaced-panel-arrange"))
        spec = importlib.util.spec_from_loader("panel_arrange", loader)
        arrange = importlib.util.module_from_spec(spec)
        loader.exec_module(arrange)
        presets = OVERLAY / "usr/share/spaced-themes/cairo-dock"
        taskbars = {p.stem for p in presets.glob("*.conf") if "taskbar=true" in p.read_text().splitlines()}
        self.assertEqual(taskbars, set(arrange.DOCK_HIDES))
        self.assertLessEqual(taskbars | set(arrange.CENTRED) | set(arrange.BORROWED),
                             {t["id"] for t in json.loads(REGISTRY.read_text(encoding="utf-8"))["themes"]})

    def test_the_window_list_comes_back_however_the_dock_ends(self):
        # The real script with the panel helper replaced by one that writes down its calls.
        for ending in ("gives up", "terminated"):
            with self.subTest(ending=ending), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                calls, wanted = root / "calls", root / "wanted"
                wanted.write_text(f"{root}/cairo-dock-ubuntu\n")
                for name, body in (("arrange", f'echo "$1" >> {calls}'), ("gsettings", "echo 1"),
                                   ("logger", ":"), ("sleep", "exec /bin/sleep 0.05"),
                                   ("cairo-dock", "exit 1" if ending == "gives up" else "exec /bin/sleep 20")):
                    (root / name).write_text(f"#!/bin/sh\n{body}\n")
                    (root / name).chmod(0o755)
                script = root / "supervise"
                script.write_text((OVERLAY / "usr/lib/spaced-linux/spaced-dock-supervise").read_text()
                                  .replace("/usr/local/bin/spaced-panel-arrange", str(root / "arrange"))
                                  .replace("/usr/share/spaced-themes", str(OVERLAY / "usr/share/spaced-themes")))
                process = subprocess.Popen(["sh", str(script), str(wanted), str(root / "log")],
                                           env=dict(os.environ, PATH=f"{root}:{os.environ['PATH']}"),
                                           start_new_session=True)
                try:
                    if ending == "terminated":
                        for _ in range(100):
                            if calls.exists():
                                break
                            __import__("time").sleep(0.05)
                        self.assertEqual("--dock-running\n", calls.read_text())
                        os.killpg(process.pid, 15)
                    process.wait(timeout=15)
                finally:
                    if process.poll() is None:
                        os.killpg(process.pid, 9)
                        process.wait()
                self.assertEqual("--dock-gone", calls.read_text().splitlines()[-1])

    def test_switcher_starts_the_supervisor_and_clears_the_wish_first(self):
        script = (OVERLAY / "usr/local/bin/spaced-switch-theme").read_text(encoding="utf-8")
        self.assertIn("/usr/lib/spaced-linux/spaced-dock-supervise", script)
        stop = script.index('rm -f "${XDG_CACHE_HOME:-$HOME/.cache}/spaced/dock-wanted"')
        self.assertLess(stop, script.index('stop_spaced_dock', stop))

    def test_the_dock_closes_with_the_wallpaper_not_after_the_switch(self):
        # Issue #678: a macOS dock stayed on the Windows XP desktop for 1.6 seconds.
        script = (OVERLAY / "usr/local/bin/spaced-switch-theme").read_text(encoding="utf-8")
        early = script.index('if [ "$cairo_dock" != True ]; then')
        self.assertLess(early, script.index("gsettings set org.mate.background picture-filename"))
        self.assertLess(script.index("stop_spaced_dock() {"), early)


class SkydomeTests(unittest.TestCase):
    """Every theme colours the Compiz cube's skydome from its own palette."""

    @staticmethod
    def luminance(hex_colour):
        r, g, b = (int(hex_colour[i:i + 2], 16) / 255 for i in (1, 3, 5))
        return 0.2126 * r + 0.7152 * g + 0.0722 * b

    def test_every_theme_has_a_matching_gradient(self):
        for theme in json.loads(REGISTRY.read_text(encoding="utf-8"))["themes"]:
            with self.subTest(theme=theme["id"]):
                top, bottom = theme["skydome"]
                self.assertRegex(top, r"^#[0-9a-f]{6}$")
                self.assertRegex(bottom, r"^#[0-9a-f]{6}$")
                if theme["dark"]:
                    self.assertLess(self.luminance(bottom), 0.08)
                else:
                    self.assertGreater(self.luminance(bottom), 0.6)
                    self.assertGreater(self.luminance(top), 0.35)

    def test_hyprland_is_violet_to_black(self):
        theme = {t["id"]: t for t in json.loads(REGISTRY.read_text(encoding="utf-8"))["themes"]}["hyprland"]
        self.assertEqual(["#5b2d91", "#000000"], theme["skydome"])

    def test_helper_converts_to_compiz_colours(self):
        loader = importlib.machinery.SourceFileLoader(
            "spaced_theme_opacity_sky", str(OVERLAY / "usr/local/bin/spaced-theme-opacity"))
        spec = importlib.util.spec_from_loader(loader.name, loader)
        module = importlib.util.module_from_spec(spec)
        loader.exec_module(module)
        self.assertEqual([[0x5b * 257, 0x2d * 257, 0x91 * 257, 65535], [0, 0, 0, 65535]],
                         module.skydome_colors("hyprland", str(REGISTRY)))
        self.assertIsNone(module.skydome_colors("no-such-theme", str(REGISTRY)))

    def test_a_gradient_sky_shows_a_gradient(self):
        # Only the middle third of the sky is in view: from white to light gray that
        # was plain white (Spaced Light).
        for theme in json.loads(REGISTRY.read_text(encoding="utf-8"))["themes"]:
            if theme.get("skydome_image"):
                continue
            top, bottom = ([int(colour[i:i + 2], 16) for i in (1, 3, 5)] for colour in theme["skydome"])
            with self.subTest(theme=theme["id"]):
                self.assertGreater(max(abs(a - b) for a, b in zip(top, bottom)) / 3, 18)


class DockLauncherTests(unittest.TestCase):
    def test_spaced_monitor_is_in_the_dock(self):
        launcher = (OVERLAY / "usr/share/spaced-themes/cairo-dock/launchers/05-monitor.desktop").read_text()
        self.assertIn("Exec=spaced-monitor", launcher)
        # Cairo-Dock reads a dotted name like org.spacedlinux.Monitor as a file name and
        # shows "?" (rhY's dock): Spaced Monitor's launcher names the icon file itself.
        self.assertIn("Icon=/usr/share/icons/hicolor/scalable/apps/org.spacedlinux.Monitor.svg", launcher)
        self.assertIn("StartupWMClass=org.spacedlinux.Monitor", launcher)

    def test_no_dock_launcher_uses_a_dotted_icon_name(self):
        for launcher in (OVERLAY / "usr/share/spaced-themes/cairo-dock/launchers").glob("*.desktop"):
            icon = next((line.split("=", 1)[1] for line in launcher.read_text().splitlines()
                         if line.startswith("Icon=")), "")
            with self.subTest(launcher=launcher.name):
                self.assertTrue(icon.startswith("/") or "." not in icon, icon)

    def test_existing_docks_get_new_launchers_without_losing_their_own(self):
        script = (OVERLAY / "usr/local/bin/spaced-switch-theme").read_text(encoding="utf-8")
        block = script[script.index(".spaced-launchers-v2\" ]"):]
        self.assertIn('cp -n "$launcher"', block[:600])


    def test_the_menu_button_works_every_time(self):
        # It taps Super and opens no window; the dock waited 15 seconds for one and
        # ignored every click until then.
        buttons = [path for path in (OVERLAY / "usr/share/spaced-themes/cairo-dock").glob("*launchers/*.desktop")
                   if "Exec=xdotool key super" in path.read_text().splitlines()]
        self.assertEqual(2, len(buttons))
        for path in buttons:
            self.assertIn("prevent inhibate=true", path.read_text().splitlines(), path)

    def test_docks_made_before_get_the_working_menu_button(self):
        import tempfile
        script = (OVERLAY / "usr/local/bin/spaced-switch-theme").read_text(encoding="utf-8")
        command = re.search(r"\n( +sed -i '/\^Exec=xdotool key super.*?\|\| true\n)", script, re.S).group(1)
        with tempfile.TemporaryDirectory() as home:
            launchers = Path(home) / "current_theme/launchers"
            launchers.mkdir(parents=True)
            for name, program in (("start", "xdotool key super"), ("files", "caja")):
                (launchers / f"{name}.desktop").write_text(f"Exec={program}\nprevent inhibate=false\n")
            subprocess.run(["bash", "-c", f"dock_config={home}\n{command}"], check=True)
            self.assertIn("inhibate=true", (launchers / "start.desktop").read_text())
            self.assertIn("inhibate=false", (launchers / "files.desktop").read_text())


class ThemeDockPresetTests(unittest.TestCase):
    """Each Cairo-Dock theme has its own look (#445; rhY: the Mac dock was not Mac-like)."""
    DOCK = OVERLAY / "usr/share/spaced-themes/cairo-dock"

    def preset(self, theme):
        sections, current = {}, None
        for line in (self.DOCK / f"{theme}.conf").read_text().splitlines():
            if line.startswith("[") and line.endswith("]"):
                current = sections.setdefault(line[1:-1], {})
            elif "=" in line and not line.startswith("#"):
                key, value = line.split("=", 1)
                current[key] = value
        return sections

    def test_every_dock_theme_has_a_preset_with_a_real_indicator(self):
        themes = json.loads(REGISTRY.read_text(encoding="utf-8"))["themes"]
        for theme in (t["id"] for t in themes if t.get("cairo_dock")):
            with self.subTest(theme=theme):
                indicator = self.preset(theme)["Indicators"]["indicator image"]
                self.assertTrue((OVERLAY / indicator.lstrip("/")).is_file(), indicator)
                # A zero reflection height draws with a non-invertible matrix.
                self.assertGreater(float(self.preset(theme)["Icons"]["field depth"]), 0)

    def test_a_running_app_has_a_mark_that_its_icon_does_not_cover(self):
        # Drawn behind the middle of the icon, the mark was never to be seen.
        for path in sorted(self.DOCK.glob("*.conf")):
            with self.subTest(theme=path.stem):
                marks = self.preset(path.stem)["Indicators"]
                drawing = (OVERLAY / marks["indicator image"].lstrip("/")).read_text()
                if marks["indicator above"] == "false":
                    # A panel behind the icon, ending below it. No wider than the icon:
                    # Cairo-Dock repaints only that much when an app starts.
                    width, height = map(int, re.search(r'viewBox="0 0 (\d+) (\d+)"', drawing).groups())
                    self.assertGreater(height, width)
                    self.assertLess(float(marks["indicator ratio"]), 1.1)
                else:
                    edge = float(re.search(r'\b(?:y|cy)="([\d.]+)"', drawing).group(1))
                    self.assertGreater(edge, 13)   # of 16: at the edge of the icon
                # Without this Cairo-Dock takes its own frame for the active window.
                self.assertEqual("2", marks["active style"])

    def test_an_open_folder_does_not_mark_the_trash(self):
        # The Trash window has a class of its own (#699), so neither icon takes the other's windows.
        for path in self.DOCK.glob("*launchers/*trash.desktop"):
            lines = path.read_text().splitlines()
            self.assertIn("StartupWMClass=Caja-trash", lines)
            self.assertIn("Exec=/usr/lib/spaced-linux/spaced-open-trash", lines)

    def test_docks_keep_maximized_windows_off_their_strip(self):
        import tempfile
        # Only on a panel, which has its own strip, a dock may float.
        for theme in json.loads(REGISTRY.read_text(encoding="utf-8"))["themes"]:
            if theme.get("cairo_dock") and theme["panel_position"] == "top":
                self.assertEqual("1", self.preset(theme["id"])["Spaced"].get("seed visibility"), theme["id"])
        script = (OVERLAY / "usr/local/bin/spaced-switch-theme").read_text(encoding="utf-8")
        block = re.search(r"\n( +# Docks made before 1\.27 RC2.*?\n        fi\n)", script, re.S).group(1)
        with tempfile.TemporaryDirectory() as home:
            conf = Path(home) / "current_theme/cairo-dock.conf"
            conf.parent.mkdir()
            for before, after in ((0, 1), (0, 0)):  # the second 0 is the user's own choice
                conf.write_text(f"visibility={before}\n")
                subprocess.run(["bash", "-c", f"dock_config={home}; dock_preset={self.DOCK}/macos.conf\n{block}"],
                               check=True)
                self.assertEqual(f"visibility={after}\n", conf.read_text())

    def test_mac_magnifies_and_android_does_not(self):
        self.assertGreater(float(self.preset("macos")["Icons"]["zoom max"]), 1.5)
        self.assertEqual("48;48;", self.preset("macos")["Icons"]["launcher size"])
        self.assertEqual("1", self.preset("android")["Icons"]["zoom max"])

    def test_mac_dock_starts_with_the_trash_once(self):
        # A launcher after a separator: the dock runs without plug-ins (#619).
        seed = self.preset("macos")["Spaced"]["seed launchers"]
        trash = (OVERLAY / seed.lstrip("/") / "91-trash.desktop").read_text(encoding="utf-8")
        self.assertIn("Exec=/usr/lib/spaced-linux/spaced-open-trash", trash)
        separator = (OVERLAY / seed.lstrip("/") / "90-separator.desktop").read_text(encoding="utf-8")
        self.assertIn("Type=Separator", separator)

    def test_seed_copies_the_trash_once_and_a_removal_sticks(self):
        import re
        import tempfile
        script = (OVERLAY / "usr/local/bin/spaced-switch-theme").read_text(encoding="utf-8")
        block = re.search(r"\n( +# Launchers only one theme's dock starts with.*?\n        fi\n)", script, re.S).group(1)
        home = Path(tempfile.mkdtemp())
        launchers = home / "current_theme/launchers"
        launchers.mkdir(parents=True)
        preset = home / "macos.conf"
        preset.write_text("[Spaced]\nseed launchers=%s\n" % (self.DOCK / "macos-launchers"))
        run = lambda: subprocess.run(
            ["bash", "-c", f"dock_config={home}; dock_preset={preset}\n{block}"], check=True)
        run()
        self.assertEqual(["90-separator.desktop", "91-trash.desktop"], sorted(p.name for p in launchers.iterdir()))
        (launchers / "91-trash.desktop").unlink()  # the user removed the Trash
        run()
        self.assertFalse((launchers / "91-trash.desktop").exists())


class DockHiDpiTests(unittest.TestCase):
    def test_dock_runs_without_gtk_scaling(self):
        # rhY, 4K + window-scaling-factor 2: GTK doubled Cairo-Dock's geometry and the
        # dock was placed below the screen (7680x140 at y=4160 on 3840x2160).
        script = (OVERLAY / "usr/lib/spaced-linux/spaced-dock-supervise").read_text()
        self.assertIn("GDK_SCALE=1 GDK_DPI_SCALE=1 cairo-dock", script)


class DockScaleTests(unittest.TestCase):
    PRESET = OVERLAY / "usr/share/spaced-themes/cairo-dock/hyprland.conf"
    TOOL = OVERLAY / "usr/lib/spaced-linux/spaced-dock-preset"

    def apply(self, *args):
        import tempfile
        conf = Path(tempfile.mkdtemp()) / "cairo-dock.conf"
        conf.write_text("[Position]\ny gap=0\n[Background]\ncorner radius=10\n"
                        "[Icons]\nlauncher size=40;40;\nzoom max=1.75\n")
        for _ in range(2):  # applying twice must not compound
            subprocess.run([str(self.TOOL), *args, str(self.PRESET), str(conf)], check=True)
        return conf.read_text()

    def test_scale_two_doubles_pixel_sizes_only(self):
        text = self.apply("--scale", "2")
        self.assertIn("launcher size=96;96;", text)
        self.assertIn("y gap=20", text)
        self.assertIn("corner radius=24", text)
        self.assertIn("zoom max=1\n", text)

    def test_no_scale_keeps_the_preset(self):
        self.assertIn("launcher size=48;48;", self.apply())

    def test_supervisor_reapplies_the_preset_at_the_desktop_scale(self):
        script = (OVERLAY / "usr/lib/spaced-linux/spaced-dock-supervise").read_text()
        self.assertIn('spaced-dock-preset --scale "$(scale_factor)"', script)
        self.assertIn("window-scaling-factor", script)


class WindowFrameScaleTests(unittest.TestCase):
    """HiDPI window frames (issue #445): gtk-window-decorator forces GDK's
    window scale to 1, so Marco draws the frame from the metacity XML alone.
    The decorator refreshes scaled variants under ~/.themes, which Marco
    searches before the system theme directories."""

    TOOL = OVERLAY / "usr/lib/spaced-linux/spaced-window-frame-scale"
    ASSETS = OVERLAY / "usr/share/spaced-themes/hidpi-2x"

    def setUp(self):
        import tempfile
        self.tmp = Path(tempfile.mkdtemp())

    def run_tool(self, *args):
        subprocess.run([str(self.TOOL), "--home", str(self.tmp),
                        "--themes", str(THEME_ROOT), "--assets", str(self.ASSETS),
                        *args], check=True)

    def test_scale_two_doubles_the_geometry_and_centers_the_glyphs(self):
        self.run_tool("--scale", "2")
        variant = self.tmp / ".themes/Spaced-Hyprland/metacity-1"
        text = (variant / "metacity-theme-3.xml").read_text()
        self.assertIn('<distance name="button_width" value="72"/>', text)
        self.assertIn('<distance name="button_height" value="56"/>', text)
        self.assertIn('<distance name="title_vertical_pad" value="12"/>', text)
        self.assertIn('<border name="title_border" left="4" right="4" top="6" bottom="4"/>', text)
        # The glyph centres itself at any scale instead of the fixed y="4".
        self.assertEqual(24, text.count('y="(height - object_height) / 2"'))
        self.assertNotIn('y="4"', text)
        # The decorator does not scale the corners (#502): value 10 cuts a
        # circle of 13 px, and 22 one of 27 px.
        self.assertIn('rounded_top_left="22"', text)
        # The version-1 fallback scales the same way.
        self.assertIn('<distance name="button_width" value="72"/>',
                      (variant / "metacity-theme-1.xml").read_text())
        glyph = variant / "close_focused_normal.png"
        self.assertTrue(glyph.is_symlink())
        self.assertEqual(glyph.resolve(), (self.ASSETS / "Spaced-Hyprland/close_focused_normal.png").resolve())

    def test_the_variant_symlinks_the_installed_gtk_directories(self):
        # Issue #461: Appearance Preferences warns when a ~/.themes variant
        # has no GTK part, so the variant must carry the installed GTK dirs.
        self.run_tool("--scale", "2")
        theme_dir = self.tmp / ".themes/Spaced-Hyprland"
        for subdir in ("gtk-2.0", "gtk-3.0"):
            link = theme_dir / subdir
            self.assertTrue(link.is_symlink(), subdir)
            self.assertEqual(link.resolve(),
                             (THEME_ROOT / "Spaced-Hyprland" / subdir).resolve())
        self.assertTrue((theme_dir / "gtk-2.0/gtkrc").is_file())
        self.assertTrue((theme_dir / "gtk-3.0/gtk.css").is_file())

    def test_scale_one_removes_the_variants_again(self):
        self.run_tool("--scale", "2")
        self.assertTrue((self.tmp / ".themes/Spaced-Hyprland/metacity-1"
                         / "metacity-theme-3.xml").is_file())
        self.run_tool("--scale", "1")
        self.assertFalse(list((self.tmp / ".themes").glob("Spaced-*")))

    def test_a_user_theme_directory_is_never_touched(self):
        own = self.tmp / ".themes/Spaced-Hyprland/metacity-1"
        own.mkdir(parents=True)
        (own / "metacity-theme-3.xml").write_text("<metacity_theme/>")
        self.run_tool("--scale", "2")
        self.assertEqual("<metacity_theme/>", (own / "metacity-theme-3.xml").read_text())
        self.assertFalse((own / ".spaced-frame-scale").exists())
        self.assertEqual([], list(own.glob("*.png")))
        self.assertFalse((self.tmp / ".themes/Spaced-Hyprland/gtk-3.0").exists())

    def test_the_shipped_glyph_assets_are_twice_the_installed_size(self):
        # PNG IHDR: width and height are big-endian uint32 at offsets 16 and 20.
        installed = THEME_ROOT / "Spaced-Hyprland/metacity-1"
        for glyph in sorted(self.ASSETS.glob("*.png")):
            width, height = struct.unpack(">II", glyph.read_bytes()[16:24])
            with self.subTest(glyph=glyph.name):
                self.assertEqual((38, 38), (width, height))
                self.assertTrue((installed / glyph.name).is_file())

    def test_decorator_refreshes_the_variants_before_it_starts(self):
        script = (BIN / "spaced-window-decorator").read_text()
        self.assertIn("spaced-window-frame-scale", script)


@unittest.skipUnless(shutil.which('Xvfb') and shutil.which('mate-panel'),
                     'requires Xvfb and mate-panel')
class PanelClockCentreTests(unittest.TestCase):
    """#473: the Hyprland top bar keeps the clock centred at every panel
    width.  The probe starts mate-panel under Xvfb at the given width, reads
    the panel and clock window geometries, and prints CENTER_OFFSET (clock
    centre minus panel centre)."""

    PROBE = ROOT / "scripts" / "vm" / "panel-clock-centre-probe.sh"

    def probe(self, width):
        result = subprocess.run(['bash', str(self.PROBE), str(width)],
                                capture_output=True, text=True, timeout=180)
        if result.returncode == 2:
            self.skipTest(result.stdout.strip() or 'probe cannot run')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        offsets = [line.split()[1] for line in result.stdout.splitlines()
                   if line.startswith('CENTER_OFFSET ')]
        self.assertEqual(len(offsets), 1, result.stdout)
        offset = int(offsets[0])
        self.assertLessEqual(abs(offset), 2, result.stdout)

    def test_the_clock_is_centred_at_1920(self):
        self.probe(1920)

    def test_the_clock_is_centred_at_3840(self):
        self.probe(3840)
