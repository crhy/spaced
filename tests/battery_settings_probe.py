#!/usr/bin/env python3
"""Issue #447 milestone 1: the shipped Battery settings dialog must offer only
what the machine supports - hibernate when ready, setup when fixable, a plain
reason when not - and the charge-limit controls only where the firmware has a
threshold. This probe realizes the REAL window under Xvfb over three fake
machines; every command is a recorder, so loginctl and pkexec never run.
Each machine calls show_all() exactly as main() does, so hidden controls must
stay hidden (set_no_show_all) and the setup thread is driven to completion.

Prints one PROBE line per check and PROBE_ALL_OK when all pass; exit 0 only
then. tests/test_sp447_m1_settings_ui.py runs it under xvfb-run."""
import importlib.machinery
import importlib.util
import sys
import time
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


def spin_until(predicate, timeout=10.0):
    deadline = time.monotonic() + timeout
    while not predicate() and time.monotonic() < deadline:
        while Gtk.events_pending():
            Gtk.main_iteration()
        time.sleep(0.01)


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
BTRFS_EXPLAIN = ('Hibernation kernel: supported\nSecure Boot: off\nSwap: 2.0 GiB\n'
                 'Root filesystem: btrfs\nSwap re-key: no\n'
                 'Image size: 8.0 GiB\nSwap fit: no\nEncrypted swap: no\n'
                 'Resume: configured\nHibernation ready: no\n'
                 'Reason: Root filesystem is btrfs: an active swap file in the root '
                 'subvolume blocks Timeshift snapshots, so a swap partition is needed.\n')

# Machine 1: a ready laptop with an active 80% limit.
recorder = Recorder(READY_STATUS, READY_EXPLAIN)
window, widgets = ui.build_window(READY_STATUS, READY_EXPLAIN, run=recorder)
window.show_all()
check('ready laptop shows battery', 'BAT0' in widgets['battery_label'].get_text(),
      widgets['battery_label'].get_text())
check('ready laptop shows active limit', '80% (active)' in widgets['limit_label'].get_text(),
      widgets['limit_label'].get_text())
check('ready laptop offers hibernate after show_all', widgets['hibernate_button'].get_visible())
check('ready laptop hides setup after show_all', not widgets['setup_button'].get_visible())
widgets['hibernate_button'].emit('clicked')
check('ready laptop hibernate runs loginctl', ['loginctl', 'hibernate'] in recorder.calls,
      str(recorder.calls))
widgets['limit_on'].emit('clicked')
check('ready laptop limit runs pkexec',
      any(call[0] == 'pkexec' and call[-2:] == ['on', '80'] for call in recorder.calls),
      str(recorder.calls))

# Machine 2: Secure Boot on - nothing offered, plain reason.
recorder = Recorder(READY_STATUS, SB_EXPLAIN)
window, widgets = ui.build_window(READY_STATUS, SB_EXPLAIN, run=recorder)
window.show_all()
check('secure boot hides hibernate after show_all', not widgets['hibernate_button'].get_visible())
check('secure boot hides setup after show_all', not widgets['setup_button'].get_visible())
check('secure boot explains', 'Secure Boot' in widgets['hibernation_label'].get_text(),
      widgets['hibernation_label'].get_text())

# Machine 3: batteryless desktop, swap too small - setup offered, no limit controls.
recorder = Recorder(NO_BATTERY_STATUS, FIXABLE_EXPLAIN)
window, widgets = ui.build_window(NO_BATTERY_STATUS, FIXABLE_EXPLAIN, run=recorder)
window.show_all()
check('batteryless desktop says none', widgets['battery_label'].get_text() == 'No battery on this machine.',
      widgets['battery_label'].get_text())
check('batteryless desktop hides limit controls after show_all',
      not widgets['limit_on'].get_visible() and not widgets['limit_entry'].get_visible())
check('batteryless desktop offers setup after show_all', widgets['setup_button'].get_visible())
widgets['setup_button'].emit('clicked')
check('setup disables the buttons while it runs', not widgets['setup_button'].get_sensitive())
spin_until(lambda: widgets['setup_button'].get_sensitive())
check('batteryless desktop setup uses pkexec', any(call[0] == 'pkexec' for call in recorder.calls),
      str(recorder.calls))
check('setup success says a restart is needed', 'restart' in widgets['hibernation_label'].get_text(),
      widgets['hibernation_label'].get_text())
check('setup keeps hibernate hidden until reboot', not widgets['hibernate_button'].get_visible())

# Machine 4: btrfs root, swap too small - a swap partition is needed, nothing offered.
recorder = Recorder(NO_BATTERY_STATUS, BTRFS_EXPLAIN)
window, widgets = ui.build_window(NO_BATTERY_STATUS, BTRFS_EXPLAIN, run=recorder)
window.show_all()
check('btrfs root offers nothing', not widgets['setup_button'].get_visible()
      and not widgets['hibernate_button'].get_visible())
check('btrfs root explains the partition', 'swap partition' in widgets['hibernation_label'].get_text(),
      widgets['hibernation_label'].get_text())

if FAILED:
    print(f'PROBE_FAILED {len(FAILED)}', flush=True)
    sys.exit(1)
print('PROBE_ALL_OK', flush=True)
sys.exit(0)