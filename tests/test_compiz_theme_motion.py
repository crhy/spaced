"""Issue #612. Exercise theme changes without writing the host Compiz profile."""
import importlib.machinery
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
import unittest.mock

ROOT = Path(__file__).resolve().parents[1]
loader = importlib.machinery.SourceFileLoader(
    "theme_motion", str(ROOT / "overlays/usr/local/bin/spaced-theme-opacity"))
motion = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
loader.exec_module(motion)


class Setting:
    ReadOnly = False

    def __init__(self, default, type_="Bool"):
        self.Type = type_
        self.Value = default
        self.DefaultValue = self.Value

    @property
    def Value(self):
        return self._value

    @Value.setter
    def Value(self, value):
        if self.Type == "Key":   # as Compiz hands a shortcut back
            value = value.replace("<Primary>", "").replace("<Control>", "<Control><Primary>").replace("Page_Up", "Prior")
        self._value = value

    @property
    def IsDefault(self):
        return self.Value == self.DefaultValue

    def Reset(self):
        self._value = self.DefaultValue


# The defaults of the keys that the themes use or could collide with.
KEYS = {
    "core": dict(show_desktop_key="<Control><Alt>d", toggle_window_maximized_key="Disabled",
                 close_window_key="<Alt>F4", minimize_window_key="<Alt>F9",
                 maximize_window_key="<Alt>F10", unmaximize_window_key="<Alt>F5"),
    "grid": {f"put_{side}_key": f"<Control><Alt>KP_{n}" for n, side in enumerate(
        ("maximize", "bottomleft", "bottom", "bottomright", "left", "center", "right",
         "topleft", "top", "topright"))},
    "rotate": {"rotate_left_key": "<Control><Alt>Left", "rotate_right_key": "<Control><Alt>Right",
               **{f"rotate_to_{n}{w}_key": "Disabled" for n in range(1, 13) for w in ("", "_window")}},
    "switcher": dict(next_key="<Alt>Tab", next_all_key="<Control><Alt>Tab", prev_key="<Shift><Alt>Tab",
                     prev_all_key="<Shift><Control><Alt>Tab"),
    "scale": dict(initiate_key="<Shift><Alt>Up", initiate_output_key="Disabled"),
    "expo": dict(expo_key="<Super>e"),
    "neg": dict(screen_toggle_key="<Super>m", window_toggle_key="<Super>n"),
    "ezoom": dict(fit_to_window_key="<Super>f", zoom_in_key="<Shift><Super>Up",
                  zoom_out_key="<Shift><Super>Down"),
    "matecompat": dict(main_menu_key="<Alt>F1", run_key="<Alt>F2",
                       run_command_terminal_key="<Control><Alt>t"),
    "cube": dict(unfold_key="<Control><Alt>Down"),
    "move": {},
    "commands": {f"run_command{n}_key": "Disabled" for n in range(9, 25)},
}


class MotionTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        motion.CONFIG_DIR = temp.name
        # #680: display-level settings, as Compiz 0.8 exposes them.
        display = {plugin: {name: Setting(value, "Key") for name, value in keys.items()}
                   for plugin, keys in KEYS.items()}
        display["move"]["initiate_button"] = Setting("<Alt>Button1", "Button")
        for side in ("left", "right"):
            display["rotate"][f"rotate_{side}_button"] = Setting("Disabled", "Button")
        display["commands"].update({f"command{n}": Setting("", "String") for n in range(9, 25)})
        display["core"].update(click_to_focus=Setting(True), raise_on_click=Setting(False),
                               autoraise=Setting(True))
        display["grid"].update(draw_indicator=Setting(False))
        for side, value in dict(top_edge=10, bottom_edge=2, left_edge=4, right_edge=6, top_left_corner=7,
                                top_right_corner=9, bottom_left_corner=1, bottom_right_corner=3).items():
            display["grid"][f"{side}_action"] = Setting(value, "Int")
        display["rotate"].update(edge_flip_window=Setting(True), edge_flip_dnd=Setting(True))
        self.core, self.grid, self.rotate = display["core"], display["grid"], display["rotate"]
        self.display = display
        self.switcher = dict(icon_only=Setting(False), zoom=Setting(1.0),
                             size_multiplier=Setting(1.0), icon=Setting(False))
        self.scale = dict(spacing=Setting(20), speed=Setting(5.0),
                          skip_animation=Setting(False), darken_back=Setting(False))
        screens = dict(switcher=self.switcher, scale=self.scale, fade=dict(fade_speed=Setting(5.0)))
        self.context = SimpleNamespace(Plugins={
            plugin: SimpleNamespace(Display=display.get(plugin, {}), Enabled=True,
                                    Screens=[screens.get(plugin, {})])
            for plugin in {*display, *screens}}, Write=lambda: None)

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
                    self.assertTrue(motion.same(self.settings_of(plugin)[name], value), key)
                self.assert_no_key_twice()
                self.apply('based-spaced')
                self.assert_native()

    def settings_of(self, plugin):
        owner = self.context.Plugins[plugin]
        return {**motion.screen_settings(owner), **owner.Display}

    def assert_native(self):
        changed = [f"{plugin}.{name}" for plugin in self.context.Plugins
                   for name, setting in self.settings_of(plugin).items() if not setting.IsDefault]
        self.assertEqual(changed, [])

    def assert_no_key_twice(self):
        held = {}
        for plugin, settings in self.display.items():
            for name, setting in settings.items():
                if setting.Type == "Key" and setting.Value != "Disabled":
                    chord = motion.chord_of(setting.Value)
                    self.assertNotIn(chord, held, f"{plugin}.{name}")
                    held[chord] = f"{plugin}.{name}"

    def test_from_any_theme_to_any_other(self):
        for first in motion.MOTION:
            for second, wanted in motion.MOTION.items():
                with self.subTest(first=first, second=second):
                    self.apply(first)
                    self.apply(second)
                    missing = [key for key, value in wanted.items() if not motion.same(
                        self.settings_of(key.split('.')[0])[key.split('.')[1]], value)]
                    self.assertEqual(missing, [])
                    self.assert_no_key_twice()
                    self.apply('based-spaced')
                    self.assert_native()

    def test_new_settings_reach_the_theme_already_in_use(self):
        wanted = motion.MOTION['winxp']
        older = {k: v for k, v in wanted.items() if not k.startswith('commands.')}
        with unittest.mock.patch.dict(motion.MOTION, winxp=older):
            self.apply('winxp')
        self.assertEqual(self.display['commands']['command9'].Value, '')
        self.apply('winxp')
        self.assertEqual(self.display['commands']['command9'].Value, motion.FILES)

    def test_a_command_slot_of_the_user_gets_no_key(self):
        self.display['commands']['command9'].Value = 'my-program'
        self.apply('winxp')
        self.assertEqual(self.display['commands']['run_command9_key'].Value, 'Disabled')
        self.assertEqual(self.display['commands']['command9'].Value, 'my-program')

    def test_no_command_waits_for_escape(self):
        for theme, wanted in motion.MOTION.items():
            self.assertFalse([k for k, v in wanted.items() if str(v).endswith('Escape')], theme)

    def test_zoom_keys_stay_in_every_theme(self):
        for theme in motion.MOTION:
            self.apply(theme)
            self.assertEqual(self.display['ezoom']['zoom_in_key'].Value, '<Shift><Super>Up', theme)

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
        self.core['close_window_key'].Value = '<Control><Primary>q'  # the user's own binding
        self.apply('hyprland')
        self.assertEqual(self.core['close_window_key'].Value, '<Control><Primary>q')
        self.apply('based-spaced')
        self.assertEqual(self.core['close_window_key'].Value, '<Control><Primary>q')

    def test_a_shortcut_another_enabled_plugin_uses_is_skipped(self):
        other = type(self.core['show_desktop_key'])('<Super>Left', 'Key')
        self.display['expo']['expo_key'] = other
        self.apply('android')
        self.assertTrue(self.grid['put_left_key'].IsDefault)  # Super+Left belongs to expo here
        self.assertEqual(self.grid['put_right_key'].Value, '<Super>Right')
