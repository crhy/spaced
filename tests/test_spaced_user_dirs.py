"""The login user-dir loop follows the user's real directory names (ROADMAP a02-9)."""
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / 'overlays/etc/profile.d/spaced-xdg-user-dirs.sh'
ENGLISH_DIRS = ('Desktop', 'Documents', 'Downloads', 'Music', 'Pictures', 'Videos')
RENAMED_DIRS = ('Bureau', 'Telechargements', 'Musique')
USER_DIRS_FILE = (
    '# This file is written by xdg-user-dirs-update\n'
    'XDG_DESKTOP_DIR="$HOME/Bureau"\n'
    'XDG_DOWNLOAD_DIR="$HOME/Telechargements"\n'
    'XDG_MUSIC_DIR="$HOME/Musique"\n'
)


class SpacedUserDirsTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.bin = self.root / 'bin'
        self.bin.mkdir()

    def link_tools(self, names=('sh', 'mkdir')):
        for name in names:
            real = shutil.which(name)
            self.assertTrue(real, f'{name} not found on the host')
            (self.bin / name).symlink_to(real)

    def flag_mkdir(self):
        marker = self.root / 'mkdir-calls'
        marker.write_text('')
        stub = self.bin / 'mkdir'
        stub.write_text('#!/bin/sh\nprintf "%s\\n" "$@" >> "$MKER_MARKER"\n')
        stub.chmod(0o755)
        return marker

    def run_script(self, home=None, extra_env=None):
        env = {'PATH': str(self.bin)}
        if home is not None:
            env['HOME'] = str(home)
        if extra_env:
            env.update(extra_env)
        return subprocess.run(['sh', str(SCRIPT)], env=env, capture_output=True, text=True)

    def test_configured_dirs_used_and_no_stray_english_desktop(self):
        home = self.root / 'home'
        (home / '.config').mkdir(parents=True)
        (home / '.config' / 'user-dirs.dirs').write_text(USER_DIRS_FILE)
        (home / 'Bureau').mkdir()
        (home / 'Bureau' / 'keeps').write_text('user moved it here')
        tool = self.bin / 'xdg-user-dirs-update'
        tool.write_text('#!/bin/sh\nmkdir -p "$HOME/Bureau" "$HOME/Telechargements" "$HOME/Musique"\n')
        tool.chmod(0o755)
        self.link_tools()
        result = self.run_script(home)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((home / 'Bureau' / 'keeps').read_text(), 'user moved it here')
        for name in RENAMED_DIRS:
            self.assertTrue((home / name).is_dir(), name)
        for name in ENGLISH_DIRS:
            self.assertFalse((home / name).exists(), name)

    def test_user_dirs_file_parsed_without_the_tool(self):
        home = self.root / 'home'
        (home / '.config').mkdir(parents=True)
        (home / '.config' / 'user-dirs.dirs').write_text(USER_DIRS_FILE)
        self.link_tools()
        result = self.run_script(home)
        self.assertEqual(result.returncode, 0, result.stderr)
        for name in RENAMED_DIRS:
            self.assertTrue((home / name).is_dir(), name)
        for name in ENGLISH_DIRS:
            self.assertFalse((home / name).exists(), name)

    def test_english_fallback_without_config_or_tool(self):
        home = self.root / 'home'
        home.mkdir()
        self.link_tools()
        result = self.run_script(home)
        self.assertEqual(result.returncode, 0, result.stderr)
        for name in ENGLISH_DIRS:
            self.assertTrue((home / name).is_dir(), name)

    def test_no_mkdir_without_home(self):
        self.link_tools(('sh',))
        marker = self.flag_mkdir()
        for home in (None, ''):
            with self.subTest(home=home):
                result = self.run_script(home, {'MKER_MARKER': str(marker)})
                self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(marker.read_text(), '')

    def test_second_run_creates_nothing(self):
        home = self.root / 'home'
        home.mkdir()
        self.link_tools()
        first = self.run_script(home)
        self.assertEqual(first.returncode, 0, first.stderr)
        before = sorted(path.name for path in home.iterdir())
        second = self.run_script(home)
        self.assertEqual(second.returncode, 0, second.stderr)
        after = sorted(path.name for path in home.iterdir())
        self.assertEqual(before, sorted(ENGLISH_DIRS))
        self.assertEqual(before, after)


if __name__ == '__main__':
    unittest.main()