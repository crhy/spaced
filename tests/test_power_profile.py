"""spaced-power-profile switches battery and charger settings by itself (#598).

Runs the script against fake /sys trees: a laptop on battery and back on its
charger, a desktop without a battery, and choices the hardware does not offer.
"""
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "overlays/usr/lib/spaced-linux/spaced-power-profile"
RULE = ROOT / "overlays/etc/udev/rules.d/85-spaced-power.rules"


class PowerProfileTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.sys = self.root / "sys"

    def write(self, path, value):
        target = self.sys / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(value + "\n", encoding="utf-8")

    def read(self, path):
        return (self.sys / path).read_text(encoding="utf-8").strip()

    def laptop(self, on_charger):
        self.write("class/power_supply/BAT0/type", "Battery")
        self.write("class/power_supply/ACAD/type", "Mains")
        self.write("class/power_supply/ACAD/online", "1" if on_charger else "0")
        for cpu in (0, 1):
            base = f"devices/system/cpu/cpufreq/policy{cpu}"
            self.write(f"{base}/energy_performance_preference", "balance_performance")
            self.write(f"{base}/energy_performance_available_preferences",
                       "default performance balance_performance balance_power power")
        self.write("firmware/acpi/platform_profile", "balanced")
        self.write("firmware/acpi/platform_profile_choices", "low-power balanced performance")
        self.write("bus/pci/devices/0000:01:00.0/vendor", "0x10de")
        self.write("bus/pci/devices/0000:01:00.0/power/control", "on")
        self.write("bus/pci/devices/0000:05:00.0/vendor", "0x1002")
        self.write("bus/pci/devices/0000:05:00.0/power/control", "on")

    def run_script(self):
        result = subprocess.run(["bash", str(SCRIPT)], capture_output=True, text=True,
                                env={**os.environ, "SPACED_ROOT": str(self.root)})
        self.assertEqual(result.returncode, 0, result.stderr)

    def plug(self, on_charger):
        self.write("class/power_supply/ACAD/online", "1" if on_charger else "0")
        self.run_script()

    def test_battery_saves_and_the_charger_restores_every_value(self):
        self.laptop(on_charger=True)
        self.run_script()  # boot on the charger: nothing changes
        self.assertEqual("balance_performance",
                         self.read("devices/system/cpu/cpufreq/policy0/energy_performance_preference"))
        self.plug(on_charger=False)
        for cpu in (0, 1):
            self.assertEqual("balance_power", self.read(
                f"devices/system/cpu/cpufreq/policy{cpu}/energy_performance_preference"))
        self.assertEqual("low-power", self.read("firmware/acpi/platform_profile"))
        self.assertEqual("auto", self.read("bus/pci/devices/0000:01:00.0/power/control"))
        # Only the NVIDIA card is asked to sleep.
        self.assertEqual("on", self.read("bus/pci/devices/0000:05:00.0/power/control"))
        self.plug(on_charger=True)
        self.assertEqual("balance_performance",
                         self.read("devices/system/cpu/cpufreq/policy1/energy_performance_preference"))
        self.assertEqual("balanced", self.read("firmware/acpi/platform_profile"))
        self.assertEqual("on", self.read("bus/pci/devices/0000:01:00.0/power/control"))

    def test_the_nvidia_card_driving_the_screen_is_never_put_to_sleep(self):
        self.laptop(on_charger=True)
        self.write("bus/pci/devices/0000:01:00.0/drm/card1/card1-eDP-1/status", "connected")
        self.run_script()
        self.plug(on_charger=False)
        self.assertEqual("on", self.read("bus/pci/devices/0000:01:00.0/power/control"))
        self.assertEqual("low-power", self.read("firmware/acpi/platform_profile"))

    def test_the_lock_wait_is_bounded(self):
        # udev runs this synchronously: an unbounded flock would stall udev.
        text = SCRIPT.read_text(encoding="utf-8")
        self.assertIn("flock -w 10 9 || exit 0", text)
        self.assertNotIn("flock 9\n", text)

    def test_booting_on_battery_still_restores_the_systems_own_values(self):
        self.laptop(on_charger=False)
        self.run_script()
        self.assertEqual("low-power", self.read("firmware/acpi/platform_profile"))
        self.plug(on_charger=True)
        self.assertEqual("balanced", self.read("firmware/acpi/platform_profile"))

    def test_a_choice_the_hardware_does_not_offer_is_left_alone(self):
        self.laptop(on_charger=False)
        self.write("firmware/acpi/platform_profile_choices", "balanced performance")
        self.write("devices/system/cpu/cpufreq/policy0/energy_performance_available_preferences",
                   "default performance")
        self.run_script()
        self.assertEqual("balanced", self.read("firmware/acpi/platform_profile"))
        self.assertEqual("balance_performance",
                         self.read("devices/system/cpu/cpufreq/policy0/energy_performance_preference"))

    def test_a_desktop_without_a_battery_is_never_touched(self):
        self.laptop(on_charger=False)
        (self.sys / "class/power_supply/BAT0/type").unlink()
        self.run_script()
        self.assertEqual("balanced", self.read("firmware/acpi/platform_profile"))
        self.assertFalse((self.root / "run/spaced-power").exists())

    def test_a_mouse_battery_does_not_make_a_desktop_a_laptop(self):
        self.write("class/power_supply/hidpp_battery_0/type", "Battery")
        self.write("class/power_supply/hidpp_battery_0/scope", "Device")
        self.write("firmware/acpi/platform_profile", "balanced")
        self.write("firmware/acpi/platform_profile_choices", "low-power balanced")
        self.run_script()
        self.assertEqual("balanced", self.read("firmware/acpi/platform_profile"))

    def test_wifi_and_sound_power_saving_are_not_shipped_unmeasured(self):
        text = SCRIPT.read_text(encoding="utf-8")
        for knob in ("power_save", "iw dev", "snd_hda_intel"):
            self.assertNotIn(knob + " ", text.replace("Wi-Fi and sound-chip power saving", ""))

    def test_udev_runs_it_on_every_power_supply_event(self):
        rule = RULE.read_text(encoding="utf-8")
        self.assertIn('SUBSYSTEM=="power_supply", ACTION=="add|change"', rule)
        self.assertIn("/usr/lib/spaced-linux/spaced-power-profile", rule)
        self.assertTrue(os.access(SCRIPT, os.X_OK))


if __name__ == "__main__":
    unittest.main()
