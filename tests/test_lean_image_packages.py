"""Rows a07-08..a07-13: the lean desktop image carries no package that no
Spaced tool, test or user-facing feature needs.

Removed from config/packages.yaml, with the reason each row gives:
- xserver-xorg-video-all: a metapackage duplicating the five drivers already
  listed individually (a07-08); the explicit driver list stays.
- usbmuxd: a system daemon for iOS pairing nothing in the image uses (a07-09).
- xvfb: only the build host's tests need it, never the desktop image (a07-10).
- python3-packaging, python3-psutil, python3-xdg: nothing imports them, and
  they were pushed into spaced-meta's Depends (a07-11).
- htop: btop and nvtop already cover the monitors the gate requires (a07-12).
- git: no shipped script or desktop feature runs git on the image; it stays
  in the build host dependency set in dependency.json (a07-13).
"""
from pathlib import Path
import unittest

import yaml


ROOT = Path(__file__).resolve().parents[1]
PACKAGES = ROOT / 'config/packages.yaml'
MENU = ROOT / 'overlays/etc/skel/.config/menus/mate-applications.menu'

REMOVED = ('xserver-xorg-video-all', 'usbmuxd', 'xvfb', 'python3-packaging',
           'python3-psutil', 'python3-xdg', 'htop', 'git')
KEPT = ('btop', 'nvtop', 'xbase-clients',
        'xserver-xorg-video-amdgpu', 'xserver-xorg-video-ati',
        'xserver-xorg-video-radeon', 'xserver-xorg-video-intel',
        'xserver-xorg-video-nouveau', 'xserver-xorg-video-fbdev',
        'xserver-xorg-video-vesa', 'xserver-xorg-input-libinput')


def all_packages():
    groups = yaml.safe_load(PACKAGES.read_text(encoding='utf-8'))
    return {package.strip() for values in groups.values() for package in values}


class LeanImageListTests(unittest.TestCase):
    def test_bluetooth_has_a_graphical_device_manager(self):
        self.assertLessEqual({'bluez', 'bluez-tools', 'blueman',
                              'pulseaudio-module-bluetooth'}, all_packages())

    def test_the_removed_packages_are_gone(self):
        packages = all_packages()
        for package in REMOVED:
            self.assertNotIn(package, packages)

    def test_the_explicit_driver_list_and_monitors_stay(self):
        packages = all_packages()
        for package in KEPT:
            self.assertIn(package, packages)

    def test_the_menu_does_not_advertise_the_removed_htop(self):
        self.assertNotIn('htop.desktop', MENU.read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()