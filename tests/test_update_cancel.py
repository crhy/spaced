"""a01 row 3: Spaced Update could wait forever with no Cancel button.

The refresh and flatpak loops waited with no deadline while the window
refused to close, so a pkexec prompt nobody answers or a hung remote left a
window with every button disabled that only a process kill could end. The
fix: every child a busy run starts is tracked, a Cancel button terminates it
by the PID the GUI started (never by name - f620), and an idle watchdog does
the same when a stage goes silent for IDLE_STOP_SECONDS. A root-owned helper
(pkexec has execv'd by then) refuses the signal and keeps running, exactly
as f620 requires.

No root and no display are needed: the AST facts read the source, and the
cancellation is exercised from the source's own functions and classes via
exec'd AST nodes (the pattern tests/test_f620_update_status.py uses), with a
fake pkexec on PATH that really sleeps. The tests stay meaningful even where
PyGObject/GTK is unavailable.
"""
import ast
import os
import re
import signal
import subprocess
import sys
import tempfile
import threading
import time
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.dont_write_bytecode = True
SOURCE = ROOT / "overlays/usr/lib/spaced-linux/spaced-update.py"

# The fakes exec() their sleep, so the process the GUI started is the process
# that takes the signal. A shell helper waiting on a child of its own defers the
# stop until that child finishes; the UI then reports the stop as pending.
HUNG_PKEXEC = """#!/bin/bash
# Stands in for a pkexec wait nobody answers: alive until it is signalled.
exec sleep 60
"""

NEEDED_PIECES = (
    "run_capture", "host", "OperationStop", "UpdateCancelled",
    "CANCELLED_OPERATION", "cancelled_operation_error",
    "run_tracked", "IDLE_STOP_SECONDS", "format_elapsed",
    "SLOW_STAGE_NOTICE",
)


def parse_source():
    return ast.parse(SOURCE.read_text())


def load_pieces(*names):
    """Exec the named top-level functions, classes and constants from the
    source in a stdlib-only namespace, so a piece that secretly needs
    PyGObject or another module-level name fails loudly here."""
    tree = parse_source()
    nodes, found = [], set()
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.ClassDef)) and node.name in names:
            nodes.append(node)
            found.add(node.name)
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id in names:
                    nodes.append(node)
                    found.add(target.id)
    missing = set(names) - found
    if missing:
        raise AssertionError(f"missing pieces in the source: {sorted(missing)}")
    namespace = {"os": os, "subprocess": subprocess, "time": time, "re": re}
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(SOURCE), "exec"),
         namespace)
    return namespace


def load_app_method(name, extra):
    """Exec one App method with the given extra globals; the caller supplies
    the fake self at call time."""
    tree = parse_source()
    app = next(node for node in tree.body
               if isinstance(node, ast.ClassDef) and node.name == "App")
    func = next(node for node in app.body
                if isinstance(node, ast.FunctionDef) and node.name == name)
    namespace = {"time": time, **extra}
    exec(compile(ast.Module(body=[func], type_ignores=[]), str(SOURCE), "exec"),
         namespace)
    return namespace[name]


class _FakeProc:
    """Stand-in for subprocess.Popen as far as OperationStop is concerned."""

    def __init__(self, effect=None):
        self.calls = []
        self.effect = effect

    def terminate(self):
        self.calls.append("terminate")
        if self.effect is not None:
            raise self.effect


class CancelButtonWiringTests(unittest.TestCase):
    """The GUI facts a01 row 3 needs, read straight from the source."""

    def setUp(self):
        self.source = SOURCE.read_text()

    def test_a_cancel_button_exists_and_is_wired_to_the_cancel_handler(self):
        self.assertIn("self.cancelbtn", self.source)
        self.assertRegex(self.source, r'clicked",\s*self\._cancel_operation')

    def test_the_cancel_button_follows_the_busy_flag(self):
        start = self.source.index("def _set_busy(")
        end = self.source.index("\n    def ", start + 1)
        block = self.source[start:end]
        self.assertIn("self.cancelbtn.show()", block)
        self.assertIn("self.cancelbtn.hide()", block)

    def test_an_idle_watchdog_constant_gates_the_backstop(self):
        self.assertRegex(self.source, r"IDLE_STOP_SECONDS\s*=\s*\d+")

    def test_the_cancel_path_terminates_and_never_kills(self):
        # f620 already forbids kill/killpg anywhere; the cancel path must
        # terminate the child by the PID the GUI started.
        self.assertIn(".terminate()", self.source)


