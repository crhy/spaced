"""a09 F8: Spaced must not replace LightDM's package-owned conffiles.

A lightdm upgrade used to raise a conffile prompt for /etc/lightdm/lightdm.conf
because Spaced's overlay shipped its own version of that conffile. Answering
"install the maintainer's version" dropped the greeter session, the greeter
setup script and the MATE session. The Spaced keys now live in non-conffile
drop-ins, which dpkg never prompts about.
"""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
OVERLAYS = ROOT / 'overlays'


class LightdmDropinTests(unittest.TestCase):
    def test_the_package_owned_conffiles_are_not_shipped(self):
        for path in ('etc/lightdm/lightdm.conf', 'etc/lightdm/lightdm-gtk-greeter.conf'):
            self.assertFalse((OVERLAYS / path).exists(),
                             f'{path} is still shipped as a conffile; use a drop-in')

    def test_the_lightdm_dropin_carries_the_spaced_seat_keys(self):
        dropin = OVERLAYS / 'etc/lightdm/lightdm.conf.d/60-spaced-installed.conf'
        content = dropin.read_text()
        for key in ('greeter-session=lightdm-gtk-greeter',
                    'session-setup-script=/usr/local/sbin/spaced-lightdm-session-setup',
                    'user-session=mate'):
            self.assertIn(key, content, f'{key} is missing from the LightDM drop-in')

    def test_the_greeter_dropin_carries_the_spaced_greeter_keys(self):
        dropin = OVERLAYS / 'etc/lightdm/lightdm-gtk-greeter.conf.d/60-spaced-installed.conf'
        content = dropin.read_text()
        for key in ('theme-name=Spaced-Dark',
                    'default-user-image=/usr/share/pixmaps/spaced-medallion.png'):
            self.assertIn(key, content, f'{key} is missing from the greeter drop-in')


if __name__ == '__main__':
    unittest.main()