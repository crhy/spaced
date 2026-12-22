"""The login autostart remote registration runs against a stubbed flatpak (a10-04).

tests/test_login_helpers.py counts the flatpak calls; these two pin the exact
remote-add command lines (bundled repo files) and the offline-machine outcome:
the back-off window exhausts, the failure is logged, and the helper exits 1.
"""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

HELPER = Path(__file__).resolve().parents[1] / 'overlays/usr/local/bin/spaced-enable-flatpak-remotes'
REMOTES_D = '/usr/share/flatpak/remotes.d'


class EnableFlatpakRemotesTests(unittest.TestCase):
    def remotes_sandbox(self, remotes='', add_fail='0'):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        fakebin = root / 'bin'
        fakebin.mkdir()
        flatpak = fakebin / 'flatpak'
        flatpak.write_text(
            '#!/bin/sh\n'
            'printf "%s\\n" "$*" >> "$HOME/calls"\n'
            'case "$1" in\n'
            '    remotes)\n'
            '        [ -n "${REMOTES:-}" ] && printf "%s\\n" $REMOTES\n'
            '        ;;\n'
            '    remote-add)\n'
            '        exit "${ADD_FAIL:-0}"\n'
            '        ;;\n'
            'esac\n'
            'exit 0\n')
        flatpak.chmod(0o755)
        sleep = fakebin / 'sleep'
        sleep.write_text('#!/bin/sh\nexit 0\n')
        sleep.chmod(0o755)
        logger = fakebin / 'logger'
        logger.write_text('#!/bin/sh\nprintf "%s\\n" "$*" >> "$HOME/logged"\n')
        logger.chmod(0o755)
        env = dict(os.environ, HOME=str(root), PATH=str(fakebin) + ':' + os.environ['PATH'],
                   SPACED_FLATPAK_REAL=str(flatpak), REMOTES=remotes, ADD_FAIL=add_fail)
        return root, env

    def test_missing_remotes_are_registered_with_the_bundled_repo_files(self):
        root, env = self.remotes_sandbox()
        result = subprocess.run(['bash', str(HELPER)], env=env, capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)
        calls = (root / 'calls').read_text().splitlines()
        self.assertIn(f'remote-add --user --if-not-exists flathub {REMOTES_D}/flathub.flatpakrepo', calls)
        self.assertIn(f'remote-add --user --if-not-exists spaced-github {REMOTES_D}/spaced-github.flatpakrepo', calls)

    def test_an_offline_machine_logs_the_failure_and_exits_nonzero(self):
        root, env = self.remotes_sandbox(add_fail='1')
        result = subprocess.run(['bash', str(HELPER)], env=env, capture_output=True, text=True, timeout=120)
        self.assertEqual(result.returncode, 1, result.stderr)
        logged = (root / 'logged').read_text()
        self.assertIn('could not be registered during login', logged)


if __name__ == '__main__':
    unittest.main()