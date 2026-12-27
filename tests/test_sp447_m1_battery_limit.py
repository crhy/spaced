"""Issue #447 milestone 1: spaced-battery-limit writes a validated charge
limit through sysfs (ground truth) or the firmware's UPower threshold, from
fake /sys trees with stubbed upower/busctl."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / 'overlays/usr/local/bin/spaced-battery-limit'
POLICY = ROOT / 'overlays/usr/share/polkit-1/actions/com.spacedlinux.battery.policy'

SWAPS_HEADER = 'Filename\t\t\t\tType\t\tSize\t\tUsed\tPriority\n'


class BatteryLimitTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.bin = Path(self.temp.name) / 'bin'
        self.bin.mkdir()
        self.calls = Path(self.temp.name) / 'calls.log'
        # Never send a test charge-limit request to the host battery.
        self.stub("upower", "exit 1")
        self.stub("busctl", "exit 1")

    def write(self, relpath, content, mode=None):
        path = self.root / relpath
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)
        if mode is not None:
            path.chmod(mode)

    def stub(self, name, body):
        path = self.bin / name
        path.write_text('#!/bin/sh\n' + body + '\n')
        path.chmod(0o755)

    def battery(self, name, values):
        for key, value in values.items():
            self.write(f'sys/class/power_supply/{name}/{key}', str(value) + '\n')

    def run_tool(self, *args):
        env = dict(os.environ, SPACED_ROOT=str(self.root),
                   PATH=f'{self.bin}:{os.environ["PATH"]}')
        return subprocess.run([str(TOOL), *args], env=env,
                              capture_output=True, text=True, timeout=30)

    def test_tool_is_executable(self):
        self.assertTrue(os.access(TOOL, os.X_OK), 'spaced-battery-limit must be executable')

    def test_status_reports_sysfs_threshold(self):
        self.battery('BAT0', {'type': 'Battery', 'capacity': 80, 'status': 'discharging',
                              'charge_control_end_threshold': 80})
        result = self.run_tool('status')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('Charge thresholds: available\n', result.stdout)
        self.assertIn('Charge limit end: 80%\n', result.stdout)
        self.assertIn('Charge limit active: yes\n', result.stdout)

    def test_status_without_battery(self):
        result = self.run_tool('status')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('Charge thresholds: unavailable\n', result.stdout)
        self.assertIn('Charge limit end: none\n', result.stdout)
        self.assertIn('Charge limit active: no\n', result.stdout)

    def test_on_writes_default_80_to_sysfs(self):
        self.battery('BAT0', {'type': 'Battery', 'capacity': 80, 'status': 'discharging'})
        self.write('sys/class/power_supply/BAT0/charge_control_end_threshold', '0\n', 0o666)
        result = self.run_tool('on')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('Charge limit: 80%\n', result.stdout)
        self.assertEqual((self.root / 'sys/class/power_supply/BAT0/charge_control_end_threshold').read_text(), '80')

    def test_on_writes_requested_percent(self):
        self.battery('BAT0', {'type': 'Battery', 'capacity': 50, 'status': 'discharging'})
        self.write('sys/class/power_supply/BAT0/charge_control_end_threshold', '0\n', 0o666)
        result = self.run_tool('on', '90')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('Charge limit: 90%\n', result.stdout)
        self.assertEqual((self.root / 'sys/class/power_supply/BAT0/charge_control_end_threshold').read_text(), '90')

    def test_off_clears_sysfs_threshold(self):
        # Off is 100, not 0: firmware can refuse a written 0.
        self.battery('BAT0', {'type': 'Battery', 'capacity': 80, 'status': 'discharging'})
        self.write('sys/class/power_supply/BAT0/charge_control_end_threshold', '80\n', 0o666)
        result = self.run_tool('off')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('Charge limit: off\n', result.stdout)
        self.assertEqual((self.root / 'sys/class/power_supply/BAT0/charge_control_end_threshold').read_text(), '100')

    def test_sysfs_threshold_that_cannot_be_written_fails(self):
        # A threshold that exists is the truth even when it cannot be written;
        # UPower is only the fallback for machines with no sysfs file.
        self.battery('BAT0', {'type': 'Battery', 'capacity': 80, 'status': 'discharging'})
        (self.root / 'sys/class/power_supply/BAT0/charge_control_end_threshold').mkdir()
        self.stub('upower', 'echo /org/freedesktop/UPower/devices/battery_BAT0')
        self.stub('busctl', f'echo "busctl $*" >> {self.calls}')
        result = self.run_tool('on', '90')
        self.assertEqual(result.returncode, 1)
        self.assertIn('cannot be written', result.stderr)
        self.assertFalse(self.calls.exists(), 'UPower must not be used when a sysfs threshold exists')

    def test_limit_policy_asks_for_an_admin(self):
        text = POLICY.read_text()
        self.assertIn('com.spacedlinux.battery.limit', text)
        self.assertIn('<allow_active>auth_admin_keep</allow_active>', text)
        self.assertIn('/usr/local/bin/spaced-battery-limit', text)

    def test_on_rejects_invalid_percent(self):
        self.battery('BAT0', {'type': 'Battery', 'capacity': 80, 'status': 'discharging'})
        self.write('sys/class/power_supply/BAT0/charge_control_end_threshold', '0\n', 0o666)
        for bad in ('0', '101', 'abc', '80%', '-5', '999'):
            result = self.run_tool('on', bad)
            self.assertEqual(result.returncode, 1, f'{bad} accepted: {result.stdout}')
            self.assertIn('whole number from 1 to 100', result.stderr)
        self.assertEqual((self.root / 'sys/class/power_supply/BAT0/charge_control_end_threshold').read_text(), '0\n')

    def test_without_battery_errors(self):
        result = self.run_tool('on')
        self.assertEqual(result.returncode, 1)
        self.assertIn('No battery on this machine.', result.stderr)

    def test_falls_back_to_upower_without_sysfs_file(self):
        self.battery('BAT0', {'type': 'Battery', 'capacity': 80, 'status': 'discharging'})
        self.stub('upower', "echo /org/freedesktop/UPower/devices/battery_BAT0")
        self.stub('busctl', f'echo "busctl $*" >> {self.calls}')
        result = self.run_tool('on')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('Charge limit: firmware default', result.stdout)
        self.assertIn('EnableChargeThreshold b true', self.calls.read_text())
        result = self.run_tool('off')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('EnableChargeThreshold b false', self.calls.read_text())

    def test_unsupported_machine_reports_plainly(self):
        self.battery('BAT0', {'type': 'Battery', 'capacity': 80, 'status': 'discharging'})
        result = self.run_tool('on')
        self.assertEqual(result.returncode, 1)
        self.assertIn('does not support a charge limit', result.stderr)

    def test_usage_for_unknown_command(self):
        result = self.run_tool('bogus')
        self.assertEqual(result.returncode, 2)
        self.assertIn('Usage: spaced-battery-limit', result.stderr)


if __name__ == '__main__':
    unittest.main()