class OperationStopTests(unittest.TestCase):
    """The cancel state object the Cancel button and the workers share."""

    def setUp(self):
        self.ns = load_pieces("OperationStop")

    def _stop(self, process):
        state = self.ns["OperationStop"]()
        state.track(process)
        return state, state.stop()

    def test_stop_terminates_the_tracked_child(self):
        proc = _FakeProc()
        state, note = self._stop(proc)
        self.assertEqual(note, "stopped")
        self.assertEqual(proc.calls, ["terminate"])
        self.assertTrue(state.is_set())

    def test_a_root_owned_child_refuses_the_signal_and_keeps_running(self):
        # pkexec has execv'd by then (f620): the wait continues, no orphan.
        proc = _FakeProc(effect=PermissionError(1, "Operation not permitted"))
        state, note = self._stop(proc)
        self.assertEqual(note, "running-as-root")
        self.assertTrue(state.is_set())

    def test_a_child_that_already_exited_is_idle(self):
        proc = _FakeProc(effect=ProcessLookupError)
        _state, note = self._stop(proc)
        self.assertEqual(note, "idle")

    def test_stop_without_a_child_only_records_the_request(self):
        state = self.ns["OperationStop"]()
        self.assertEqual(state.stop(), "idle")
        self.assertTrue(state.is_set())

    def test_reset_forgets_the_previous_run(self):
        state = self.ns["OperationStop"]()
        state.track(_FakeProc())
        state.stop()
        state.reset()
        self.assertFalse(state.is_set())
        self.assertIsNone(state.process)


