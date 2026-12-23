"""Regression coverage for GitHub issue #448.

The stock Calamares bootloader module installs to the path the partition page
records: a disk target gets the MBR, a partition target gets that partition's
sector 0, and grub-pc is never installed so debconf cannot redirect it. The
byte-level proof lives in the qemu harness (PARTITION_CHOICE_OK and
DISK_CHOICE_OK in proof.txt); these checks pin the repository configuration
the behaviour depends on.
"""

import re
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
CALAMRES = ROOT / 'overlays/etc/calamares'
SETTINGS = yaml.safe_load((CALAMRES / 'settings.conf').read_text())


class BootloaderLocationTests(unittest.TestCase):
    def sequence(self, kind):
        for block in SETTINGS['sequence']:
            if kind in block:
                return block[kind]
        self.fail('no %s sequence in settings.conf' % kind)

    def test_partition_page_lets_the_user_choose_the_install_location(self):
        shown = self.sequence('show')
        self.assertIn('partition', shown)
        self.assertLess(shown.index('partition'), shown.index('users'))

    def test_partition_runs_before_bootloader_so_install_path_is_recorded(self):
        executed = self.sequence('exec')
        self.assertIn('partition', executed)
        self.assertIn('bootloader', executed)
        self.assertLess(executed.index('partition'), executed.index('bootloader'))

    def test_no_custom_bootloader_module_or_instance_ships(self):
        self.assertFalse((CALAMRES / 'modules/bootloader.conf').exists())
        for instance in SETTINGS.get('instances', []):
            self.assertNotEqual(instance.get('module'), 'bootloader')

    def test_no_overlay_config_redirects_the_bootloader_install(self):
        pattern = re.compile(r'grub-install|install_devices|debconf|bootloader')
        for path in sorted(CALAMRES.rglob('*.conf')):
            if path == CALAMRES / 'settings.conf':
                continue
            self.assertIsNone(pattern.search(path.read_text()), path)

    def test_grub_pc_is_never_installed_so_debconf_cannot_redirect(self):
        pattern = re.compile(r'(?<![\w-])grub-pc(?![\w-])')
        for path in [ROOT / 'config/packages.yaml',
                     ROOT / 'config/runtime-defaults.yaml',
                     CALAMRES / 'modules/packages.conf']:
            self.assertIsNone(pattern.search(path.read_text()), path)

    def test_no_systemd_units_ship(self):
        units = [path for path in (ROOT / 'overlays').rglob('*')
                 if path.suffix in ('.service', '.timer', '.socket')]
        # D-Bus activation files share the ending; dbus-daemon itself reads them (#513).
        dbus = [path for path in units if path.parent.match('dbus-1/services')
                and '[D-BUS Service]' in path.read_text(encoding='utf-8')
                and 'Systemd' not in path.read_text(encoding='utf-8')]
        self.assertEqual([path for path in units if path not in dbus], [])