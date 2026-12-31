"""Laptops do not dim the screen after 10 seconds without input (#667)."""
import configparser
import unittest
from pathlib import Path

OVERRIDE = Path(__file__).resolve().parents[1] / "overlays/usr/share/glib-2.0/schemas/90_spaced-linux.gschema.override"


class DimTimeoutTests(unittest.TestCase):
    def test_the_battery_dim_waits_a_minute(self):
        config = configparser.ConfigParser(interpolation=None, strict=True)
        config.optionxform = str
        config.read(OVERRIDE, encoding="utf-8")
        self.assertGreaterEqual(int(config["org.mate.power-manager"]["idle-dim-time"]), 60)


if __name__ == "__main__":
    unittest.main()