class _CancelTestBase(unittest.TestCase):
    """PATH with a fake bin dir, plus a SIGKILL backstop for every child a
    test tracked, so a failing assertion can never leave a sleeper behind
    (the hermetic runner fails the gate on leaked processes)."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.fakebin = Path(self.temp.name) / "bin"
        self.fakebin.mkdir()
        self.original_path = os.environ.get("PATH")
        self.original_flatpak = os.environ.pop("FLATPAK_ID", None)
        os.environ["PATH"] = str(self.fakebin) + os.pathsep + (self.original_path or "")
        self.pids = []

    def tearDown(self):
        for pid in self.pids:
            try:
                os.kill(pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass
        if self.original_path is None:
            os.environ.pop("PATH", None)
        else:
            os.environ["PATH"] = self.original_path
        if self.original_flatpak is not None:
            os.environ["FLATPAK_ID"] = self.original_flatpak

    def fake_command(self, name, body):
        script = self.fakebin / name
        script.write_text(body)
        script.chmod(0o755)

    def wait_for_child(self, state, thread):
        deadline = time.monotonic() + 10
        while state.process is None and thread.is_alive() and time.monotonic() < deadline:
            time.sleep(0.02)
        if state.process is not None:
            self.pids.append(state.process.pid)


class HungPkexecIsCancelledTests(_CancelTestBase):
    """run_capture() with a cancel state really stops a hung pkexec wait."""

    def test_cancel_stops_a_pkexec_wait_that_would_otherwise_run_forever(self):
        self.fake_command("pkexec", HUNG_PKEXEC)
        ns = load_pieces(*NEEDED_PIECES)
        state = ns["OperationStop"]()
        result = {}

        def run():
            try:
                ns["run_capture"](
                    ["pkexec", "/usr/lib/spaced-linux/spaced-update-helper"],
                    timeout=None, cancel=state)
            except BaseException as error:  # recorded for the assertion
                result["error"] = error

        thread = threading.Thread(target=run, daemon=True)
        thread.start()
        self.wait_for_child(state, thread)
        self.assertIsNotNone(
            state.process,
            "run_capture never started or tracked its child: "
            + repr(result.get("error")))
        self.assertEqual(state.stop(), "stopped")
        thread.join(10)
        self.assertFalse(thread.is_alive(), "the cancelled run never returned")
        error = result.get("error")
        self.assertIsInstance(error, ns["UpdateCancelled"])
        self.assertTrue(getattr(error, "user_stopped", False))
        self.assertEqual(str(error), ns["CANCELLED_OPERATION"])


class RunTrackedCancelTests(_CancelTestBase):
    """run_tracked() backs the cleanup/undo/reboot pkexec calls."""

    def test_run_tracked_reports_success_like_subprocess_run(self):
        self.fake_command("ok-tool", "#!/bin/bash\necho done\n")
        ns = load_pieces(*NEEDED_PIECES)
        result = ns["run_tracked"](["ok-tool"], cancel=ns["OperationStop"]())
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout.strip(), "done")

    def test_run_tracked_raises_when_cancelled(self):
        self.fake_command("hung-tool", "#!/bin/bash\nexec sleep 60\n")
        ns = load_pieces(*NEEDED_PIECES)
        state = ns["OperationStop"]()
        result = {}

        def run():
            try:
                ns["run_tracked"](["hung-tool"], cancel=state)
            except BaseException as error:
                result["error"] = error

        thread = threading.Thread(target=run, daemon=True)
        thread.start()
        self.wait_for_child(state, thread)
        self.assertIsNotNone(
            state.process,
            "run_tracked never started or tracked its child: "
            + repr(result.get("error")))
        self.assertEqual(state.stop(), "stopped")
        thread.join(10)
        self.assertFalse(thread.is_alive(), "the cancelled run never returned")
        error = result.get("error")
        self.assertIsInstance(error, ns["UpdateCancelled"])
        self.assertTrue(getattr(error, "user_stopped", False))


class _FakeGLib:
    @staticmethod
    def idle_add(function, *args):
        function(*args)
        return True


class _RunCmdApp:
    """The slice of App the streaming runners touch."""

    def __init__(self, cancel):
        self._cancel = cancel
        self._last_activity = None
        self._update_warnings = []
        self.lines = []

    def logline(self, text):
        self.lines.append(text)

    def setstep(self, percent, message):
        pass

    def setpulse(self, message):
        self.lines.append(message)


class StreamingRunnerCancelTests(_CancelTestBase):
    """run_cmd()/run_flatpak_update() stop a hung child on Cancel."""

    def setUp(self):
        super().setUp()
        pieces = load_pieces(*NEEDED_PIECES)
        self.pieces = pieces
        globals_for_methods = {
            "host": pieces["host"], "re": re, "subprocess": subprocess,
            "os": os, "time": time, "GLib": _FakeGLib(),
            "parse_apt_status": lambda line: None,
            # The runners raise the source's own stop error, so the class the
            # test compares against has to be the one the method sees.
            "UpdateCancelled": pieces["UpdateCancelled"],
            "CANCELLED_OPERATION": pieces["CANCELLED_OPERATION"],
            "cancelled_operation_error": pieces["cancelled_operation_error"],
        }
        self.run_cmd = load_app_method("run_cmd", globals_for_methods)
        self.run_flatpak_update = load_app_method(
            "run_flatpak_update", globals_for_methods)

    def make_app(self, cancel):
        """A bare double carrying the two runners the source defines.

        The runners are plain functions exec'd out of the source rather than
        methods, so each one is bound to this double the way a method would be.
        """
        app = _RunCmdApp(cancel)
        app.run_cmd = lambda *a, **k: self.run_cmd(app, *a, **k)
        app.run_flatpak_update = lambda *a, **k: self.run_flatpak_update(app, *a, **k)
        return app

    def test_run_cmd_stops_a_hung_child_when_cancel_is_requested(self):
        self.fake_command("hung-tool", "#!/bin/bash\necho started\nexec sleep 60\n")
        cancel = self.pieces["OperationStop"]()
        app = self.make_app(cancel)
        result = {}

        def run():
            try:
                app.run_cmd(["hung-tool"], app.logline, app.setstep)
            except BaseException as error:
                result["error"] = error

        thread = threading.Thread(target=run, daemon=True)
        thread.start()
        deadline = time.monotonic() + 10
        while not app.lines and thread.is_alive() and time.monotonic() < deadline:
            time.sleep(0.02)
        self.assertTrue(app.lines, "the child never produced its first line")
        self.wait_for_child(cancel, thread)
        self.assertEqual(cancel.stop(), "stopped")
        thread.join(10)
        self.assertFalse(thread.is_alive(), "run_cmd never returned after the stop")
        error = result.get("error")
        self.assertIsInstance(error, self.pieces["UpdateCancelled"])
        self.assertTrue(getattr(error, "user_stopped", False))

    def test_a_cancel_requested_before_the_step_starts_stops_it_at_once(self):
        self.fake_command("hung-tool", "#!/bin/bash\necho started\nexec sleep 60\n")
        cancel = self.pieces["OperationStop"]()
        cancel.stop()  # the Cancel button was pressed between steps
        app = self.make_app(cancel)
        result = {}

        def run():
            try:
                app.run_cmd(["hung-tool"], app.logline, app.setstep)
            except BaseException as error:
                result["error"] = error

        thread = threading.Thread(target=run, daemon=True)
        thread.start()
        self.wait_for_child(cancel, thread)
        thread.join(10)
        self.assertFalse(
            thread.is_alive(), "the pre-cancelled step never stopped")
        self.assertIsInstance(
            result.get("error"), self.pieces["UpdateCancelled"])

    def test_run_flatpak_update_stops_a_hung_remote(self):
        self.fake_command(
            "flatpak",
            "#!/bin/bash\n"
            "echo 'Updating app/org.test.App/x86_64/master'\n"
            "exec sleep 60\n")
        cancel = self.pieces["OperationStop"]()
        app = self.make_app(cancel)
        result = {}

        def run():
            try:
                app.run_flatpak_update("--user", ["org.test.App/x86_64/master"])
            except BaseException as error:
                result["error"] = error

        thread = threading.Thread(target=run, daemon=True)
        thread.start()
        deadline = time.monotonic() + 10
        while not app.lines and thread.is_alive() and time.monotonic() < deadline:
            time.sleep(0.02)
        self.assertTrue(app.lines, "flatpak never produced its first line")
        self.wait_for_child(cancel, thread)
        self.assertEqual(cancel.stop(), "stopped")
        thread.join(10)
        self.assertFalse(
            thread.is_alive(), "run_flatpak_update never returned after the stop")
        error = result.get("error")
        self.assertIsInstance(error, self.pieces["UpdateCancelled"])
        self.assertTrue(getattr(error, "user_stopped", False))


class _RecordingCancel:
    def __init__(self, requested=False):
        self.requested = requested
        self.stops = 0

    def is_set(self):
        return self.requested

    def stop(self):
        self.stops += 1
        return "stopped"


class _FakeLabel:
    def set_text(self, text):
        pass


class IdleWatchdogTests(unittest.TestCase):
    """The elapsed timer doubles as the idle watchdog (a01 row 3)."""

    def setUp(self):
        pieces = load_pieces("IDLE_STOP_SECONDS", "format_elapsed",
                             "SLOW_STAGE_NOTICE")
        self.idle = pieces["IDLE_STOP_SECONDS"]
        self.tick = load_app_method("_tick_elapsed", pieces)

    def _app(self, cancel, idle_for):
        now = time.monotonic()
        statuses, notes = [], []
        app = types.SimpleNamespace(
            _busy=True,
            _stage_started=now - idle_for,
            _stage_idle_stopped=False,
            _last_activity=now - idle_for,
            _stage_slow=False,
            _stage_title="Checking for updates",
            _stage_detail="detail",
            _stage_icon="icon",
            _cancel=cancel,
            elapsed_label=_FakeLabel(),
            _set_status=lambda *args: statuses.append(args),
            _cancel_note=lambda text: notes.append(text),
            _stop_elapsed_timer=lambda: None,
        )
        return app, statuses, notes

    def test_a_stage_silent_for_the_whole_window_is_stopped_once(self):
        cancel = _RecordingCancel()
        app, _statuses, notes = self._app(cancel, self.idle + 1)
        self.tick(app)
        self.assertEqual(
            cancel.stops, 1, "the watchdog never stopped the silent stage")
        self.assertTrue(app._stage_idle_stopped)
        self.assertEqual(len(notes), 1)
        # A second tick must not stop again within the same stage.
        self.tick(app)
        self.assertEqual(cancel.stops, 1)

    def test_a_cancel_already_requested_is_not_stopped_again(self):
        cancel = _RecordingCancel(requested=True)
        app, _statuses, _notes = self._app(cancel, self.idle + 1)
        self.tick(app)
        self.assertEqual(cancel.stops, 0)

    def test_active_work_is_left_alone(self):
        cancel = _RecordingCancel()
        app, _statuses, _notes = self._app(cancel, 1)
        self.tick(app)
        self.assertEqual(cancel.stops, 0)
        self.assertFalse(app._stage_idle_stopped)


if __name__ == "__main__":
    unittest.main()