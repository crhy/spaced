#!/usr/bin/env python3
"""Issue #494: the shipped Spaced Update window must never grow past the
monitor workarea, and its action buttons must stay inside the window.  This
probe runs the REAL overlay App under the current Xvfb server
(tests/test_window_fits.py picks the screen geometry and GDK_SCALE), measures
the window allocation against the monitor workarea, and checks where the
primary buttons of both tabs land via translate_coordinates.

Bare Xvfb has no panel, so the workarea equals the full screen; on a real
desktop it only shrinks, which makes these checks stricter.  The window is
capped by a workarea-derived size hint, so the numbers depend on the theme's
client-side decoration height, never on a hardcoded screen size.

Prints one PROBE line per check and PROBE_ALL_OK when all pass; exit 0 only
then.  tests/test_window_fits.py runs it under xvfb-run."""
import importlib.util
import sys
from pathlib import Path

sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "overlays" / "usr" / "lib" / "spaced-linux" / "spaced-update.py"
SPEC = importlib.util.spec_from_file_location("spaced_update", SOURCE)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)

GLib = MODULE.GLib
Gtk = MODULE.Gtk

failures = []


def check(ok, line):
    if ok:
        print("PROBE ok " + line)
    else:
        print("PROBE FAIL " + line)
        failures.append(line)


def button_inside_window(app, button):
    pos = button.translate_coordinates(app, 0, 0)
    alloc = button.get_allocation()
    window = app.get_allocation()
    inside = pos is not None and (
        pos[0] >= 0
        and pos[1] >= 0
        and pos[0] + alloc.width <= window.width
        and pos[1] + alloc.height <= window.height
    )
    return inside, pos


def main():
    app = MODULE.App()
    app.show_all()
    workarea = MODULE.workarea_size()

    def measure(phase):
        window = app.get_allocation()
        if phase == "updates":
            check(
                workarea is not None
                and window.width <= workarea[0]
                and window.height <= workarea[1],
                f"window {window.width}x{window.height} fits workarea "
                f"{workarea[0]}x{workarea[1]}",
            )
            buttons = [("check", app.checkbtn), ("install", app.runbtn)]
        else:
            buttons = [("check", app.os_tab.checkbtn), ("install", app.os_tab.updatebtn)]
        for name, button in buttons:
            inside, pos = button_inside_window(app, button)
            check(inside, f"{phase} tab {name} button inside the window at {pos}")

    def report():
        measure("updates")
        app.tabs.set_visible_child_name("os")
        GLib.timeout_add(200, report_os)
        return False

    def report_os():
        measure("os")
        if not failures:
            print("PROBE_ALL_OK")
        Gtk.main_quit()
        return False

    GLib.timeout_add(300, report)
    Gtk.main()
    sys.exit(0 if not failures else 1)


if __name__ == "__main__":
    main()