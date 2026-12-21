"""Issue #447: spaced-battery-status must be read-only and report what the
machine really supports, from fake /sys, /proc and /etc trees."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / 'overlays/usr/local/bin/spaced-battery-status'

SWAPS_HEADER = 'Filename\t\t\t\tType\t\tSize\t\tUsed\tPriority\n'


class BatteryStatusTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def write(self, relpath, content):
        path = self.root / relpath
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)

    def battery(self, name, values):
        for key, value in values.items():
            self.write(f'sys/class/power_supply/{name}/{key}', str(value) + '\n')

    def run_tool(self):
        env = dict(os.environ, SPACED_ROOT=str(self.root))
        result = subprocess.run([str(TOOL)], env=env, capture_output=True,
                                text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def snapshot(self):
        state = {}
        for path in sorted(self.root.rglob('*')):
            if path.is_file():
                state[str(path.relative_to(self.root))] = (
                    path.stat().st_mtime_ns, path.read_bytes())
        return state

    def test_tool_is_executable(self):
        self.assertTrue(os.access(TOOL, os.X_OK), 'spaced-battery-status must be executable')

    def test_machine_without_battery_reports_none(self):
        self.write('sys/power/state', 'freeze mem disk\n')
        output = self.run_tool()
        self.assertIn('Battery: none\n', output)
        self.assertNotIn('Battery capacity:', output)

    def test_energy_battery_health_and_rate(self):
        self.battery('BAT0', {'type': 'Battery', 'capacity': 87,
                              'status': 'discharging', 'energy_now': 40000000,
                              'energy_full': 50000000,
                              'energy_full_design': 55000000,
                              'power_now': 12300000})
        output = self.run_tool()
        self.assertIn('Battery: BAT0\n', output)
        self.assertIn('Battery capacity: 87%\n', output)
        self.assertIn('Battery status: discharging\n', output)
        self.assertIn('Battery health: 90%\n', output)
        self.assertIn('Battery rate: 12.3 W\n', output)

    def test_charge_battery_health_and_rate(self):
        self.battery('BAT1', {'type': 'Battery', 'capacity': 64,
                              'status': 'charging', 'charge_now': 3200,
                              'charge_full': 4900, 'charge_full_design': 5000,
                              'current_now': 2000000, 'voltage_now': 7500000})
        output = self.run_tool()
        self.assertIn('Battery health: 98%\n', output)
        self.assertIn('Battery rate: 15.0 W\n', output)

    def test_health_is_clamped_to_100_percent(self):
        self.battery('BAT0', {'type': 'Battery', 'capacity': 100,
                              'status': 'full', 'energy_full': 55000000,
                              'energy_full_design': 50000000})
        self.assertIn('Battery health: 100%\n', self.run_tool())

    def test_health_unknown_without_design_capacity(self):
        self.battery('BAT0', {'type': 'Battery', 'capacity': 50,
                              'status': 'discharging', 'energy_now': 25000000,
                              'energy_full': 50000000})
        self.assertIn('Battery health: unknown\n', self.run_tool())

    def test_rate_unknown_without_readings(self):
        self.battery('BAT0', {'type': 'Battery', 'capacity': 50,
                              'status': 'discharging'})
        self.assertIn('Battery rate: unknown\n', self.run_tool())

    def test_charge_thresholds_available_and_active(self):
        self.battery('BAT0', {'type': 'Battery', 'capacity': 80,
                              'status': 'discharging',
                              'charge_control_end_threshold': 80,
                              'charge_control_start_threshold': 75})
        output = self.run_tool()
        self.assertIn('Charge thresholds: available\n', output)
        self.assertIn('Charge limit end: 80%\n', output)
        self.assertIn('Charge limit active: yes\n', output)

    def test_charge_threshold_at_100_is_not_active(self):
        self.battery('BAT0', {'type': 'Battery', 'capacity': 90,
                              'status': 'discharging',
                              'charge_control_end_threshold': 100})
        output = self.run_tool()
        self.assertIn('Charge thresholds: available\n', output)
        self.assertIn('Charge limit active: no\n', output)

    def test_charge_thresholds_unavailable(self):
        self.battery('BAT0', {'type': 'Battery', 'capacity': 50,
                              'status': 'discharging'})
        output = self.run_tool()
        self.assertIn('Charge thresholds: unavailable\n', output)
        self.assertIn('Charge limit end: none\n', output)

    def test_kernel_hibernation_support_from_state(self):
        self.write('sys/power/state', 'freeze mem disk\n')
        self.assertIn('Hibernation kernel: supported\n', self.run_tool())
        self.write('sys/power/state', 'freeze mem\n')
        self.assertIn('Hibernation kernel: unsupported\n', self.run_tool())

    def test_swap_total_excludes_zram(self):
        self.write('proc/swaps', SWAPS_HEADER +
                   '/dev/zram0\tpartition\t4194304\t0\t-1\n'
                   '/swapfile\tfile\t\t8388608\t0\t-1\n')
        self.write('sys/power/image_size', '8589934592\n')
        output = self.run_tool()
        self.assertIn('Swap total: 8.0 GiB\n', output)
        self.assertIn('Swap enough: yes\n', output)

    def test_swap_not_enough_for_image(self):
        self.write('proc/swaps', SWAPS_HEADER + '/swapfile\tfile\t\t8388608\t0\t-1\n')
        self.write('sys/power/image_size', '34359738368\n')
        output = self.run_tool()
        self.assertIn('Swap enough: no\n', output)
        self.assertIn('Hibernation ready: no\n', output)

    def test_swap_enough_unknown_without_image_size(self):
        self.write('proc/swaps', SWAPS_HEADER + '/swapfile\tfile\t\t8388608\t0\t-1\n')
        self.assertIn('Swap enough: unknown\n', self.run_tool())

    def test_resume_configured_via_cmdline(self):
        self.write('proc/cmdline',
                   'BOOT_IMAGE=/boot/vmlinuz ro quiet resume=UUID=abcd-1234 resume_offset=4242\n')
        self.assertIn('Resume configured: yes\n', self.run_tool())

    def test_resume_configured_via_initramfs_conf(self):
        self.write('etc/initramfs-tools/conf.d/resume', 'RESUME=UUID=abcd-1234\n')
        self.assertIn('Resume configured: yes\n', self.run_tool())

    def test_resume_none_is_not_configured(self):
        self.write('etc/initramfs-tools/conf.d/resume', 'RESUME=none\n')
        self.assertIn('Resume configured: no\n', self.run_tool())

    def test_resume_not_configured(self):
        self.write('proc/cmdline', 'BOOT_IMAGE=/boot/vmlinuz ro quiet\n')
        self.assertIn('Resume configured: no\n', self.run_tool())

    def test_hibernation_ready_when_everything_present(self):
        self.write('sys/power/state', 'freeze mem disk\n')
        self.write('sys/power/image_size', '4294967296\n')
        self.write('proc/swaps', SWAPS_HEADER + '/swapfile\tfile\t\t8388608\t0\t-1\n')
        self.write('proc/cmdline', 'ro quiet resume=UUID=abcd resume_offset=4242\n')
        output = self.run_tool()
        self.assertIn('Hibernation kernel: supported\n', output)
        self.assertIn('Hibernation image size: 4.0 GiB\n', output)
        self.assertIn('Hibernation ready: yes\n', output)

    def test_elogind_settings_are_reported(self):
        self.write('etc/elogind/logind.conf',
                   '[Login]\nIdleAction=suspend-then-hibernate\n'
                   'IdleActionSec=45min\nHandleLidSwitch=suspend\n'
                   'SleepOperation=suspend-then-hibernate suspend\n')
        self.write('etc/elogind/sleep.conf',
                   '[Sleep]\nHibernateDelaySec=30min\nAllowSuspendThenHibernate=yes\n')
        output = self.run_tool()
        self.assertIn('elogind IdleAction: suspend-then-hibernate\n', output)
        self.assertIn('elogind IdleActionSec: 45min\n', output)
        self.assertIn('elogind HandleLidSwitch: suspend\n', output)
        self.assertIn('elogind SleepOperation: suspend-then-hibernate suspend\n', output)
        self.assertIn('elogind HibernateDelaySec: 30min\n', output)
        self.assertIn('elogind AllowSuspendThenHibernate: yes\n', output)

    def test_elogind_dropins_override_the_main_file(self):
        self.write('etc/elogind/logind.conf', 'IdleAction=ignore\n')
        self.write('etc/elogind/logind.conf.d/10-spaced.conf',
                   'IdleAction=suspend-then-hibernate\n')
        self.write('etc/elogind/sleep.conf', 'HibernateDelaySec=\n')
        self.write('etc/elogind/sleep.conf.d/10-spaced.conf',
                   'HibernateDelaySec=20min\n')
        output = self.run_tool()
        self.assertIn('elogind IdleAction: suspend-then-hibernate\n', output)
        self.assertIn('elogind HibernateDelaySec: 20min\n', output)

    def test_commented_elogind_settings_are_not_set(self):
        self.write('etc/elogind/logind.conf',
                   '#IdleAction=ignore\n#IdleActionSec=30min\n')
        self.write('etc/elogind/sleep.conf', '#HibernateDelaySec=\n')
        output = self.run_tool()
        self.assertIn('elogind IdleAction: not set\n', output)
        self.assertIn('elogind IdleActionSec: not set\n', output)
        self.assertIn('elogind HibernateDelaySec: not set\n', output)

    def test_sleep_mode_reports_the_active_option(self):
        self.write('sys/power/mem_sleep', 's2idle [deep]\n')
        self.assertIn('Sleep mode: deep\n', self.run_tool())
        self.write('sys/power/mem_sleep', 'deep [s2idle]\n')
        self.assertIn('Sleep mode: s2idle\n', self.run_tool())

    def test_sleep_mode_unknown_without_mem_sleep(self):
        self.assertIn('Sleep mode: unknown\n', self.run_tool())

    def test_tool_never_writes(self):
        self.write('sys/power/state', 'freeze mem disk\n')
        self.battery('BAT0', {'type': 'Battery', 'capacity': 80,
                              'status': 'discharging',
                              'charge_control_end_threshold': 80})
        self.write('etc/elogind/logind.conf', 'IdleAction=ignore\n')
        before = self.snapshot()
        self.run_tool()
        self.assertEqual(before, self.snapshot(),
                         'spaced-battery-status modified the fake tree')


if __name__ == '__main__':
    unittest.main()