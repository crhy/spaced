"""Offline guards for the never-tested helpers of
overlays/usr/share/caja-python/extensions/spaced-open-terminal.py:
_local_folder, _resolve_terminal, get_file_items sensitivity and on_activate.

test_caja_extensions.py owns the MenuItem name/label/icon/signal contract; this
file never re-asserts it. Every asserted value below was measured against the
shipped extension at this tip before being pinned (task f602).

The extension is loaded with importlib.util.spec_from_file_location and used
with the real gi modules: no gi.require_version call (the extension itself
never makes one) and the real Caja.MenuItem for the sensitivity checks.
"""
import importlib.util
import os
import shutil
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
EXTENSION = ROOT / "overlays/usr/share/caja-python/extensions/spaced-open-terminal.py"
sys.dont_write_bytecode = True


def load_extension():
    spec = importlib.util.spec_from_file_location("spaced_open_terminal_guard", str(EXTENSION))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


try:
    EXT = load_extension()
    EXT.UPSTREAM_PLUGIN = "/nonexistent/libcaja-open-terminal.so"
except Exception:  # the extension imports gi; without its bindings everything below skips
    EXT = None


def folder(uri):
    return types.SimpleNamespace(get_uri=lambda: uri)


@unittest.skipUnless(EXT is not None, "the extension's gi bindings are not installed")
class LocalFolderTests(unittest.TestCase):
    """_local_folder: one file, file:// only, %-unquote before isdir, localhost allowed."""

    @classmethod
    def setUpClass(cls):
        cls.tmpdir = tempfile.mkdtemp(prefix="f602-open-terminal-")
        os.mkdir(os.path.join(cls.tmpdir, "a b"))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmpdir, ignore_errors=True)

    def test_single_local_folder_is_returned_as_a_path(self):
        self.assertEqual(EXT.SpacedOpenTerminal._local_folder([folder("file://" + self.tmpdir)]),
                         self.tmpdir)

    def test_percent_escapes_are_unquoted_before_the_isdir_check(self):
        # A directory named "a b" on disk is addressed as .../a%20b: unquoting
        # after isdir would fail the stat and return None.
        self.assertEqual(
            EXT.SpacedOpenTerminal._local_folder([folder("file://" + self.tmpdir + "/a%20b")]),
            self.tmpdir + "/a b")

    def test_nonexistent_path_returns_none(self):
        self.assertIsNone(EXT.SpacedOpenTerminal._local_folder(
            [folder("file:///nonexistent-f602-open-terminal")]))

    def test_two_files_return_none(self):
        self.assertIsNone(EXT.SpacedOpenTerminal._local_folder(
            [folder("file://" + self.tmpdir), folder("file://" + self.tmpdir)]))

    def test_non_file_scheme_returns_none(self):
        self.assertIsNone(EXT.SpacedOpenTerminal._local_folder([folder("x-caja-desktop:///x")]))

    def test_netloc_must_be_empty_or_localhost(self):
        self.assertEqual(EXT.SpacedOpenTerminal._local_folder([folder("file://localhost/tmp")]),
                         "/tmp")
        self.assertIsNone(EXT.SpacedOpenTerminal._local_folder([folder("file://evilhost/tmp")]))


