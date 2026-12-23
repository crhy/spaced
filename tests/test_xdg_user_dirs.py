"""The first-login user directories must follow the user's own config (a02-9).

A hard-coded English loop recreates a stray empty ~/Desktop after the user
moved it, and with HOME unset it targets /Desktop.
"""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

SCRIPT = (Path(__file__).resolve().parents[1]
          / 'overlays/etc/profile.d/spaced-xdg-user-dirs.sh')

BASH = shutil.which('bash')


def make_fakebin(root, real_mkdir=False):
    fakebin = root / 'bin'
    fakebin.mkdir()
    os.symlink(BASH, str(fakebin / 'bash'))
    (fakebin / 'id').write_text('#!/bin/sh\necho 1000\n')
    (fakebin / 'id').chmod(0o755)
    if real_mkdir:
        os.symlink(shutil.which('mkdir'), str(fakebin / 'mkdir'))
    else:
        mkdir_stub = fakebin / 'mkdir'
        mkdir_stub.write_text(
            '#!/bin/sh\n[ -n "${FAKE_MKDIR_LOG:-}" ] && '
            'printf "%s\\n" "$*" >> "$FAKE_MKDIR_LOG"\nexit 0\n')
        mkdir_stub.chmod(0o755)
    return fakebin


def run_script(fakebin, environment):
    return subprocess.run([str(fakebin / 'bash'), str(SCRIPT)], env=environment,
                          capture_output=True, text=True, timeout=20)


class XdgUserDirsTests(unittest.TestCase):
    def test_packaged_tool_is_used_and_nothing_is_created_by_hand(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        home = root / 'home'
        home.mkdir()
        fakebin = make_fakebin(root)
        tool = fakebin / 'xdg-user-dirs-update'
        tool.write_text('#!/bin/sh\nprintf "%s\\n" "$*" >> "$HOME/tool-calls"\nexit 0\n')
        tool.chmod(0o755)
        result = run_script(fakebin, {'PATH': str(fakebin), 'HOME': str(home)})
        self.assertEqual(result.returncode, 0, result.stderr)
        calls = home / 'tool-calls'
        self.assertTrue(calls.exists(), 'the packaged xdg-user-dirs-update was not used')
        self.assertEqual(calls.read_text().splitlines(), [''])
        self.assertEqual([entry.name for entry in home.iterdir() if entry.is_dir()], [])

    def test_without_the_tool_the_user_config_is_the_source_of_truth(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        home = root / 'home'
        (home / '.config').mkdir(parents=True)
        fakebin = make_fakebin(root, real_mkdir=True)
        (home / '.config/user-dirs.dirs').write_text(
            'XDG_MUSIC_DIR="$HOME/Tunes"\n'
            'XDG_DOWNLOAD_DIR="$HOME/Downloads"\n')
        result = run_script(fakebin, {'PATH': str(fakebin), 'HOME': str(home)})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((home / 'Tunes').is_dir())
        self.assertTrue((home / 'Downloads').is_dir())
        for hardcoded in ('Desktop', 'Documents', 'Music', 'Pictures', 'Videos'):
            self.assertFalse((home / hardcoded).exists(),
                             f'the hard-coded {hardcoded} name came back')

    def test_empty_home_never_targets_desktop(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        fakebin = make_fakebin(root)
        log = root / 'mkdir-calls'
        result = run_script(fakebin, {'PATH': str(fakebin),
                                      'FAKE_MKDIR_LOG': str(log),
                                      'XDG_CONFIG_HOME': str(root / 'config')})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(log.exists(),
                         'mkdir was called without HOME: '
                         + (repr(log.read_text()) if log.exists() else ''))


if __name__ == '__main__':
    unittest.main()