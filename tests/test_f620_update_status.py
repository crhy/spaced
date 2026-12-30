"""f620: Spaced Update waits for its root helpers and always shows what it is doing.

No root and no display are needed, and the file never skips: the AST facts read
the source, and the run_capture wait and the elapsed formatter are exercised
from the source's own functions via exec'd AST nodes (the pattern
tests/test_update_reboot_notice.py uses), so the tests stay meaningful even
where PyGObject/GTK is unavailable.

f620b adds the desktop-notification tests. The fake-bus tests exec the
source's own notify_desktop with recording stand-ins and never skip. The
real-bus test runs under dbus-run-session (as the gate does) against a fake
org.freedesktop.Notifications service; it skips only when there is no session
bus or a real daemon already owns the name, so a plain suite run on a desktop
never posts to the real notification daemon.
"""
import ast
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.dont_write_bytecode = True
SOURCE = ROOT / "overlays/usr/lib/spaced-linux/spaced-update.py"
DESKTOP_FILE = ROOT / "overlays/usr/share/applications/spaced-update.desktop"

FAKE_PKEXEC = """#!/bin/bash
sleep 3
printf 'REMOVE libfoo1 1.2.3\\nAUTOCLEAN_BYTES 4096\\n'
"""

STAGE_TITLES = (
    "Waiting for your password",
    "Refreshing package lists",
    "Checking Flatpak apps",
    "Working out what can be cleaned up",
    "Installing updates",
    "Done",
    "Failed: ",
)

APP_WORKERS = (
    "_check_worker",
    "_cleanup_plan_worker",
    "_install_worker",
    "_os_update_worker",
)


def parse_source():
    return ast.parse(SOURCE.read_text())


def app_methods(tree):
    """The function defs of the App class, by name."""
    app = next(node for node in tree.body
               if isinstance(node, ast.ClassDef) and node.name == "App")
    return {node.name: node for node in app.body
            if isinstance(node, ast.FunctionDef)}


def load_functions(*names):
    """Exec the named top-level functions from the source in a stdlib namespace."""
    tree = parse_source()
    nodes = [node for node in tree.body
             if isinstance(node, ast.FunctionDef) and node.name in names]
    missing = set(names) - {node.name for node in nodes}
    if missing:
        raise AssertionError(f"missing functions in the source: {sorted(missing)}")
    namespace = {"os": os, "subprocess": subprocess, "time": time}
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(SOURCE), "exec"),
         namespace)
    return namespace


class NoTimeoutOnRootHelpersTests(unittest.TestCase):
    def test_all_pkexec_run_capture_calls_pass_no_finite_timeout(self):
        tree = parse_source()
        found = 0
        for node in ast.walk(tree):
            if not (isinstance(node, ast.Call)
                    and isinstance(node.func, ast.Name)
                    and node.func.id == "run_capture"):
                continue
            command = node.args[0] if node.args else None
            if not (isinstance(command, ast.List)
                    and any(isinstance(elt, ast.Constant) and elt.value == "pkexec"
                            for elt in command.elts)):
                continue
            found += 1
            timeouts = [kw for kw in node.keywords if kw.arg == "timeout"]
            self.assertEqual(len(timeouts), 1,
                             "a pkexec run_capture call must state its timeout")
            self.assertIsNone(timeouts[0].value.value,
                              "the GUI must never time out a root helper")
        self.assertEqual(found, 5,
                         "expected refresh, cleanup-plan, restore-source, sharing and "
                         "daily-check (#666) pkexec calls")

    def test_nothing_is_ever_killed(self):
        tree = parse_source()
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            if isinstance(func, ast.Attribute):
                self.assertNotIn(
                    func.attr, {"kill", "killpg"},
                    f"line {node.lineno}: a root helper is never killed")
            elif isinstance(func, ast.Name):
                self.assertNotIn(
                    func.id, {"kill", "killpg"},
                    f"line {node.lineno}: a root helper is never killed")


