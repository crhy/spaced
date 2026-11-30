"""Offline guards for the never-tested helpers of spaced-open-terminal.py (f577).

test_caja_extensions.py pins only the menu contract (name/label/icon/signal) through
stub MenuItems; the folder finder, the terminal resolution, the sensitive/insensitive
choice and the spawn were never pinned directly. This file pins exactly those four:
``_local_folder``, ``_resolve_terminal``, the ``get_file_items`` sensitivity choice and
``on_activate``. Offline: no display, no network, no subprocess at import, and no
``gi.require_version`` call (the shipped module does not make one). The sensitivity
test uses the real ``Caja.MenuItem`` from the gi bindings, not a stub.
"""
import importlib.util
import os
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


extension = load_extension()


def folder(uri):
    """A Caja file with nothing but get_uri, like the real one hands to the menu."""
    return types.SimpleNamespace(get_uri=lambda: uri)


class TerminalNamesTests(unittest.TestCase):
    def test_terminal_names_are_mate_then_the_alternative(self):
        self.assertEqual(extension.TERMINAL_NAMES, ("mate-terminal", "x-terminal-emulator"))


class LocalFolderTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        os.mkdir(os.path.join(self.tmp, "a b"))

    def tearDown(self):
        import shutil as _shutil
        _shutil.rmtree(self.tmp, ignore_errors=True)

    def uri(self, *parts):
        return "file://" + os.path.join(self.tmp, *parts)

    def test_single_local_folder_matches(self):
        self.assertEqual(extension.SpacedOpenTerminal._local_folder([folder(self.uri())]),
                         self.tmp)

    def test_percent_escapes_are_unquoted_before_isdir(self):
        # The quoted path "a%20b" is not a directory; only the unquoted "a b" is,
        # so the match proves unquote() runs before os.path.isdir().
        self.assertEqual(extension.SpacedOpenTerminal._local_folder([folder(self.uri("a%20b"))]),
                         os.path.join(self.tmp, "a b"))

    def test_not_a_directory_returns_none(self):
        self.assertIsNone(extension.SpacedOpenTerminal._local_folder([folder(self.uri("nope"))]))

    def test_two_files_returns_none(self):
        self.assertIsNone(extension.SpacedOpenTerminal._local_folder(
            [folder(self.uri()), folder(self.uri())]))

    def test_non_file_scheme_returns_none(self):
        self.assertIsNone(extension.SpacedOpenTerminal._local_folder([folder("x-caja-desktop:///")]))
        self.assertIsNone(extension.SpacedOpenTerminal._local_folder([folder("smb://host/share/")]))

    def test_foreign_netloc_returns_none(self):
        self.assertIsNone(extension.SpacedOpenTerminal._local_folder([folder("file://evilhost/tmp")]))

    def test_localhost_is_an_allowed_netloc(self):
        self.assertEqual(extension.SpacedOpenTerminal._local_folder([folder("file://localhost/tmp")]),
                         "/tmp")


def which_only(*names):
    known = set(names)
    return lambda name: "/usr/bin/" + name if name in known else None