@unittest.skipUnless(EXT is not None, "the extension's gi bindings are not installed")
class ResolveTerminalTests(unittest.TestCase):
    """_resolve_terminal: mate first, one cached answer, x-terminal-emulator, flatpak host probe."""

    def test_mate_terminal_wins_and_the_answer_is_cached_with_one_which_call(self):
        provider = EXT.SpacedOpenTerminal()
        asked = []

        def which(name):
            asked.append(name)
            return "/usr/bin/mate-terminal" if name == "mate-terminal" else None

        with patch("shutil.which", side_effect=which):
            first = provider._resolve_terminal()
            second = provider._resolve_terminal()
        self.assertEqual(first, ["mate-terminal"])
        self.assertIs(second, first)
        self.assertEqual(asked, ["mate-terminal"])

    def test_x_terminal_emulator_is_the_fallback(self):
        provider = EXT.SpacedOpenTerminal()

        def which(name):
            return "/usr/bin/x-terminal-emulator" if name == "x-terminal-emulator" else None

        with patch("shutil.which", side_effect=which):
            self.assertEqual(provider._resolve_terminal(), ["x-terminal-emulator"])

    def test_nothing_installed_gives_an_empty_list(self):
        provider = EXT.SpacedOpenTerminal()
        with patch("shutil.which", return_value=None):
            self.assertEqual(provider._resolve_terminal(), [])

    def test_flatpak_spawn_probes_the_host_for_mate_terminal_exactly(self):
        provider = EXT.SpacedOpenTerminal()

        def which(name):
            return "/usr/bin/flatpak-spawn" if name == "flatpak-spawn" else None

        with patch("shutil.which", side_effect=which), patch("subprocess.run") as run:
            run.return_value = types.SimpleNamespace(returncode=0)
            self.assertEqual(provider._resolve_terminal(),
                             ["flatpak-spawn", "--host", "mate-terminal"])
        self.assertEqual(run.call_count, 1)
        self.assertEqual(run.call_args.args[0],
                         ["flatpak-spawn", "--host", "which", "mate-terminal"])

    def test_host_probes_failing_gives_an_empty_list(self):
        provider = EXT.SpacedOpenTerminal()

        def which(name):
            return "/usr/bin/flatpak-spawn" if name == "flatpak-spawn" else None

        with patch("shutil.which", side_effect=which), patch("subprocess.run") as run:
            run.return_value = types.SimpleNamespace(returncode=1)
            self.assertEqual(provider._resolve_terminal(), [])
        self.assertEqual(run.call_count, 2)


@unittest.skipUnless(EXT is not None, "the extension's gi bindings are not installed")
class GetFileItemsSensitivityTests(unittest.TestCase):
    """get_file_items with the real Caja.MenuItem: the promise matches the resolved terminal."""

    @classmethod
    def setUpClass(cls):
        cls.tmpdir = tempfile.mkdtemp(prefix="f602-items-")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmpdir, ignore_errors=True)

    def test_a_bad_file_offers_nothing(self):
        provider = EXT.SpacedOpenTerminal()
        self.assertEqual(provider.get_file_items(None, [folder("smb://host/share/")]), [])

    def test_no_terminal_leaves_the_single_item_insensitive(self):
        provider = EXT.SpacedOpenTerminal()
        with patch("shutil.which", return_value=None), patch("subprocess.run") as run:
            items = provider.get_file_items(None, [folder("file://" + self.tmpdir)])
        self.assertEqual(len(items), 1)
        self.assertIsInstance(items[0], EXT.Caja.MenuItem)
        self.assertIs(items[0].get_property("sensitive"), False)
        run.assert_not_called()

    def test_a_resolved_terminal_keeps_the_item_sensitive(self):
        provider = EXT.SpacedOpenTerminal()
        with patch("shutil.which", return_value="/usr/bin/mate-terminal"):
            items = provider.get_file_items(None, [folder("file://" + self.tmpdir)])
        self.assertEqual(len(items), 1)
        self.assertIsInstance(items[0], EXT.Caja.MenuItem)
        self.assertIs(items[0].get_property("sensitive"), True)


@unittest.skipUnless(EXT is not None, "the extension's gi bindings are not installed")
class OnActivateTests(unittest.TestCase):
    """on_activate: no spawn without a terminal, the exact Popen call, OSError swallowed."""

    @classmethod
    def setUpClass(cls):
        cls.tmpdir = tempfile.mkdtemp(prefix="f602-activate-")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmpdir, ignore_errors=True)

    def test_no_terminal_never_spawns(self):
        provider = EXT.SpacedOpenTerminal()
        with patch("shutil.which", return_value=None), patch("subprocess.Popen") as popen:
            provider.on_activate(None, self.tmpdir)
        popen.assert_not_called()

    def test_the_terminal_starts_in_the_folder_with_the_exact_call(self):
        provider = EXT.SpacedOpenTerminal()
        with patch("shutil.which", return_value="/usr/bin/mate-terminal"), \
                patch("subprocess.Popen") as popen:
            provider.on_activate(None, self.tmpdir)
        popen.assert_called_once_with(["mate-terminal"], cwd=self.tmpdir, close_fds=True)

    def test_a_failing_spawn_is_swallowed(self):
        provider = EXT.SpacedOpenTerminal()
        with patch("shutil.which", return_value="/usr/bin/mate-terminal"), \
                patch("subprocess.Popen", side_effect=OSError("cannot exec")):
            provider.on_activate(None, self.tmpdir)  # nothing may escape


if __name__ == "__main__":
    unittest.main()
