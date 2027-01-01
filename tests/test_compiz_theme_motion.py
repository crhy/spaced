"""Issue #612. Exercise theme changes without writing the host Compiz profile."""
import importlib.machinery
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
loader = importlib.machinery.SourceFileLoader(
    "theme_motion", str(ROOT / "overlays/usr/local/bin/spaced-theme-opacity"))
motion = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
loader.exec_module(motion)


class Setting:
    ReadOnly = False

    def __init__(self, default, type_="Bool"):
        self.DefaultValue = self.Value = default
        self.Type = type_

    @property
    def IsDefault(self):
        return self.Value == self.DefaultValue

    def Reset(self):
        self.Value = self.DefaultValue


class MotionTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        motion.CONFIG_DIR = temp.name
        self.switcher = dict(icon_only=Setting(False), zoom=Setting(1.0),
                             size_multiplier=Setting(1.0), icon=Setting(False))
        # #680 Mint: display-level (core, grid, rotate) settings, as Compiz 0.8 exposes them.
        key = lambda value: Setting(value, "Key")  # noqa: E731
        self.core = dict(click_to_focus=Setting(True), raise_on_click=Setting(False),
                         autoraise=Setting(True), show_desktop_key=key(""),
                         toggle_window_maximized_key=key(""), close_window_key=key("<Alt>F4"),
                         minimize_window_key=key(""))
        self.grid = dict(put_left_key=key(""), put_right_key=key(""), put_top_key=key(""),
                         put_bottom_key=key(""), top_edge_action=Setting(0), bottom_edge_action=Setting(0),
                         left_edge_action=Setting(0), right_edge_action=Setting(0),
                         draw_indicator=Setting(False))
        self.rotate = dict(edge_flip_window=Setting(True), edge_flip_dnd=Setting(True))
        self.scale = dict(spacing=Setting(20), speed=Setting(5.0),
                          skip_animation=Setting(False), darken_back=Setting(False))
        self.context = SimpleNamespace(Plugins={
            'switcher': SimpleNamespace(Screens=[self.switcher]),
            'scale': SimpleNamespace(Screen=self.scale),
            'fade': SimpleNamespace(Screens=[dict(fade_speed=Setting(5.0))]),
            'core': SimpleNamespace(Display=self.core, Enabled=True),
            'grid': SimpleNamespace(Display=self.grid, Enabled=True),
            'rotate': SimpleNamespace(Display=self.rotate, Enabled=True),
        }, Write=lambda: None)

    def apply(self, name):
        motion.write_profile(self.context, name)

    def test_every_preset_round_trips_to_native(self):
        registry = ROOT / 'overlays/usr/share/spaced-themes/themes.json'
        ids = {t['id'] for t in json.loads(registry.read_text())['themes']}
        self.assertTrue(motion.MOTION.keys() <= ids)
        for theme, wanted in motion.MOTION.items():
            with self.subTest(theme=theme):
                self.apply(theme)
                for key, value in wanted.items():
                    plugin, name = key.split('.')
                    self.assertEqual(self.settings_of(plugin)[name].Value, value)
                self.apply('based-spaced')
                for plugin in self.context.Plugins:
                    self.assertTrue(all(s.IsDefault for s in self.settings_of(plugin).values()))

    def settings_of(self, plugin):
        owner = self.context.Plugins[plugin]
        return owner.Display if plugin in ('core', 'grid', 'rotate') else motion.screen_settings(owner)

    def test_custom_values_survive_switch_and_login(self):
        self.switcher['zoom'].Value = 2.0
        self.apply('macos')
        self.assertTrue(self.switcher['icon_only'].Value)
        self.scale['spacing'].Value = 41
        self.apply('macos')
        self.apply('win11-dark')
        self.assertFalse(self.switcher['icon_only'].Value)
        self.assertEqual(self.scale['spacing'].Value, 41)
        self.assertEqual(self.switcher['zoom'].Value, 2.0)
        self.apply('spaced-clear')
        self.assertEqual(self.scale['spacing'].Value, 41)

    def test_missing_plugins_read_only_values_and_custom_match(self):
        del self.context.Plugins['fade']
        self.scale['spacing'].ReadOnly = True
        self.switcher['icon_only'].Value = True
        self.apply('macos')
        self.apply('unknown')
        self.assertTrue(self.switcher['icon_only'].Value)
        self.assertTrue(self.scale['spacing'].IsDefault)

    def test_invalid_marker_cannot_reset_unrelated_values(self):
        marker = Path(motion.CONFIG_DIR) / 'compiz-motion.json'
        marker.write_text('{"theme":"mint","owned":{"scale.spacing":99}}')
        self.scale['spacing'].Value = 99
        self.apply('linux-dark')
        self.assertEqual(self.scale['spacing'].Value, 99)


class OwnershipTests(MotionTests):
    """#680: a preset never takes a value the user set, nor a shortcut another plugin owns."""

    def test_a_value_the_user_changed_is_never_touched(self):
        self.core['close_window_key'].Value = '<Control>q'  # the user's own binding
        self.apply('hyprland')
        self.assertEqual(self.core['close_window_key'].Value, '<Control>q')
        self.apply('based-spaced')
        self.assertEqual(self.core['close_window_key'].Value, '<Control>q')

    def test_a_shortcut_another_enabled_plugin_uses_is_skipped(self):
        other = type(self.core['show_desktop_key'])('<Super>Left', 'Key')
        self.context.Plugins['expo'] = type(self.context.Plugins['core'])(Display={'expo_key': other}, Enabled=True)
        self.apply('android')
        self.assertEqual(self.grid['put_left_key'].Value, '')  # Super+Left belongs to expo here
        self.assertEqual(self.grid['put_right_key'].Value, '<Super>Right')
