"""The no-tool fallback expands $HOME, ${HOME} and \040 in user-dirs.dirs.

s1264r8b: the ${HOME} form was matched with a stray backslash, so
"${HOME}/Docs" created a folder literally named ${HOME} in the working
directory instead of Docs in the home folder.
"""
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT = (Path(__file__).resolve().parents[1]
          / 'overlays/etc/profile.d/spaced-xdg-user-dirs.sh')

BASE_CONFIG = (
    'XDG_DESKTOP_DIR="$HOME/Desktop"\n'
    'XDG_DOCUMENTS_DIR="${HOME}/Docs"\n'
    'XDG_MUSIC_DIR="$HOME/My\\040Music"\n'
)

EXPECTED_HOME = ['.config', 'Desktop', 'Docs', 'My Music']


class FallbackHomeFormTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.home = self.root / 'home'
        (self.home / '.config').mkdir(parents=True)
        self.cwd = self.root / 'cwd'
        self.cwd.mkdir()
        self.fakebin = self.root / 'bin'
        self.fakebin.mkdir()
        os.symlink(shutil.which('mkdir'), str(self.fakebin / 'mkdir'))
        (self.fakebin / 'id').write_text('#!/bin/sh\necho 1000\n')
        (self.fakebin / 'id').chmod(0o755)

    def run_fallback(self, shell, config):
        (self.home / '.config/user-dirs.dirs').write_text(config)
        return subprocess.run(
            [shell, '-c', f'. {SCRIPT}'],
            env={'PATH': str(self.fakebin), 'HOME': str(self.home)},
            cwd=str(self.cwd), capture_output=True, text=True, timeout=20)

    def check_expansion(self, shell):
        result = self.run_fallback(shell, BASE_CONFIG)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(sorted(entry.name for entry in self.home.iterdir()),
                         EXPECTED_HOME)
        self.assertEqual([entry.name for entry in self.cwd.iterdir()], [])

    def test_bash_expands_all_home_forms(self):
        self.check_expansion(shutil.which('bash'))

    def test_dash_expands_all_home_forms(self):
        self.check_expansion(shutil.which('dash'))

    def test_absolute_path_without_a_home_form_is_created_as_written(self):
        config = BASE_CONFIG + f'XDG_DOWNLOAD_DIR="{self.root}/Downloads"\n'
        result = self.run_fallback(shutil.which('bash'), config)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((self.root / 'Downloads').is_dir())
        self.assertEqual(sorted(entry.name for entry in self.home.iterdir()),
                         EXPECTED_HOME)
        self.assertEqual([entry.name for entry in self.cwd.iterdir()], [])


if __name__ == '__main__':
    unittest.main()