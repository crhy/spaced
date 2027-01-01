"""battery-log.sh measures only while the battery discharges (#598)."""
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/battery-log.sh"


class BatteryLogTests(unittest.TestCase):
    def run_log(self, status):
        with tempfile.TemporaryDirectory() as tmp:
            battery = Path(tmp) / "class/power_supply/BAT1"
            battery.mkdir(parents=True)
            for name, value in (("type", "Battery"), ("status", status), ("capacity", "97"),
                                ("power_now", "12500000"), ("energy_now", "37720000")):
                (battery / name).write_text(value + "\n", encoding="utf-8")
            return subprocess.run(["sh", str(SCRIPT), "test", "1"], cwd=tmp,
                                  capture_output=True, text=True,
                                  env={**os.environ, "BATTERY_LOG_SYS": tmp})

    def test_a_discharging_battery_is_measured(self):
        result = self.run_log("Discharging")
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertIn("average 12.50 W", result.stdout)

    def test_every_plugged_in_state_stops_the_run(self):
        for status in ("Charging", "Full", "Not charging"):
            with self.subTest(status=status):
                result = self.run_log(status)
                self.assertEqual(3, result.returncode)
                self.assertIn(status, result.stderr)


if __name__ == "__main__":
    unittest.main()
