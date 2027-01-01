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
        for number in range(40):
            app.listbox.add(MODULE.UpdateRow(
                {"kind": "apt", "name": f"package-{number}", "cur": "1", "new": "2"}, lambda *_: None))
        app.listbox.show_all()
        app.back_button.show()
        app.content_stack.set_visible_child_name("list")
        GLib.timeout_add(500, report_list)
        return False

    def scrollers_around(widget):
        found = []
        while widget is not None:
            if isinstance(widget, Gtk.ScrolledWindow):
                found.append(widget)
            widget = widget.get_parent()
        return found

    def scroll_bars(widget):
        """The scroll bars a page actually paints, its own and any nested."""
        found = []
        pending = [widget]
        while pending:
            node = pending.pop()
            if isinstance(node, Gtk.ScrolledWindow):
                bar = node.get_vscrollbar()
                if node.get_mapped() and bar.get_mapped():
                    found.append(node)
            if hasattr(node, "get_children"):
                pending.extend(node.get_children())
        return found

    def report_list():
        # Issue #682: a long package list scrolls by itself, never the page.
        around = scrollers_around(app.listbox)
        check(len(around) == 1, f"{len(around)} scroll area around the package list")
        adjustment = around[0].get_vadjustment()
        check(adjustment.get_upper() > adjustment.get_page_size(), "the package list scrolls")
        check(adjustment.get_page_size() >= 60,
              f"{adjustment.get_page_size():.0f} px of the package list visible")
        bars = scroll_bars(app)
        check(len(bars) == 1, f"{len(bars)} scroll bars on the updates page")
        measure("updates")
        app.content_stack.set_visible_child_name("progress")
        GLib.timeout_add(800, report_progress)
        return False

    def report_progress():
        # Issue #682: the installing page shows its log in one scroll area too.
        bars = scroll_bars(app)
        check(len(bars) == 1, f"{len(bars)} scroll bars on the progress page")
        adjustment = bars[0].get_vadjustment()
        adjustment.set_value(adjustment.get_upper() - adjustment.get_page_size())
        GLib.timeout_add(300, report_progress_end)
        return False

    def report_progress_end():
        # The page is the one scroll area, so its last button is reached by
        # scrolling it (issue #494 keeps the action row of the page visible).
        inside, pos = button_inside_window(app, app.back_button)
        check(inside, f"progress tab back button inside the window at {pos}")
        measure("updates")
        app.tabs.set_visible_child_name("os")
        app.os_tab.details.set_expanded(True)
        for number in range(30):
            app.os_tab.details.append(
                f"libqt6networks 6.11.2+dfsg-10 -> 6.11.2+dfsg-10+b1 ({number})")
        GLib.timeout_add(800, report_os)
        return False

    def report_os():
        measure("os")
        # Issue #682: the release page scrolls its log, never the page around it.
        bars = scroll_bars(app.os_tab)
        check(len(bars) == 1, f"{len(bars)} scroll bars on the OS release page")
        around = scrollers_around(app.os_tab.details.view)
        check(len(around) == 1, f"{len(around)} scroll area around the release log")
        adjustment = around[0].get_vadjustment()
        check(adjustment.get_upper() > adjustment.get_page_size(),
              "the release log scrolls")
        if not failures:
            print("PROBE_ALL_OK")
        Gtk.main_quit()
        return False

    GLib.timeout_add(300, report)
    Gtk.main()
    sys.exit(0 if not failures else 1)


if __name__ == "__main__":
    main()