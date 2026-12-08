"""f620: Spaced Update waits for its root helpers and always shows what it is doing.

No root and no display are needed, and the file never skips: the AST facts read
the source, and the run_capture wait and the elapsed formatter are exercised
from the source's own functions via exec'd AST nodes (the pattern
tests/test_update_reboot_notice.py uses), so the tests stay meaningful even
where PyGObject/GTK is unavailable.
"""
import ast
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
    def test_the_two_pkexec_run_capture_calls_pass_no_finite_timeout(self):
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
        self.assertEqual(found, 2,
                         "expected the refresh and cleanup-plan pkexec calls")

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


if __name__ == "__main__":
    unittest.main()