class VisibleStageTests(unittest.TestCase):
    def test_every_stage_title_appears_in_the_source(self):
        source = SOURCE.read_text()
        for title in STAGE_TITLES:
            self.assertIn(title, source)

    def test_every_worker_announces_its_stage_before_its_first_command(self):
        methods = app_methods(parse_source())
        for name in APP_WORKERS:
            with self.subTest(worker=name):
                func = methods[name]
                stages = [node.lineno for node in ast.walk(func)
                          if isinstance(node, ast.Call)
                          and isinstance(node.func, ast.Name)
                          and node.func.id == "stage"]
                commands = [node.lineno for node in ast.walk(func)
                            if isinstance(node, ast.Call) and (
                                (isinstance(node.func, ast.Name)
                                 and node.func.id in ("run_capture", "run_cmd"))
                                or (isinstance(node.func, ast.Attribute)
                                    and node.func.attr in ("run_capture", "run_cmd")))]
                self.assertTrue(stages, f"{name} must call the stage helper")
                self.assertTrue(commands, f"{name} must run a command")
                self.assertLess(
                    min(stages), min(commands),
                    f"{name} must announce its stage before its first command")


class SlowPkexecIsWaitedForTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        fakebin = Path(self.temp.name) / "bin"
        fakebin.mkdir()
        pkexec = fakebin / "pkexec"
        pkexec.write_text(FAKE_PKEXEC)
        pkexec.chmod(0o755)
        self.original_path = os.environ.get("PATH")
        self.original_flatpak = os.environ.pop("FLATPAK_ID", None)
        os.environ["PATH"] = str(fakebin) + os.pathsep + (self.original_path or "")

    def tearDown(self):
        if self.original_path is None:
            os.environ.pop("PATH", None)
        else:
            os.environ["PATH"] = self.original_path
        if self.original_flatpak is not None:
            os.environ["FLATPAK_ID"] = self.original_flatpak

    def test_a_slow_pkexec_helper_is_awaited_and_its_output_returned(self):
        namespace = load_functions("run_capture", "host")
        started = time.monotonic()
        output = namespace["run_capture"](
            ["pkexec", "/usr/lib/spaced-linux/spaced-update-helper", "cleanup-plan"],
            timeout=None,
        )
        waited = time.monotonic() - started
        self.assertIn("REMOVE libfoo1", output)
        self.assertIn("AUTOCLEAN_BYTES 4096", output)
        self.assertGreaterEqual(
            waited, 3.0, "run_capture must wait for the root helper to finish")


class ElapsedFormatTests(unittest.TestCase):
    def test_elapsed_seconds_read_as_minutes_and_seconds(self):
        namespace = load_functions("format_elapsed")
        self.assertEqual(namespace["format_elapsed"](75), "1:15")
        self.assertEqual(namespace["format_elapsed"](0), "0:00")
        self.assertEqual(namespace["format_elapsed"](5), "0:05")
        self.assertEqual(namespace["format_elapsed"](3600), "60:00")


# f620b: the notification must go over D-Bus, because Spaced Update never
# creates a Gtk.Application and notify-send is not installed on Spaced.

FAKE_NOTIFY_DAEMON = r'''
import json
import sys

import dbus
import dbus.mainloop.glib
import dbus.service
from gi.repository import GLib

dbus.mainloop.glib.DBusGMainLoop(set_as_default=True)


class Notifications(dbus.service.Object):
    def __init__(self, bus_name, object_path, record):
        super().__init__(bus_name, object_path)
        self.record = record

    @dbus.service.method(
        "org.freedesktop.Notifications",
        in_signature="susssasa{sv}i",
        out_signature="s",
    )
    def Notify(self, app_name, replaces_id, app_icon, summary, body,
               actions, hints, expire_timeout):
        with open(self.record, "w") as handle:
            json.dump({"app_name": app_name, "app_icon": app_icon,
                       "summary": summary, "body": body}, handle)
        return "/org/freedesktop/Notifications/1"


def main():
    record = sys.argv[1]
    bus = dbus.SessionBus()
    bus_name = dbus.service.BusName("org.freedesktop.Notifications", bus)
    Notifications(bus_name, "/org/freedesktop/Notifications", record)
    GLib.MainLoop().run()


if __name__ == "__main__":
    main()
'''


def desktop_icon():
    """The Icon= value spaced-update.desktop advertises."""
    for line in DESKTOP_FILE.read_text().splitlines():
        if line.startswith("Icon="):
            return line[len("Icon="):].strip()
    raise AssertionError("spaced-update.desktop has no Icon= line")


NOTIFY_FUNCTIONS = ("notify_desktop", "_note_channel_lost")
NOTIFY_CONSTANTS = ("NOTIFY_APP_NAME", "NOTIFY_ICON", "_notification_channel_lost")


