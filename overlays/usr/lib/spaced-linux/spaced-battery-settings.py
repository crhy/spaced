#!/usr/bin/python3
"""Spaced battery settings: charge limit and hibernation (issue #447).

One plain GTK3 dialog that follows the desktop theme like every Spaced app.
Every control degrades to "this machine does not support that" using the
read-only reports of spaced-battery-status and spaced-hibernation-setup
--explain, so hibernation is only offered where it can work: kernel hibernation
(disk in /sys/power/state), no Secure Boot, swap at least the image size, and a
configured resume device. Hibernation runs through elogind (loginctl), never a
second power daemon competing with the desktop power manager. The charge-limit
buttons run through pkexec (the firmware threshold is a root-owned sysfs file);
status stays unprivileged.
"""
import shutil
import subprocess
import sys
import threading
from pathlib import Path

import gi
gi.require_version('Gtk', '3.0')
from gi.repository import Gio, GLib, Gtk

LIB = Path(__file__).resolve().parent


def tool(name):
    """Find a spaced tool: PATH first (installed system), then the checkout."""
    found = shutil.which(name)
    if found:
        return found
    local = LIB.parent / 'local' / 'bin' / name
    return str(local)


def parse_report(text):
    """Stable 'Key: value' report lines into a dict."""
    data = {}
    for line in text.splitlines():
        if ': ' in line:
            key, _, value = line.partition(': ')
            data[key.strip()] = value.strip()
    return data


def hibernation_plan(explain):
    """What the dialog may offer for hibernation, from the --explain report."""
    if explain.get('Hibernation kernel') != 'supported':
        return {'action': 'none',
                'reason': 'The kernel offers no hibernation here (lockdown or nohibernate removed it).'}
    if explain.get('Secure Boot') == 'on':
        return {'action': 'none',
                'reason': 'Secure Boot is on: hibernation does not work while Secure Boot is enabled.'}
    if explain.get('Swap re-key') == 'random':
        return {'action': 'none',
                'reason': 'Swap is re-keyed at every boot (a random crypttab key): hibernation cannot resume.'}
    if explain.get('Hibernation ready') == 'yes':
        return {'action': 'hibernate', 'reason': 'Hibernation is ready.'}
    if explain.get('Swap fit') != 'yes' and explain.get('Root filesystem') == 'btrfs':
        return {'action': 'none',
                'reason': 'Root filesystem is btrfs: an active swap file there blocks Timeshift snapshots, so a swap partition is needed.'}
    if explain.get('Resume') == 'missing' and explain.get('Encrypted swap') == 'yes':
        reason = 'Encrypted swap has no resume configured; setup writes resume= for the mapper device.'
    elif explain.get('Resume') == 'missing':
        reason = 'No resume device is configured; setup writes resume= on the boot line.'
    elif explain.get('Swap fit') != 'yes':
        reason = 'Swap is too small (or missing) for the hibernation image; setup creates a RAM-sized swap file.'
    else:
        reason = explain.get('Reason', 'Hibernation is not ready.')
    return {'action': 'setup', 'reason': reason}


def battery_line(status):
    name = status.get('Battery', '')
    if not name or name == 'none':
        return 'No battery on this machine.'
    parts = [name]
    for key in ('Battery capacity', 'Battery health', 'Battery status'):
        value = status.get(key)
        if value:
            parts.append(value)
    return 'Battery: ' + ' · '.join(parts)


def limit_line(status):
    if status.get('Charge thresholds') != 'available':
        return 'Charge limit: not supported on this machine.'
    end = status.get('Charge limit end', 'none')
    if status.get('Charge limit active') == 'yes':
        return f'Charge limit: {end} (active)'
    return 'Charge limit: none set'


def command_error(result):
    """What the dialog says when a command failed: 126 is pkexec's cancel."""
    if result.returncode == 126:
        return 'The action was cancelled.'
    text = (result.stderr or '').strip()
    return text or f'The command failed (exit {result.returncode}).'


