"""Issue #447 milestone 1: the Battery settings dialog offers only what the
machine supports. The decision rules are pure functions over the two read-only
reports; the shipped dialog is driven under Xvfb by tests/battery_settings_probe.py."""
import importlib.machinery
import importlib.util
import os
from pathlib import Path
import shutil
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
LIB = ROOT / 'overlays/usr/lib/spaced-linux'
loader = importlib.machinery.SourceFileLoader('battery_settings_ui',
                                              str(LIB / 'spaced-battery-settings.py'))
spec = importlib.util.spec_from_loader(loader.name, loader)
ui = importlib.util.module_from_spec(spec)
loader.exec_module(ui)

READY_STATUS = ('Battery: BAT0\n'
                'Battery capacity: 87%\n'
                'Battery status: discharging\n'
                'Battery health: 90%\n'
                'Charge thresholds: available\n'
                'Charge limit end: 80%\n'
                'Charge limit active: yes\n')
READY_EXPLAIN = ('Hibernation kernel: supported\n'
                 'Secure Boot: off\n'
                 'Swap: 8.0 GiB\n'
                 'Image size: 4.0 GiB\n'
                 'Swap fit: yes\n'
                 'Encrypted swap: no\n'
                 'Resume: configured\n'
                 'Hibernation ready: yes\n'
                 'Reason: Everything needed is present.\n')

NO_BATTERY_STATUS = ('Battery: none\n'
                     'Charge thresholds: unavailable\n'
                     'Charge limit end: none\n'
                     'Charge limit active: no\n')
NO_BATTERY_EXPLAIN = ('Hibernation kernel: supported\n'
                      'Secure Boot: off\n'
                      'Swap: 8.0 GiB\n'
                      'Image size: 4.0 GiB\n'
                      'Swap fit: yes\n'
                      'Encrypted swap: no\n'
                      'Resume: configured\n'
                      'Hibernation ready: yes\n'
                      'Reason: Everything needed is present.\n')

SB_EXPLAIN = ('Hibernation kernel: supported\n'
              'Secure Boot: on\n'
              'Swap: 8.0 GiB\n'
              'Image size: 4.0 GiB\n'
              'Swap fit: yes\n'
              'Encrypted swap: no\n'
              'Resume: configured\n'
              'Hibernation ready: no\n'
              'Reason: Secure Boot is on: hibernation does not work while Secure Boot is enabled.\n')

NO_KERNEL_EXPLAIN = ('Hibernation kernel: unsupported\n'
                     'Secure Boot: off\n'
                     'Swap: 0 B\n'
                     'Image size: 4.0 GiB\n'
                     'Swap fit: no\n'
                     'Encrypted swap: none\n'
                     'Resume: missing\n'
                     'Hibernation ready: no\n'
                     'Reason: The kernel offers no hibernation here: lockdown or nohibernate removed disk from /sys/power/state.\n')

RESUME_MISSING_EXPLAIN = ('Hibernation kernel: supported\n'
                          'Secure Boot: off\n'
                          'Swap: 16.0 GiB\n'
                          'Image size: 4.0 GiB\n'
                          'Swap fit: yes\n'
                          'Encrypted swap: yes\n'
                          'Resume: missing\n'
                          'Hibernation ready: no\n'
                          'Reason: Encrypted swap has no resume configured: setup writes resume= for the mapper device.\n')

SWAP_SMALL_EXPLAIN = ('Hibernation kernel: supported\n'
                      'Secure Boot: off\n'
                      'Swap: 2.0 GiB\n'
                      'Image size: 8.0 GiB\n'
                      'Swap fit: no\n'
                      'Encrypted swap: no\n'
                      'Resume: configured\n'
                      'Hibernation ready: no\n'
                      'Reason: Swap is smaller than the hibernation image: setup creates a RAM-sized swap file.\n')


class Recorder:
    """Records the commands the dialog runs; never runs anything real."""

    def __init__(self, status=READY_STATUS, explain=READY_EXPLAIN):
        self.calls = []
        self.status = status
        self.explain = explain

    def __call__(self, argv, capture_output=False, text=False, timeout=None):
        self.calls.append(list(argv))
        first = Path(argv[0]).name
        if first == 'spaced-battery-status':
            stdout = self.status
        elif first == 'spaced-hibernation-setup':
            stdout = self.explain
        else:
            stdout = ''
        return type('Result', (), {'returncode': 0, 'stdout': stdout, 'stderr': ''})()


