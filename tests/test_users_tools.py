"""Issues #592 (advice on the installer's Users page) and #593 (Users in Control Center)."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CALAMARES = ROOT / 'overlays/etc/calamares'


class UsersTests(unittest.TestCase):
    def test_the_advice_picture_is_shown_and_password_rules_still_apply(self):
        style = (CALAMARES / 'branding/spaced/stylesheet.qss').read_text()
        picture = re.search(r'image: url\((/etc/calamares/\S+)\)', style).group(1)
        self.assertTrue((ROOT / 'overlays' / picture.lstrip('/')).is_file())
        self.assertIn('qproperty-enabled: false', style)
        users = (CALAMARES / 'modules/users.conf').read_text()
        self.assertIn('\nallowWeakPasswords: true\nallowWeakPasswordsDefault: false\n', users)

    def test_users_is_installed_and_listed_in_control_center(self):
        self.assertIn('  - mate-user-admin\n', (ROOT / 'config/packages.yaml').read_text())
        entry = (ROOT / 'overlays/usr/local/share/applications/mate-user-admin.desktop').read_text()
        self.assertRegex(entry, r'Categories=.*Settings;System;')
        self.assertIn('applications/mate-user-admin.desktop',
                      (ROOT / 'scripts/iso/build-local-packages.sh').read_text())


if __name__ == '__main__':
    unittest.main()
