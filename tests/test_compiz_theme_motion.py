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

    def __init__(self, default):
        self.DefaultValue = self.Value = default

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
                             size_multiplier=Setting(1.0))
        self.scale = dict(spacing=Setting(20), speed=Setting(5.0),
                          skip_animation=Setting(False))
        self.context = SimpleNamespace(Plugins={
            'switcher': SimpleNamespace(Screens=[self.switcher]),
            'scale': SimpleNamespace(Screen=self.scale),
            'fade': SimpleNamespace(Screens=[dict(fade_speed=Setting(5.0))]),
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
                    settings = motion.screen_settings(self.context.Plugins[plugin])
                    self.assertEqual(settings[name].Value, value)
                self.apply('based-spaced')
                for plugin in self.context.Plugins.values():
                    self.assertTrue(all(s.IsDefault for s in motion.screen_settings(plugin).values()))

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