class ParseTests(unittest.TestCase):
    def test_parse_report(self):
        data = ui.parse_report(READY_STATUS)
        self.assertEqual(data['Battery capacity'], '87%')
        self.assertEqual(data['Charge limit end'], '80%')

    def test_hibernation_plan_ready(self):
        plan = ui.hibernation_plan(ui.parse_report(READY_EXPLAIN))
        self.assertEqual(plan['action'], 'hibernate')

    def test_hibernation_plan_secure_boot(self):
        plan = ui.hibernation_plan(ui.parse_report(SB_EXPLAIN))
        self.assertEqual(plan['action'], 'none')
        self.assertIn('Secure Boot', plan['reason'])

    def test_hibernation_plan_kernel_unsupported(self):
        plan = ui.hibernation_plan(ui.parse_report(NO_KERNEL_EXPLAIN))
        self.assertEqual(plan['action'], 'none')

    def test_hibernation_plan_encrypted_swap_without_resume(self):
        plan = ui.hibernation_plan(ui.parse_report(RESUME_MISSING_EXPLAIN))
        self.assertEqual(plan['action'], 'setup')
        self.assertIn('Encrypted swap has no resume', plan['reason'])

    def test_hibernation_plan_swap_too_small(self):
        plan = ui.hibernation_plan(ui.parse_report(SWAP_SMALL_EXPLAIN))
        self.assertEqual(plan['action'], 'setup')
        self.assertIn('swap file', plan['reason'])

    def test_battery_line_without_battery(self):
        self.assertEqual(ui.battery_line(ui.parse_report(NO_BATTERY_STATUS)),
                         'No battery on this machine.')

    def test_limit_line_unsupported(self):
        self.assertIn('not supported', ui.limit_line(ui.parse_report(NO_BATTERY_STATUS)))

    def test_limit_line_active(self):
        self.assertEqual(ui.limit_line(ui.parse_report(READY_STATUS)),
                         'Charge limit: 80% (active)')


class WindowTests(unittest.TestCase):
    def build(self, recorder, status=READY_STATUS, explain=READY_EXPLAIN):
        window, widgets = ui.build_window(status, explain, run=recorder)
        return window, widgets

    def test_ready_machine_offers_hibernate(self):
        recorder = Recorder()
        _window, widgets = self.build(recorder)
        self.assertTrue(widgets['hibernate_button'].get_visible())
        self.assertFalse(widgets['setup_button'].get_visible())
        self.assertIn('Hibernation is ready.', widgets['hibernation_label'].get_text())

    def test_hibernate_click_runs_loginctl(self):
        recorder = Recorder()
        _window, widgets = self.build(recorder)
        widgets['hibernate_button'].emit('clicked')
        self.assertIn(['loginctl', 'hibernate'], recorder.calls)

    def test_setup_machine_offers_setup(self):
        recorder = Recorder(explain=RESUME_MISSING_EXPLAIN)
        _window, widgets = self.build(recorder, explain=RESUME_MISSING_EXPLAIN)
        self.assertTrue(widgets['setup_button'].get_visible())
        self.assertFalse(widgets['hibernate_button'].get_visible())
        widgets['setup_button'].emit('clicked')
        self.assertTrue(any(call[0] == 'pkexec' for call in recorder.calls))

    def test_secure_boot_machine_offers_nothing(self):
        recorder = Recorder(explain=SB_EXPLAIN)
        _window, widgets = self.build(recorder, explain=SB_EXPLAIN)
        self.assertFalse(widgets['hibernate_button'].get_visible())
        self.assertFalse(widgets['setup_button'].get_visible())
        self.assertIn('Secure Boot', widgets['hibernation_label'].get_text())

    def test_limit_controls_on_supported_machine(self):
        recorder = Recorder()
        _window, widgets = self.build(recorder)
        self.assertTrue(widgets['limit_on'].get_visible())
        widgets['limit_entry'].set_text('90')
        widgets['limit_on'].emit('clicked')
        self.assertTrue(any(call[-2:] == ['on', '90'] for call in recorder.calls))

    def test_limit_entry_rejects_invalid_percent(self):
        recorder = Recorder()
        _window, widgets = self.build(recorder)
        widgets['limit_entry'].set_text('150')
        widgets['limit_on'].emit('clicked')
        self.assertFalse(any(call[0].endswith('spaced-battery-limit') for call in recorder.calls))
        self.assertIn('1 to 100', widgets['limit_label'].get_text())

    def test_no_battery_machine_still_reports(self):
        recorder = Recorder(status=NO_BATTERY_STATUS, explain=NO_BATTERY_EXPLAIN)
        _window, widgets = self.build(recorder, status=NO_BATTERY_STATUS)
        self.assertEqual(widgets['battery_label'].get_text(), 'No battery on this machine.')
        self.assertFalse(widgets['limit_on'].get_visible())
        self.assertTrue(widgets['hibernate_button'].get_visible())


class ProbeTests(unittest.TestCase):
    """The shipped dialog, realized under Xvfb over three fake machines."""

    PROBE = ROOT / 'tests' / 'battery_settings_probe.py'

    @unittest.skipUnless(shutil.which('xvfb-run') and shutil.which('Xvfb'),
                         'requires Xvfb')
    def test_probe(self):
        result = subprocess.run(['xvfb-run', '-a', sys.executable, str(self.PROBE)],
                                capture_output=True, text=True, timeout=120,
                                env=dict(os.environ, NO_AT_BRIDGE='1'))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('PROBE_ALL_OK', result.stdout)


if __name__ == '__main__':
    unittest.main()