def load_notify(gio, glib):
    """Exec the source's notify_desktop and its helpers with stand-in Gio/GLib."""
    tree = parse_source()
    functions, constants, nodes = set(), set(), []
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name in NOTIFY_FUNCTIONS:
            functions.add(node.name)
            nodes.append(node)
        elif isinstance(node, ast.Assign) and any(
                isinstance(target, ast.Name) and target.id in NOTIFY_CONSTANTS
                for target in node.targets):
            constants.update(target.id for target in node.targets
                             if isinstance(target, ast.Name))
            nodes.append(node)
    missing = (set(NOTIFY_FUNCTIONS) | set(NOTIFY_CONSTANTS)) - functions - constants
    if missing:
        raise AssertionError(f"missing notify pieces in the source: {sorted(missing)}")
    namespace = {"os": os, "subprocess": subprocess, "time": time,
                 "Gio": gio, "GLib": glib}
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(SOURCE), "exec"),
          namespace)
    return namespace


class _RecordingBus:
    """Records every call_sync; optionally raises like a lost bus."""

    def __init__(self, error=None):
        self.calls = []
        self.error = error

    def call_sync(self, *args):
        self.calls.append(args)
        if self.error is not None:
            raise self.error


class _FakeGio:
    BusType = type("BusType", (), {"SESSION": "session"})
    DBusCallFlags = type("DBusCallFlags", (), {"NONE": 0})

    def __init__(self, bus=None, error=None):
        self.bus = bus
        self.error = error

    def bus_get_sync(self, bus_type, cancellable=None):
        if self.error is not None:
            raise self.error
        return self.bus


class _FakeGLib:
    class Variant:
        def __init__(self, signature, values):
            self.signature = signature
            self.values = values


class InactiveApp:
    """A window the user is not looking at: notifications are wanted."""

    def __init__(self):
        self.logged = []

    def is_active(self):
        return False

    def logline(self, text):
        self.logged.append(text)


class ActiveApp:
    def is_active(self):
        return True


class BrokenLogApp(InactiveApp):
    def logline(self, text):
        raise RuntimeError("the log itself is broken")


class NotifyOverDBusTests(unittest.TestCase):
    def test_one_notify_call_goes_to_the_session_bus_when_inactive(self):
        bus = _RecordingBus()
        namespace = load_notify(_FakeGio(bus), _FakeGLib)
        app = InactiveApp()
        namespace["notify_desktop"](app, "Done", "All set.")
        self.assertEqual(len(bus.calls), 1, "one notification per operation")
        destination, path, interface, method, parameters = bus.calls[0][:5]
        self.assertEqual(destination, "org.freedesktop.Notifications")
        self.assertEqual(path, "/org/freedesktop/Notifications")
        self.assertEqual(interface, "org.freedesktop.Notifications")
        self.assertEqual(method, "Notify")
        self.assertEqual(parameters.signature, "(susssasa{sv}i)")
        app_name, replaces_id, icon, title, body, actions, hints, expire = \
            parameters.values
        self.assertEqual(app_name, "Spaced Update")
        self.assertEqual(replaces_id, 0)
        self.assertEqual(icon, desktop_icon())
        self.assertEqual(title, "Done")
        self.assertEqual(body, "All set.")
        self.assertEqual(actions, [])
        self.assertEqual(hints, {})
        self.assertEqual(expire, -1)
        self.assertEqual(app.logged, [])

    def test_no_call_when_the_window_is_active(self):
        bus = _RecordingBus()
        namespace = load_notify(_FakeGio(bus), _FakeGLib)
        namespace["notify_desktop"](ActiveApp(), "Done", "All set.")
        self.assertEqual(bus.calls, [])

    def test_a_bare_double_without_a_window_sends_nothing(self):
        bus = _RecordingBus()
        namespace = load_notify(_FakeGio(bus), _FakeGLib)
        namespace["notify_desktop"](object(), "Done", "All set.")
        self.assertEqual(bus.calls, [])

    def test_the_icon_is_the_desktop_file_icon(self):
        namespace = load_notify(_FakeGio(_RecordingBus()), _FakeGLib)
        self.assertEqual(namespace["NOTIFY_ICON"], desktop_icon())
        self.assertEqual(namespace["NOTIFY_APP_NAME"], "Spaced Update")

    def test_a_raising_bus_does_not_raise_out_and_logs_once(self):
        bus = _RecordingBus(error=RuntimeError("the bus is gone"))
        namespace = load_notify(_FakeGio(bus), _FakeGLib)
        app = InactiveApp()
        namespace["notify_desktop"](app, "Done", "All set.")
        namespace["notify_desktop"](app, "Done", "Again.")
        self.assertEqual(len(app.logged), 1, "a lost channel is logged once")
        self.assertIn("notification", app.logged[0])

    def test_a_failing_bus_connection_does_not_raise_out(self):
        namespace = load_notify(
            _FakeGio(error=RuntimeError("no session bus")), _FakeGLib)
        app = InactiveApp()
        namespace["notify_desktop"](app, "Done", "All set.")
        self.assertEqual(len(app.logged), 1)

    def test_a_raising_logline_does_not_raise_out(self):
        bus = _RecordingBus(error=RuntimeError("the bus is gone"))
        namespace = load_notify(_FakeGio(bus), _FakeGLib)
        namespace["notify_desktop"](BrokenLogApp(), "Done", "All set.")


