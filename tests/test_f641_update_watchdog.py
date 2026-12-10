"""f641: a hung user-level child must not keep Spaced Update's window open forever.

No root, no display and no network are needed, and the file never skips: the
AST facts read the source, and the loops are exercised from the source's own
functions via exec'd AST nodes (the pattern tests/test_f620_update_status.py
uses) with fake child commands on PATH. The idle watchdog bounds only the
user-level Flatpak runs; every pkexec run stays awaited (f620), and only the
watchdog may signal a child.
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

CONSTANTS = ("USER_CHILD_IDLE_SECONDS", "USER_CHILD_KILL_GRACE_SECONDS",
             "USER_CHILD_STOPPED", "SLOW_STAGE_NOTICE")

IDLE_FLATPAK = "#!/bin/sh\nexec sleep 5\n"

CHATTY_FLATPAK = """#!/bin/sh
i=0
while [ "$i" -lt 15 ]; do
    echo "Updating app/com.example.App/3.0/x86_64/stable"
    i=$((i + 1))
    sleep 0.1
done
exit 0
"""

STUBBORN = "#!/bin/sh\ntrap '' TERM\nexec sleep 300\n"

FAKE_PKEXEC = "#!/bin/bash\nsleep 0.4\nprintf 'REMOVE libfoo1 1.2.3\\n'\n"


def parse_source():
    return ast.parse(SOURCE.read_text())


def app_methods(tree):
    """The function defs of the App class, by name."""
    app = next(node for node in tree.body
               if isinstance(node, ast.ClassDef) and node.name == "App")
    return {node.name: node for node in app.body
            if isinstance(node, ast.FunctionDef)}


def load(functions=(), methods=(), constants=()):
    """Exec the named source pieces in a stdlib namespace with a GLib stub."""
    tree = parse_source()
    nodes, found = [], set()
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name in functions:
            nodes.append(node)
            found.add(node.name)
        elif isinstance(node, ast.Assign) and any(
                isinstance(target, ast.Name) and target.id in constants
                for target in node.targets):
            nodes.append(node)
            found.update(target.id for target in node.targets
                         if isinstance(target, ast.Name))
    app = app_methods(tree)
    for name in methods:
        if name not in app:
            raise AssertionError(f"missing App method in the source: {name}")
        nodes.append(app[name])
        found.add(name)
    missing = (set(functions) | set(methods) | set(constants)) - found
    if missing:
        raise AssertionError(f"missing pieces in the source: {sorted(missing)}")
    namespace = {
        "os": os, "re": re, "signal": signal, "subprocess": subprocess,
        "threading": threading, "time": time,
        "GLib": types.SimpleNamespace(
            idle_add=lambda function, *args: function(*args)),
    }
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(SOURCE), "exec"),
         namespace)
    return namespace


class FakeBinCase(unittest.TestCase):
    """A temp bin directory on PATH; the real flatpak and pkexec are never run."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.fakebin = Path(self.temp.name) / "bin"
        self.fakebin.mkdir()
        self.original_path = os.environ.get("PATH")
        self.original_flatpak = os.environ.pop("FLATPAK_ID", None)
        os.environ["PATH"] = str(self.fakebin) + os.pathsep + (self.original_path or "")

    def tearDown(self):
        if self.original_path is None:
            os.environ.pop("PATH", None)
        else:
            os.environ["PATH"] = self.original_path
        if self.original_flatpak is not None:
            os.environ["FLATPAK_ID"] = self.original_flatpak

    def write_fake(self, name, body):
        path = self.fakebin / name
        path.write_text(body)
        path.chmod(0o755)
        return str(path)


class IdleChildIsStoppedTests(FakeBinCase):
    def test_an_idle_flatpak_child_is_stopped_and_reported(self):
        self.write_fake("flatpak", IDLE_FLATPAK)
        namespace = load(functions=("host", "child_idle_watchdog"),
                         methods=("run_flatpak_update",), constants=CONSTANTS)
        namespace["USER_CHILD_IDLE_SECONDS"] = 0.3
        namespace["USER_CHILD_KILL_GRACE_SECONDS"] = 0.3
        logged, pulses = [], []
        app = types.SimpleNamespace(logline=logged.append, setpulse=pulses.append)
        run = types.MethodType(namespace["run_flatpak_update"], app)
        started = time.monotonic()
        with self.assertRaises(RuntimeError) as caught:
            run("--user", ["com.example.App"])
        waited = time.monotonic() - started
        self.assertEqual(str(caught.exception), namespace["USER_CHILD_STOPPED"])
        self.assertLess(waited, 5,
                        "the idle child must be stopped before it would finish alone")


class ChattyChildIsNeverKilledTests(FakeBinCase):
    def test_a_child_that_keeps_printing_is_never_killed(self):
        self.write_fake("flatpak", CHATTY_FLATPAK)
        namespace = load(functions=("host", "child_idle_watchdog"),
                         methods=("run_flatpak_update",), constants=CONSTANTS)
        namespace["USER_CHILD_IDLE_SECONDS"] = 1.0
        namespace["USER_CHILD_KILL_GRACE_SECONDS"] = 0.3
        logged, pulses = [], []
        app = types.SimpleNamespace(logline=logged.append, setpulse=pulses.append)
        run = types.MethodType(namespace["run_flatpak_update"], app)
        status = run("--user", ["com.example.App"])
        self.assertEqual(status, 0, "a chatty child must finish on its own")
        self.assertEqual(len(logged), 15)
        self.assertTrue(pulses, "Updating lines must still drive the pulse")


