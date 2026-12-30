"""Count helper launches, including helpers that would immediately exit."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

BIN = Path(__file__).resolve().parents[1] / 'overlays/usr/local/bin'


class LoginLaunches(unittest.TestCase):
    def test_only_pending_helpers_start(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            state = home / '.config/spaced'
            state.mkdir(parents=True)
            for marker in ('first-login-repair-v5', 'cursor-repair-v1'):
                (state / marker).touch()
            apps = home / 'application state'
            apps.mkdir()
            env = dict(os.environ, HOME=tmp, SPACED_APP_STATE_DIR=str(apps),
                       XDG_CONFIG_HOME=str(home / 'config'))
            script = (BIN / 'spaced-first-login-repair').read_text().replace(
                '/usr/lib/spaced-linux/migrate-desktop.py', str(home / 'absent'))
            for name in ('flatpak-theme-migration', 'flatpak-app-env', 'freecad-flatpak-env'):
                stub = home / name
                stub.write_text(f'#!/bin/sh\necho {name}\n')
                stub.chmod(0o755)
                script = script.replace('/usr/local/bin/spaced-' + name, str(stub))

            def launches():
                return subprocess.check_output(['bash', '-c', script], env=env,
                                               text=True).splitlines()

            theme = ['flatpak-theme-migration']
            self.assertEqual(launches(), theme + ['flatpak-app-env', 'freecad-flatpak-env'])
            for name in ('flatpak-app-env', 'freecad-flatpak-env'):
                marker = name + '-11.26.3'
                self.assertIn(marker, (BIN / ('spaced-' + name)).read_text())
                (apps / marker).touch()
                self.assertEqual(launches(), theme + (['freecad-flatpak-env']
                                                      if name == 'flatpak-app-env' else []))
            marker = home / 'config/spaced/flatpak-theme-10.26.1'
            self.assertIn(marker.name, (BIN / 'spaced-flatpak-theme-migration').read_text())
            marker.parent.mkdir(parents=True)
            marker.touch()
            self.assertEqual(launches(), [])
            (apps / 'flatpak-app-env-11.26.3').unlink()
            self.assertEqual(launches(), ['flatpak-app-env'])