def _notification_name_state():
    """'free', 'owned' or 'nobus' for org.freedesktop.Notifications."""
    try:
        from gi.repository import Gio, GLib
    except Exception:
        return "nobus"
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        reply = bus.call_sync(
            "org.freedesktop.DBus", "/org/freedesktop/DBus",
            "org.freedesktop.DBus", "GetNameOwner",
            GLib.Variant("(s)", ("org.freedesktop.Notifications",)),
            None, Gio.DBusCallFlags.NONE, 2000, None)
    except GLib.Error as error:
        # 3 is org.freedesktop.DBus.Error.NameHasNoOwner: the name is free.
        return "free" if error.code == 3 else "nobus"
    except Exception:
        return "nobus"
    return "owned" if reply.unpack()[0] else "free"


class NotifyOverRealBusTests(unittest.TestCase):
    """The call must reach a real org.freedesktop.Notifications service.

    The gate runs this module under dbus-run-session, so a private bus with
    the name unowned is available and the fake daemon below can own it. Any
    other place skips instead of posting to a real desktop.
    """

    def setUp(self):
        state = _notification_name_state()
        if state == "owned":
            raise unittest.SkipTest(
                "a real notification daemon owns the name; the fake-service "
                "check needs a private bus (dbus-run-session)")
        if state == "nobus":
            raise unittest.SkipTest("no session bus available")
        try:
            import dbus  # noqa: F401
        except ImportError:
            raise unittest.SkipTest("dbus-python is not installed")

    def test_the_call_reaches_a_real_notification_service(self):
        from gi.repository import Gio, GLib
        with tempfile.TemporaryDirectory() as tmp:
            record = Path(tmp) / "record.json"
            daemon = subprocess.Popen(
                [sys.executable, "-c", FAKE_NOTIFY_DAEMON, str(record)],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE)

            def stop():
                if daemon.poll() is None:
                    daemon.terminate()
                daemon.wait(timeout=10)
                for pipe in (daemon.stdout, daemon.stderr):
                    if pipe is not None:
                        pipe.close()

            self.addCleanup(stop)
            deadline = time.monotonic() + 5
            owned = False
            while time.monotonic() < deadline:
                if daemon.poll() is not None:
                    self.fail("the fake daemon exited: "
                              + daemon.stderr.read().decode(errors="replace"))
                if _notification_name_state() == "owned":
                    owned = True
                    break
                time.sleep(0.05)
            self.assertTrue(
                owned, "the fake daemon never owned org.freedesktop.Notifications")

            app = InactiveApp()
            namespace = load_notify(Gio, GLib)
            namespace["notify_desktop"](app, "Done", "the real bus check")
            deadline = time.monotonic() + 5
            while not record.exists() and time.monotonic() < deadline:
                time.sleep(0.05)
            self.assertTrue(record.exists(), "Notify never reached the service")
            data = json.loads(record.read_text())
            self.assertEqual(data["app_name"], "Spaced Update")
            self.assertEqual(data["app_icon"], desktop_icon())
            self.assertEqual(data["summary"], "Done")
            self.assertEqual(data["body"], "the real bus check")
            self.assertEqual(app.logged, [])


if __name__ == "__main__":
    unittest.main()