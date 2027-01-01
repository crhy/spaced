"""A fresh install can do what it plans to do on an empty battery (#683)."""
import configparser
import unittest
from pathlib import Path

OVERRIDE = Path(__file__).resolve().parents[1] / 'overlays/usr/share/glib-2.0/schemas/90_spaced-linux.gschema.override'


class CriticalBatteryTests(unittest.TestCase):
    def test_no_default_needs_hibernation(self):
        # Hibernation needs a swap file and resume= first; MATE's own default
        # is 'hibernate' for both keys, so leaving them out is wrong too.
        config = configparser.ConfigParser(interpolation=None, strict=True)
        config.optionxform = str
        config.read(OVERRIDE, encoding='utf-8')
        power = config['org.mate.power-manager']
        self.assertEqual(power.get('action-critical-battery'), "'shutdown'")
        self.assertEqual(power.get('action-sleep-type-battery'), "'suspend'")


if __name__ == '__main__':
    unittest.main()