class ResolveTerminalTests(unittest.TestCase):
    def test_direct_which_hit_is_cached_by_identity(self):
        provider = extension.SpacedOpenTerminal()
        with patch("shutil.which", return_value="/usr/bin/mate-terminal") as which:
            first = provider._resolve_terminal()
            second = provider._resolve_terminal()
        self.assertEqual(first, ["mate-terminal"])
        self.assertIs(second, first)
        self.assertEqual(which.call_count, 1)  # the second call skipped which entirely

    def test_x_terminal_emulator_fallback_when_mate_is_absent(self):
        provider = extension.SpacedOpenTerminal()
        with patch("shutil.which", side_effect=which_only("x-terminal-emulator")):
            self.assertEqual(provider._resolve_terminal(), ["x-terminal-emulator"])

    def test_nothing_installed_resolves_to_empty(self):
        provider = extension.SpacedOpenTerminal()
        with patch("shutil.which", return_value=None), patch("subprocess.run") as run:
            self.assertEqual(provider._resolve_terminal(), [])
        run.assert_not_called()  # no flatpak-spawn means no host probe either

    def test_flatpak_spawn_probes_the_host_for_each_name(self):
        provider = extension.SpacedOpenTerminal()

        def probe(cmd, **kwargs):
            return types.SimpleNamespace(returncode=0 if cmd[3] == "x-terminal-emulator" else 1)

        with patch("shutil.which", side_effect=which_only("flatpak-spawn")), \
                patch("subprocess.run", side_effect=probe) as run:
            self.assertEqual(provider._resolve_terminal(),
                             ["flatpak-spawn", "--host", "x-terminal-emulator"])
        self.assertEqual([call.args[0] for call in run.call_args_list],
                         [["flatpak-spawn", "--host", "which", "mate-terminal"],
                          ["flatpak-spawn", "--host", "which", "x-terminal-emulator"]])

    def test_host_probe_oserror_does_not_abort_the_sweep(self):
        provider = extension.SpacedOpenTerminal()
        with patch("shutil.which", side_effect=which_only("flatpak-spawn")), \
                patch("subprocess.run", side_effect=OSError) as run:
            self.assertEqual(provider._resolve_terminal(), [])
        self.assertEqual(run.call_count, 2)  # both names were still probed

    def test_all_probes_returncode_1_resolves_to_empty(self):
        provider = extension.SpacedOpenTerminal()
        with patch("shutil.which", side_effect=which_only("flatpak-spawn")), \
                patch("subprocess.run", return_value=types.SimpleNamespace(returncode=1)):
            self.assertEqual(provider._resolve_terminal(), [])


class GetFileItemsSensitivityTests(unittest.TestCase):
    """The real Caja.MenuItem decides sensitivity; get_file_items must set it right."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        import shutil as _shutil
        _shutil.rmtree(self.tmp, ignore_errors=True)

    def test_non_local_folder_offers_no_item(self):
        provider = extension.SpacedOpenTerminal()
        self.assertEqual(provider.get_file_items(None, [folder("file://" + self.tmp + "/nope")]),
                         [])

    def test_no_terminal_keeps_the_item_visible_but_insensitive(self):
        provider = extension.SpacedOpenTerminal()
        with patch("shutil.which", return_value=None):
            items = provider.get_file_items(None, [folder("file://" + self.tmp)])
        self.assertEqual(len(items), 1)
        self.assertFalse(items[0].get_property("sensitive"))

    def test_resolved_terminal_keeps_the_item_sensitive(self):
        provider = extension.SpacedOpenTerminal()
        with patch("shutil.which", return_value="/usr/bin/mate-terminal"):
            items = provider.get_file_items(None, [folder("file://" + self.tmp)])
        self.assertEqual(len(items), 1)
        self.assertTrue(items[0].get_property("sensitive"))


class OnActivateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        import shutil as _shutil
        _shutil.rmtree(self.tmp, ignore_errors=True)

    def test_no_terminal_spawns_nothing(self):
        provider = extension.SpacedOpenTerminal()
        with patch("shutil.which", return_value=None), \
                patch("subprocess.Popen") as popen, \
                patch("subprocess.run") as run:
            provider.on_activate(None, self.tmp)
        popen.assert_not_called()
        run.assert_not_called()

    def test_popen_gets_the_terminal_and_the_folder_cwd(self):
        provider = extension.SpacedOpenTerminal()
        with patch("shutil.which", return_value="/usr/bin/mate-terminal"), \
                patch("subprocess.Popen") as popen:
            provider.on_activate(None, self.tmp)
        popen.assert_called_once_with(["mate-terminal"], cwd=self.tmp, close_fds=True)

    def test_spawn_oserror_is_swallowed(self):
        provider = extension.SpacedOpenTerminal()
        with patch("shutil.which", return_value="/usr/bin/mate-terminal"), \
                patch("subprocess.Popen", side_effect=OSError):
            provider.on_activate(None, self.tmp)  # must not raise


if __name__ == "__main__":
    unittest.main()
