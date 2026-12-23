"""A command installed into ~/.local/bin works in the next terminal, without editing any file (found on 12.26.3)."""
import os
import pathlib
import subprocess
import tempfile
import unittest

REPO = pathlib.Path(__file__).resolve().parents[1]
PROFILE = REPO / 'overlays/etc/profile.d/spaced-user-bin.sh'
XSESSION = REPO / 'overlays/etc/X11/Xsession.d/24spaced-user-bin'
SYSTEM = '/usr/local/bin:/usr/bin:/bin'


class UserBinPathTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = pathlib.Path(temp.name)

    def login(self, script, path=SYSTEM, uid=1000):
        fake = self.home / 'fake'
        fake.mkdir(exist_ok=True)
        (fake / 'id').write_text(f'#!/bin/sh\necho {uid}\n')
        (fake / 'id').chmod(0o755)
        text = script.read_text().replace('/etc/profile.d/spaced-user-bin.sh', str(PROFILE))
        out = subprocess.run(['sh', '-euc', f'{text}\nprintf %s "$PATH"'], capture_output=True, text=True, check=True,
                             env={'HOME': str(self.home), 'PATH': f'{fake}:{path}'})
        return out.stdout.removeprefix(f'{fake}:')

    def test_the_graphical_login_adds_the_folder_before_it_exists(self):
        self.assertFalse((self.home / '.local/bin').exists())
        self.assertEqual(self.login(XSESSION), f'{SYSTEM}:{self.home}/.local/bin')

    def test_a_command_installed_after_login_runs(self):
        path = self.login(XSESSION)
        tool = self.home / '.local/bin/claude'
        tool.parent.mkdir(parents=True)
        tool.write_text('#!/bin/sh\necho works\n')
        tool.chmod(0o755)
        out = subprocess.run(['bash', '--norc', '-c', 'claude'], capture_output=True, text=True,
                             env={'HOME': str(self.home), 'PATH': path})
        self.assertEqual(out.stdout, 'works\n')

    def test_it_is_added_once(self):
        already = f'{self.home}/.local/bin:{SYSTEM}'
        self.assertEqual(self.login(PROFILE, already), already)

    def test_root_gets_no_folder_a_user_can_write_to(self):
        self.assertEqual(self.login(PROFILE, uid=0), SYSTEM)

    def test_both_files_ship_in_the_settings_package(self):
        text = (REPO / 'scripts/iso/build-local-packages.sh').read_text()
        self.assertIn('    etc/X11/Xsession.d/24spaced-user-bin\n', text)
        self.assertIn('    etc/profile.d/spaced-user-bin.sh\n', text)


class TrayServiceTests(unittest.TestCase):
    def test_the_tray_starts_without_the_accessibility_bridge_and_ships(self):
        name = 'usr/local/share/dbus-1/services/org.mate.panel.applet.NotificationAreaAppletFactory.service'
        self.assertIn('Exec=/usr/bin/env NO_AT_BRIDGE=1 /usr/libexec/mate-panel/notification-area-applet',
                      (REPO / 'overlays' / name).read_text())
        self.assertIn(f'    {name}\n', (REPO / 'scripts/iso/build-local-packages.sh').read_text())


if __name__ == '__main__':
    unittest.main()
