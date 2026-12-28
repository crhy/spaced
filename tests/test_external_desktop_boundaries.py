"""Offline Caja metadata and GIMP launch boundaries, not GUI acceptance tests."""

import configparser
import ctypes
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
BIN = ROOT / 'overlays/usr/local/bin'
REPAIR = runpy.run_path(str(BIN / 'spaced-desktop-icon-repair'))


class OfflineCajaMetadataTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.path = Path(temporary.name) / 'desktop-metadata'
        self.rectangles = [(0, 0, 1920, 1080), (3840, 0, 1920, 1080)]

    def repair(self):
        return REPAIR['repair_desktop_metadata'](self.path, self.rectangles)

    def test_only_unreachable_position_is_removed(self):
        self.path.write_text(
            '[smb:__nas__Données%20partagées]\n'
            'caja-icon-position=7400,2600\n'
            'caja-icon-scale=1.25\n'
            'icon-position-timestamp=123456\n'
            '[trash]\ncaja-icon-position=4000,200\n'
            'custom-key=Keep This Value\n', encoding='utf-8')
        self.assertEqual(self.repair(), ['smb:__nas__Données%20partagées'])
        metadata = configparser.ConfigParser(interpolation=None)
        metadata.read(self.path, encoding='utf-8')
        self.assertEqual(dict(metadata['smb:__nas__Données%20partagées']), {
            'caja-icon-scale': '1.25', 'icon-position-timestamp': '123456'})
        self.assertEqual(dict(metadata['trash']), {
            'caja-icon-position': '4000,200', 'custom-key': 'Keep This Value'})

    def test_gap_between_active_monitors_is_not_visible_desktop(self):
        self.path.write_text(
            '[gap]\ncaja-icon-position=3000,200\n'
            '[second-monitor]\ncaja-icon-position=4000,200\n')
        self.assertEqual(self.repair(), ['gap'])

    def test_second_offline_repair_does_not_rewrite_metadata(self):
        self.path.write_text('[share]\ncaja-icon-position=9000,4000\n')
        self.assertEqual(self.repair(), ['share'])
        before = (self.path.read_bytes(), self.path.stat().st_mtime_ns)
        self.assertEqual(self.repair(), [])
        self.assertEqual((self.path.read_bytes(), self.path.stat().st_mtime_ns), before)

    def test_invalid_metadata_is_preserved_byte_for_byte(self):
        self.path.write_bytes(b'not an ini file\ncaja-icon-position=9000,4000\n')
        before = self.path.read_bytes()
        self.assertEqual(self.repair(), [])
        self.assertEqual(self.path.read_bytes(), before)

    def test_unknown_position_format_is_not_discarded(self):
        self.path.write_text('[share]\ncaja-icon-position=unknown\n')
        before = self.path.read_bytes()
        self.assertEqual(self.repair(), [])
        self.assertEqual(self.path.read_bytes(), before)

    def test_missing_metadata_is_not_created(self):
        self.assertEqual(self.repair(), [])
        self.assertFalse(self.path.exists())

    def test_a_repair_is_skipped_while_another_copy_holds_the_lock(self):
        # Finding a04-3: the read-modify-write was unlocked, so the pre-Caja
        # copy and the watcher could silently revert each other's positions
        # (or Caja's own writes). The pass must skip while the lock is held.
        import fcntl
        self.path.write_text('[share]\ncaja-icon-position=9000,4000\n', encoding='utf-8')
        lock_path = self.path.parent / (self.path.name + '.lock')
        with open(lock_path, 'w', encoding='utf-8') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.assertEqual(self.repair(), [],
                             'a repair rewrote the metadata while the lock was held')
            self.assertEqual(self.path.read_text(encoding='utf-8'),
                             '[share]\ncaja-icon-position=9000,4000\n',
                             'the metadata was rewritten while the lock was held')
        # Once the lock is released the same repair must go through.
        self.assertEqual(self.repair(), ['share'])

    def test_the_monitor_event_router_names_only_the_changed_file(self):
        # Finding a04-4: the watcher must repair the file the directory
        # monitor names - the shared Caja metadata for events inside the
        # config directory, the named file itself everywhere else - and must
        # never fall back to rescanning the whole desktop for one change.
        config = self.path.parent / ".config"
        caja = config / "caja"

        class FakeFile:
            def __init__(self, path):
                self._path = path

            def get_path(self):
                return self._path

        self.assertEqual(
            REPAIR["watched_icon_target"](FakeFile(str(caja / "desktop-metadata")), config),
            "metadata")
        self.assertEqual(
            REPAIR["watched_icon_target"](FakeFile("/home/user/Desktop/a.txt"), config),
            "/home/user/Desktop/a.txt")
        self.assertIsNone(REPAIR["watched_icon_target"](None, config))
        for noise in ("desktop-metadata.lock", "accels", ".desktop-metadata.x1"):
            self.assertIs(
                REPAIR["watched_icon_target"](FakeFile(str(caja / noise)), config),
                REPAIR["IGNORED"], noise)

    def test_a_pass_that_changes_nothing_is_no_change_in_the_watched_directory(self):
        # Issue #610: the pass opened its lock file for writing inside the
        # directory the watcher monitors, so every pass caused the next one
        # and started xrandr and xprop every two seconds for ever.
        self.path.write_text('[home]\ncaja-icon-position=10,10\n', encoding='utf-8')
        self.assertEqual(self.repair(), [])     # creates the lock file
        libc = ctypes.CDLL(None, use_errno=True)
        in_modify, in_attrib, in_close_write = 0x2, 0x4, 0x8
        in_moved, in_create, in_delete = 0xC0, 0x100, 0x200
        inotify = libc.inotify_init1(os.O_NONBLOCK | os.O_CLOEXEC)
        self.assertGreaterEqual(inotify, 0)
        try:
            self.assertGreaterEqual(libc.inotify_add_watch(
                inotify, os.fsencode(self.path.parent),
                in_modify | in_attrib | in_close_write | in_moved | in_create | in_delete), 0)
            self.assertEqual(self.repair(), [])
            with self.assertRaises(BlockingIOError):
                os.read(inotify, 4096)
        finally:
            os.close(inotify)

    def test_watcher_covers_desktop_files_and_caja_metadata(self):
        temporary = Path(self.path.parent)
        config = temporary / ".config"
        custom_desktop = temporary / "Work Surface"
        custom_desktop.mkdir()
        config.mkdir()
        (config / "user-dirs.dirs").write_text(
            'XDG_DESKTOP_DIR="$HOME/Work Surface"\n')
        old_home = os.environ.get("HOME")
        old_desktop = os.environ.pop("XDG_DESKTOP_DIR", None)
        try:
            os.environ["HOME"] = str(temporary)
            self.assertEqual(REPAIR['watched_directories'](config), (
                custom_desktop, config / "caja"))
        finally:
            if old_home is None:
                os.environ.pop("HOME", None)
            else:
                os.environ["HOME"] = old_home
            if old_desktop is not None:
                os.environ["XDG_DESKTOP_DIR"] = old_desktop


class GimpFlatpakLaunchTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.state = Path(temporary.name)
        self.log = self.state / 'arguments.json'
        real_flatpak = self.state / 'flatpak-real'
        real_flatpak.write_text(
            f'#!{sys.executable}\n'
            'import json, os, sys\n'
            'from pathlib import Path\n'
            'Path(os.environ["TEST_LOG"]).write_text(json.dumps({\n'
            '    "args": sys.argv[1:],\n'
            '    "environment": {name: os.environ.get(name) for name in\n'
            '        ("GTK_THEME", "GSK_RENDERER", "GDK_BACKEND")}\n'
            '}))\n'
            'print("application stdout")\n'
            'print("application stderr", file=sys.stderr)\n'
            'sys.exit(int(os.environ.get("TEST_EXIT", "0")))\n')
        real_flatpak.chmod(0o755)
        self.environment = dict(os.environ, HOME=str(self.state),
                                SPACED_FLATPAK_REAL=str(real_flatpak),
                                TEST_LOG=str(self.log))
        for name in ('GTK_THEME', 'GSK_RENDERER', 'GDK_BACKEND'):
            self.environment.pop(name, None)

    def launch(self, arguments):
        return subprocess.run(['bash', str(BIN / 'flatpak'), *arguments],
                              env=self.environment, capture_output=True,
                              text=True, timeout=10)

    def test_gimp_diagnostic_arguments_and_exit_status_pass_through(self):
        arguments = ['run', 'org.gimp.GIMP', '--new-instance', '--verbose',
                     '--stack-trace-mode=always', '/tmp/image with spaces.png']
        for status in (0, 139):
            with self.subTest(status=status):
                self.environment['TEST_EXIT'] = str(status)
                result = self.launch(arguments)
                self.assertEqual(result.returncode, status, result.stderr)
                self.assertEqual(result.stdout, 'application stdout\n')
                self.assertEqual(result.stderr, 'application stderr\n')
                recorded = json.loads(self.log.read_text())
                self.assertEqual(recorded['args'], arguments)
                self.assertEqual(recorded['environment'], {
                    'GTK_THEME': None, 'GSK_RENDERER': None, 'GDK_BACKEND': None})

    def test_gimp_launch_preserves_explicit_user_theme_and_backend(self):
        self.environment.update(GTK_THEME='Adwaita', GDK_BACKEND='x11')
        arguments = ['run', '--env=GTK_THEME=Adwaita', 'org.gimp.GIMP']
        result = self.launch(arguments)
        self.assertEqual(result.returncode, 0, result.stderr)
        recorded = json.loads(self.log.read_text())
        self.assertEqual(recorded['args'], arguments)
        self.assertEqual(recorded['environment'], {
            'GTK_THEME': 'Adwaita', 'GSK_RENDERER': None, 'GDK_BACKEND': 'x11'})


if __name__ == '__main__':
    unittest.main()
