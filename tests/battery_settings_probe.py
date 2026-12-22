#!/usr/bin/env python3
"""Issue #447 milestone 1: the shipped Battery settings dialog must offer only
what the machine supports - hibernate when ready, setup when fixable, a plain
reason when not - and the charge-limit controls only where the firmware has a
threshold. This probe realizes the REAL window under Xvfb over three fake
machines; every command is a recorder, so loginctl and pkexec never run.

Prints one PROBE line per check and PROBE_ALL_OK when all pass; exit 0 only
then. tests/test_sp447_m1_settings_ui.py runs it under xvfb-run."""
import importlib.machinery
import importlib.util
import sys
from pathlib import Path

sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parents[1]
LIB = ROOT / 'overlays/usr/lib/spaced-linux'

import gi
gi.require_version('Gtk', '3.0')
from gi.repository import Gtk

loader = importlib.machinery.SourceFileLoader('battery_settings_ui',
                                              str(LIB / 'spaced-battery-settings.py'))
spec = importlib.util.spec_from_loader(loader.name, loader)
ui = importlib.util.module_from_spec(spec)
loader.exec_module(ui)

FAILED = []


def check(name, condition, detail=''):
    if condition:
        print(f'PROBE ok {name}', flush=True)
    else:
        FAILED.append(name)
        print(f'PROBE fail {name} :: {detail}', flush=True)


class Recorder:
    def __init__(self, status, explain):
        self.calls = []
        self.status = status
        self.explain = explain

    def __call__(self, argv, capture_output=False, text=False, timeout=None):
        self.calls.append(list(argv))
        first = Path(argv[0]).name
        stdout = (self.status if first == 'spaced-battery-status'
                  else self.explain if first == 'spaced-hibernation-setup' else '')
        return type('Result', (), {'returncode': 0, 'stdout': stdout, 'stderr': ''})()


READY_STATUS = ('Battery: BAT0\nBattery capacity: 87%\nBattery status: discharging\n'
                'Battery health: 90%\nCharge thresholds: available\n'
                'Charge limit end: 80%\nCharge limit active: yes\n')
READY_EXPLAIN = ('Hibernation kernel: supported\nSecure Boot: off\nSwap: 8.0 GiB\n'
                 'Image size: 4.0 GiB\nSwap fit: yes\nEncrypted swap: no\n'
                 'Resume: configured\nHibernation ready: yes\n'
                 'Reason: Everything needed is present.\n')
NO_BATTERY_STATUS = ('Battery: none\nCharge thresholds: unavailable\n'
                     'Charge limit end: none\nCharge limit active: no\n')
SB_EXPLAIN = ('Hibernation kernel: supported\nSecure Boot: on\nSwap: 8.0 GiB\n'
              'Image size: 4.0 GiB\nSwap fit: yes\nEncrypted swap: no\n'
              'Resume: configured\nHibernation ready: no\n'
              'Reason: Secure Boot is on.\n')
FIXABLE_EXPLAIN = ('Hibernation kernel: supported\nSecure Boot: off\nSwap: 2.0 GiB\n'
                   'Image size: 8.0 GiB\nSwap fit: no\nEncrypted swap: no\n'
                   'Resume: configured\nHibernation ready: no\n'
                   'Reason: Swap is smaller than the hibernation image.\n')

# Machine 1: a ready laptop with an active 80% limit.
recorder = Recorder(READY_STATUS, READY_EXPLAIN)
window, widgets = ui.build_window(READY_STATUS, READY_EXPLAIN, run=recorder)
check('ready laptop shows battery', 'BAT0' in widgets['battery_label'].get_text(),
      widgets['battery_label'].get_text())
check('ready laptop shows active limit', '80% (active)' in widgets['limit_label'].get_text(),
      widgets['limit_label'].get_text())
check('ready laptop offers hibernate', widgets['hibernate_button'].get_visible())
check('ready laptop hides setup', not widgets['setup_button'].get_visible())
widgets['hibernate_button'].emit('clicked')
check('ready laptop hibernate runs loginctl', ['loginctl', 'hibernate'] in recorder.calls,
      str(recorder.calls))

# Machine 2: Secure Boot on - nothing offered, plain reason.
recorder = Recorder(READY_STATUS, SB_EXPLAIN)
window, widgets = ui.build_window(READY_STATUS, SB_EXPLAIN, run=recorder)
check('secure boot hides hibernate', not widgets['hibernate_button'].get_visible())
check('secure boot hides setup', not widgets['setup_button'].get_visible())
check('secure boot explains', 'Secure Boot' in widgets['hibernation_label'].get_text(),
      widgets['hibernation_label'].get_text())

# Machine 3: batteryless desktop, swap too small - setup offered, no limit controls.
recorder = Recorder(NO_BATTERY_STATUS, FIXABLE_EXPLAIN)
window, widgets = ui.build_window(NO_BATTERY_STATUS, FIXABLE_EXPLAIN, run=recorder)
check('batteryless desktop says none', widgets['battery_label'].get_text() == 'No battery on this machine.',
      widgets['battery_label'].get_text())
check('batteryless desktop hides limit controls', not widgets['limit_on'].get_visible())
check('batteryless desktop offers setup', widgets['setup_button'].get_visible())
widgets['setup_button'].emit('clicked')
check('batteryless desktop setup uses pkexec', any(call[0] == 'pkexec' for call in recorder.calls),
      str(recorder.calls))

if FAILED:
    print(f'PROBE_FAILED {len(FAILED)}', flush=True)
    sys.exit(1)
print('PROBE_ALL_OK', flush=True)
sys.exit(0)