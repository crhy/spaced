#!/usr/bin/python3
"""In-process launcher for scripts/screen-fit-gate.sh (task rel3).

Builds each Spaced GTK app window the same way its __main__ does, pumps the
main loop until the window is mapped and stable, introspects its buttons
through GTK, and prints one PROBE_JSON= line with the geometry the gate
asserts on. Zenity apps are launched as subprocesses by the gate instead.

Usage: screen-fit-probe.py <app-id> [extra argv for the app]
"""
import importlib.util
import json
import os
import sys
import time
from importlib.machinery import SourceFileLoader
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LIB = ROOT / 'overlays/usr/lib/spaced-linux'
sys.path.insert(0, str(LIB))

import gi  # noqa: E402

gi.require_version('Gtk', '3.0')
gi.require_version('Gdk', '3.0')
from gi.repository import GLib, Gtk  # noqa: E402


def load(name, path):
    # Some shipped apps have no .py suffix; use an explicit source loader.
    loader = SourceFileLoader(name, str(path))
    spec = importlib.util.spec_from_loader(name, loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


def collect(win):
    """Every button of the window: allocation relative to the window, plus
    whether it sits in the (client-side) titlebar and whether it lives inside
    a scrolled area (scrolled content may sit below the window fold by design)."""
    out = []

    def walk(widget, in_headerbar, scrolled):
        try:
            children = widget.get_children()
        except AttributeError:
            children = []
        for child in children:
            hb = in_headerbar or isinstance(child, Gtk.HeaderBar)
            sc = scrolled or isinstance(child, (Gtk.ScrolledWindow, Gtk.Viewport))
            if isinstance(child, Gtk.Button):
                alloc = child.get_allocation()
                label = ''
                try:
                    label = child.get_label() or ''
                except Exception:
                    pass
                out.append({
                    'label': label,
                    'x': alloc.x, 'y': alloc.y,
                    'w': alloc.width, 'h': alloc.height,
                    'visible': bool(child.get_visible() and child.get_mapped()),
                    'in_headerbar': bool(hb),
                    'scrolled': bool(sc),
                })
            walk(child, hb, sc)

    walk(win, False, False)
    return out


def introspect(win):
    w, h = win.get_size()
    x, y = win.get_position()
    titlebar = win.get_titlebar()
    csd = titlebar is not None
    hb_h = None
    if csd:
        hb_h = titlebar.get_allocation().height
        # Button allocations are relative to the whole client window, whose
        # height includes the client-side titlebar; get_size() does not.
        h += hb_h
    buttons = collect(win)
    tb_buttons = [b for b in buttons if b['in_headerbar'] and b['visible']]
    tb_h = max((b['h'] for b in tb_buttons), default=0)
    if csd and not tb_h and hb_h:
        # A close-button-only headerbar exposes no child buttons; the close
        # button fills the headerbar, so its height is the titlebar button
        # height the gate scales (#493/#478).
        tb_h = hb_h
    return {
        'title': win.get_title(),
        'csd': csd,
        'headerbar_h': hb_h,
        'titlebar_button_h': tb_h,
        'win': {'x': x, 'y': y, 'w': w, 'h': h},
        'buttons': buttons,
    }


class Pump:
    """Stands in for Gtk.main: pumps events until the main window is mapped
    and its size has held steady, then introspects and quits."""

    def __init__(self, timeout):
        self.timeout = timeout
        self.report = None

    def __call__(self):
        deadline = time.monotonic() + self.timeout
        win = None
        last_key = None
        stable = 0
        while time.monotonic() < deadline:
            while Gtk.events_pending():
                Gtk.main_iteration_do(False)
            cands = [w for w in Gtk.Window.list_toplevels()
                     if w.get_mapped() and w.get_visible()]
            if cands:
                win = max(cands, key=lambda w: w.get_size()[0] * w.get_size()[1])
                if getattr(win, 'busy', False):
                    stable = 0
                    last_key = None
                else:
                    size = win.get_size()
                    key = (size[0], size[1])
                    if key == last_key:
                        stable += 1
                    else:
                        stable = 0
                        last_key = key
                    if stable >= 10:
                        break
            time.sleep(0.05)
        if win is None:
            self.report = {'error': 'no mapped window came up'}
        else:
            self.report = introspect(win)
        print('PROBE_JSON=' + json.dumps(self.report))
        sys.stdout.flush()
        # Keep the window mapped while the gate measures it with X tools.
        hold = time.monotonic() + float(os.environ.get('SCREEN_FIT_PROBE_HOLD', '15'))
        while time.monotonic() < hold:
            while Gtk.events_pending():
                Gtk.main_iteration_do(False)
            time.sleep(0.05)
        Gtk.main_quit()


def build(app_id, argv):
    if app_id == 'spaced-update':
        mod = load('spaced_update', LIB / 'spaced-update.py')
        win = mod.App()
        win.show_all()
        win.os_tab.progress.hide()
        Gtk.main()
    elif app_id == 'spaced-gpu-manager':
        mod = load('spaced_gpu_manager', LIB / 'spaced-gpu-manager.py')
        win = mod.Manager(True, mod.Backend(None))
        win.show_all()
        Gtk.main()
    elif app_id == 'spaced-sound-manager':
        mod = load('spaced_sound_manager', LIB / 'spaced-sound-manager.py')
        sys.argv = ['spaced-sound-manager', '--preview', '--fake']
        mod.main()
    elif app_id == 'spaced-battery-settings':
        mod = load('spaced_battery_settings', LIB / 'spaced-battery-settings.py')
        win, _widgets = mod.build_window(
            'Battery: BAT0\nBattery capacity: 80%\nBattery health: 91%\nBattery status: Discharging\n'
            'Charge thresholds: available\nCharge limit end: 80\nCharge limit active: yes\n',
            'Resume: missing\nSwap fit: yes\n')
        win.show_all()
        Gtk.main()
    elif app_id == 'spaced-system-info':
        mod = load('spaced_system_info', ROOT / 'overlays/usr/local/bin/spaced-system-info')
        win = mod.SystemInfo(details=False)
        win.connect('destroy', Gtk.main_quit)
        win.show_all()
        Gtk.main()
    elif app_id == 'spaced-workspaces-settings':
        mod = load('spaced_workspaces_settings',
                   ROOT / 'packages/spaced-themer/usr/local/bin/spaced-workspaces-settings')
        mod.main()
    elif app_id == 'spaced-nvidia-installer':
        mod = load('spaced_nvidia_installer', LIB / 'spaced-nvidia-installer.py')
        win = mod.Installer()
        win.show_all()
        Gtk.main()
    elif app_id == 'spaced-wallpaper-dialog':
        mod = load('spaced_wallpaper_dialog', LIB / 'spaced-wallpaper-dialog')
        image = str(ROOT / 'overlays/usr/share/backgrounds/spaced/sun.jpg')

        orig_run = Gtk.Dialog.run

        def patched_run(dialog):
            GLib.timeout_add(1200, lambda: (
                print('PROBE_JSON=' + json.dumps(introspect(dialog))),
                sys.stdout.flush(),
                dialog.response(Gtk.ResponseType.CANCEL), False)[-1])
            rc = orig_run(dialog)
            # Keep the dialog mapped while the gate measures it.
            time.sleep(float(os.environ.get('SCREEN_FIT_PROBE_HOLD', '15')))
            return rc

        Gtk.Dialog.run = patched_run
        raise SystemExit(mod.main(['spaced-wallpaper-dialog', image]))
    else:
        raise SystemExit(f'unknown app {app_id}')


if __name__ == '__main__':
    app_id = sys.argv[1]
    Gtk.main = Pump(float(os.environ.get('SCREEN_FIT_PROBE_TIMEOUT', '30')))
    build(app_id, sys.argv[2:])