class StubbornChildIsKilledTests(FakeBinCase):
    def test_a_child_that_ignores_terminate_is_killed(self):
        stubborn = self.write_fake("stubborn", STUBBORN)
        namespace = load(functions=("child_idle_watchdog",), constants=CONSTANTS)
        process = subprocess.Popen([stubborn], stdout=subprocess.PIPE,
                                   stderr=subprocess.STDOUT, text=True)
        note_output, finish, fired = namespace["child_idle_watchdog"](
            process, 0.3, kill_grace=0.3)
        deadline = time.monotonic() + 5
        while not fired() and time.monotonic() < deadline:
            time.sleep(0.05)
        self.assertTrue(fired(), "the watchdog never fired on an idle child")
        status = process.wait()
        process.stdout.close()
        finish()
        self.assertEqual(status, -signal.SIGKILL,
                         "a child that ignores SIGTERM must be SIGKILLed")


class RootHelpersStayAwaitedTests(unittest.TestCase):
    def test_only_the_user_level_flatpak_run_cmd_call_is_bounded(self):
        tree = parse_source()
        bounded, unbounded = [], []
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            if isinstance(func, ast.Attribute):
                name = func.attr
            elif isinstance(func, ast.Name):
                name = func.id
            else:
                continue
            if name != "run_cmd":
                continue
            command = node.args[0] if node.args else None
            is_flatpak = (isinstance(command, ast.List) and any(
                isinstance(elt, ast.Constant) and elt.value == "flatpak"
                for elt in command.elts))
            has_idle = any(kw.arg == "idle_seconds" for kw in node.keywords)
            if is_flatpak:
                self.assertTrue(
                    has_idle,
                    f"line {node.lineno}: the user-level flatpak call must "
                    "state its idle bound")
                bounded.append(node.lineno)
            else:
                self.assertFalse(
                    has_idle,
                    f"line {node.lineno}: a pkexec run_cmd must stay unbounded (f620)")
                unbounded.append(node.lineno)
        self.assertTrue(bounded, "expected the user-level flatpak call site")
        self.assertTrue(unbounded, "expected the pkexec run_cmd call sites")

    def test_signals_are_only_sent_from_the_watchdog(self):
        tree = parse_source()
        app = next(node for node in tree.body
                   if isinstance(node, ast.ClassDef) and node.name == "App")
        scopes = ([node for node in tree.body if isinstance(node, ast.FunctionDef)]
                  + [node for node in app.body if isinstance(node, ast.FunctionDef)])
        senders = set()
        for scope in scopes:
            for inner in ast.walk(scope):
                if (isinstance(inner, ast.Call)
                        and isinstance(inner.func, ast.Attribute)
                        and inner.func.attr in ("terminate", "send_signal",
                                                "kill", "killpg")):
                    senders.add(scope.name)
        self.assertEqual(senders, {"child_idle_watchdog"},
                         "only the watchdog may signal a child")


class PkexecRunCmdIsStillAwaitedTests(FakeBinCase):
    def test_a_pkexec_run_cmd_waits_and_returns_its_output(self):
        self.write_fake("pkexec", FAKE_PKEXEC)
        namespace = load(functions=("host", "child_idle_watchdog", "parse_apt_status"),
                         methods=("run_cmd",), constants=CONSTANTS)
        logged, steps = [], []
        app = types.SimpleNamespace(_update_warnings=[])
        run = types.MethodType(namespace["run_cmd"], app)
        started = time.monotonic()
        status = run(["pkexec", "/usr/lib/spaced-linux/spaced-update-helper", "run-plan"],
                     logged.append, steps.append, (0, 100))
        waited = time.monotonic() - started
        self.assertEqual(status, 0)
        self.assertTrue(any("REMOVE libfoo1" in line for line in logged),
                        f"the helper's output must be logged, got {logged}")
        self.assertGreaterEqual(waited, 0.4, "run_cmd must wait for the child")


class CloseBehaviourTests(unittest.TestCase):
    def test_closing_is_refused_only_while_busy(self):
        namespace = load(methods=("_on_close",))
        for busy, expected in ((True, True), (False, False)):
            with self.subTest(busy=busy):
                statuses, messages = [], []
                app = types.SimpleNamespace(
                    _busy=busy,
                    _set_status=lambda *args: statuses.append(args),
                    os_tab=types.SimpleNamespace(
                        message=types.SimpleNamespace(set_text=messages.append)),
                )
                close = types.MethodType(namespace["_on_close"], app)
                self.assertIs(close(), expected)
                if busy:
                    self.assertEqual(statuses[-1][1], "Update operation in progress")
                    self.assertTrue(messages)
                else:
                    self.assertEqual(statuses, [])


class SlowStageNoticeTests(unittest.TestCase):
    def test_a_long_alive_run_shows_the_slow_stage_notice(self):
        namespace = load(functions=("format_elapsed",),
                         methods=("_tick_elapsed",),
                         constants=("SLOW_STAGE_NOTICE",))
        labels, statuses = [], []
        app = types.SimpleNamespace(
            _busy=True,
            _stage_started=time.monotonic() - 61,
            _stage_slow=False,
            _stage_title="Updating your Flatpak apps and runtimes…",
            _stage_detail="Updating your Flatpak apps and runtimes…",
            _stage_icon="content-loading-symbolic",
            _set_status=lambda *args: statuses.append(args),
            elapsed_label=types.SimpleNamespace(set_text=labels.append),
        )
        tick = types.MethodType(namespace["_tick_elapsed"], app)
        self.assertTrue(tick())
        self.assertTrue(app._stage_slow)
        self.assertIn("1:01", labels)
        self.assertIn(namespace["SLOW_STAGE_NOTICE"], statuses[-1][2])


if __name__ == "__main__":
    unittest.main()