def power_settings():
    """MATE's power settings, or None where mate-power-manager is absent."""
    source = Gio.SettingsSchemaSource.get_default()
    if source is None or source.lookup('org.mate.power-manager', True) is None:
        return None
    return Gio.Settings.new('org.mate.power-manager')


def build_window(status_text, explain_text, run=subprocess.run, power=None):
    """The dialog itself; status_text/explain_text are the two tool reports.
    run is the subprocess runner (tests record calls with a fake); power holds
    MATE's power settings."""
    status = parse_report(status_text)
    explain = parse_report(explain_text)
    plan = hibernation_plan(explain)
    limit_supported = status.get('Charge thresholds') == 'available'

    window = Gtk.Window(title='Battery and Hibernation')
    window.set_default_size(460, -1)
    outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
    outer.set_border_width(14)
    window.add(outer)

    battery_label = Gtk.Label(label=battery_line(status), xalign=0.0)
    battery_label.set_line_wrap(True)
    outer.pack_start(battery_label, False, False, 0)

    limit_label = Gtk.Label(label=limit_line(status), xalign=0.0)
    limit_label.set_line_wrap(True)
    outer.pack_start(limit_label, False, False, 0)

    limit_entry = Gtk.Entry()
    limit_entry.set_max_length(3)
    end = status.get('Charge limit end', '')
    limit_entry.set_text(end.rstrip('%') if end.rstrip('%').isdigit() else '80')
    limit_on = Gtk.Button(label='Limit charge')
    limit_off = Gtk.Button(label='Unlimit')
    limit_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    limit_row.pack_start(limit_entry, True, True, 0)
    limit_row.pack_start(limit_on, False, False, 0)
    limit_row.pack_start(limit_off, False, False, 0)
    outer.pack_start(limit_row, False, False, 0)
    for widget in (limit_on, limit_off, limit_entry):
        widget.set_no_show_all(True)
        widget.set_visible(limit_supported)

    outer.pack_start(Gtk.Separator(), False, False, 4)

    hibernation_label = Gtk.Label(label=plan['reason'], xalign=0.0)
    hibernation_label.set_line_wrap(True)
    outer.pack_start(hibernation_label, False, False, 0)

    hibernate_button = Gtk.Button(label='Hibernate now')
    setup_button = Gtk.Button(label='Set up hibernation')
    action_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    action_row.pack_start(hibernate_button, False, False, 0)
    action_row.pack_start(setup_button, False, False, 0)
    outer.pack_start(action_row, False, False, 0)
    for widget, shown in ((hibernate_button, plan['action'] == 'hibernate'),
                          (setup_button, plan['action'] == 'setup')):
        widget.set_no_show_all(True)
        widget.set_visible(shown)

    # The default is to shut down, which always works (#683). Hibernating is
    # offered only where it works, and a choice that stopped working is undone.
    critical_check = Gtk.CheckButton(label='Hibernate when the battery is nearly empty')
    critical_check.set_no_show_all(True)
    outer.pack_start(critical_check, False, False, 0)

    def refresh_critical(new_plan, new_status):
        if power is None or new_status.get('Battery', 'none') == 'none':
            critical_check.hide()
            return
        ready = new_plan['action'] == 'hibernate'
        if not ready and power.get_string('action-critical-battery') == 'hibernate':
            power.set_string('action-critical-battery', 'shutdown')
            hibernation_label.set_text(
                new_plan['reason'] + ' A nearly empty battery now shuts the computer down.')
        critical_check.set_active(power.get_string('action-critical-battery') == 'hibernate')
        critical_check.set_visible(ready)

    def on_critical(_button):
        wanted = 'hibernate' if critical_check.get_active() else 'shutdown'
        current = power.get_string('action-critical-battery')
        if (wanted == 'hibernate') != (current == 'hibernate'):
            power.set_string('action-critical-battery', wanted)

    def refresh():
        status_text_new = run_capture([tool('spaced-battery-status')])
        explain_text_new = run_capture([tool('spaced-hibernation-setup'), '--explain'])
        new_status = parse_report(status_text_new)
        new_explain = parse_report(explain_text_new)
        new_plan = hibernation_plan(new_explain)
        battery_label.set_text(battery_line(new_status))
        limit_label.set_text(limit_line(new_status))
        hibernation_label.set_text(new_plan['reason'])
        end = new_status.get('Charge limit end', '')
        if end.rstrip('%').isdigit():
            limit_entry.set_text(end.rstrip('%'))
        hibernate_button.set_visible(new_plan['action'] == 'hibernate')
        setup_button.set_visible(new_plan['action'] == 'setup')
        refresh_critical(new_plan, new_status)

    def run_capture(argv):
        result = run(argv, capture_output=True, text=True, timeout=30)
        return result.stdout if result.returncode == 0 else ''

    def on_limit_on(_button):
        text = limit_entry.get_text().strip()
        if not text.isdigit() or not 1 <= int(text) <= 100:
            limit_label.set_text('Percent must be a whole number from 1 to 100.')
            return
        result = run(['pkexec', tool('spaced-battery-limit'), 'on', text],
                      capture_output=True, text=True)
        if result.returncode != 0:
            limit_label.set_text(command_error(result))
            return
        refresh()

    def on_limit_off(_button):
        result = run(['pkexec', tool('spaced-battery-limit'), 'off'],
                      capture_output=True, text=True)
        if result.returncode != 0:
            limit_label.set_text(command_error(result))
            return
        refresh()

    def on_hibernate(_button):
        result = run(['loginctl', 'hibernate'], capture_output=True, text=True)
        if result.returncode != 0:
            hibernation_label.set_text(command_error(result))

    def on_setup(_button):
        # Setup rebuilds the initramfs and can take minutes: run it off the
        # GTK thread, with the buttons disabled until it ends. No timeout on
        # the root helper.
        setup_button.set_sensitive(False)
        hibernate_button.set_sensitive(False)
        hibernation_label.set_text('Setting up hibernation...')

        def worker():
            result = run(['pkexec', tool('spaced-hibernation-setup')],
                         capture_output=True, text=True)
            GLib.idle_add(finish_setup, result)

        threading.Thread(target=worker, daemon=True).start()

    def finish_setup(result):
        setup_button.set_sensitive(True)
        hibernate_button.set_sensitive(True)
        if result.returncode != 0:
            hibernation_label.set_text(command_error(result))
            return False
        refresh()
        hibernation_label.set_text('Hibernation is set up: restart to apply it.')
        return False

    limit_on.connect('clicked', on_limit_on)
    limit_off.connect('clicked', on_limit_off)
    hibernate_button.connect('clicked', on_hibernate)
    setup_button.connect('clicked', on_setup)
    refresh_critical(plan, status)
    critical_check.connect('toggled', on_critical)

    widgets = {'window': window, 'battery_label': battery_label,
               'limit_label': limit_label, 'limit_entry': limit_entry,
               'limit_on': limit_on, 'limit_off': limit_off,
               'hibernation_label': hibernation_label,
               'hibernate_button': hibernate_button,
               'setup_button': setup_button,
               'critical_check': critical_check}
    return window, widgets


def main():
    status = run_capture([tool('spaced-battery-status')])
    explain = run_capture([tool('spaced-hibernation-setup'), '--explain'])
    window, _widgets = build_window(status, explain, power=power_settings())
    window.connect('destroy', Gtk.main_quit)
    window.show_all()
    Gtk.main()
    return 0


def run_capture(argv):
    result = subprocess.run(argv, capture_output=True, text=True, timeout=30)
    return result.stdout if result.returncode == 0 else ''


if __name__ == '__main__':
    sys.exit(main())