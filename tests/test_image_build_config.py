"""Rows a07-05/a07-06/a07-07: the image build configuration must only carry
what the build actually reads, and the live installer must not wait longer
than the configuration advertises.

`config/iso.yaml` is read by scripts/check.sh for `version` and `iso_name`
only; the mirror, boot, password and installer keys were dead configuration
advertising a mirror the gate forbids for the build. The dead desktop and VM
spec files promised settings nothing reads. The live GRUB menu waited 8
seconds while the (dead) configuration advertised 5. The installed system waits
two seconds, five with another system in the menu (issue #610).
"""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
ISO_CONFIG = ROOT / 'config/iso.yaml'
GRUB_CFG = ROOT / 'live-build/config/bootloaders/grub-pc/grub.cfg'
DESKTOP_CONFIG = ROOT / 'config/desktop.yaml'
VM_SPEC_CONFIG = ROOT / 'config/vm-spec.yaml'


class IsoConfigTests(unittest.TestCase):
    def test_iso_yaml_carries_only_the_keys_the_gate_reads(self):
        text = ISO_CONFIG.read_text(encoding='utf-8')
        import yaml
        data = yaml.safe_load(text)
        self.assertEqual(set(data), {'iso_name', 'version'})

    def test_docs_point_at_the_real_build_mirror_configuration(self):
        mirrors = (ROOT / 'docs/user/MIRRORS.md').read_text(encoding='utf-8')
        self.assertNotIn('config/iso.yaml', mirrors)
        self.assertIn('live-build/auto/config', mirrors)
        xlibre = (ROOT / 'docs/dev/XLIBRE-OPT-IN-TEST-IMAGE.md').read_text(encoding='utf-8')
        self.assertNotIn('Keep `config/iso.yaml`', xlibre)


class LiveUserDocTests(unittest.TestCase):
    def test_live_user_doc_points_at_the_script_that_creates_the_user(self):
        doc = (ROOT / 'docs/troubleshooting/227-default-uid-gid.md').read_text(encoding='utf-8')
        self.assertNotIn('iso.yaml', doc)
        self.assertIn('30-live-user.sh', doc)


class GrubTimeoutTests(unittest.TestCase):
    def menu_time(self, menu):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp) / 'grub.cfg.new'
            cfg.write_text(menu)
            return subprocess.run([str(ROOT / 'overlays/etc/grub.d/99_spaced-menu-time')],
                                  env=dict(os.environ, SPACED_GRUB_NEW_CFG=str(cfg)),
                                  capture_output=True, text=True, check=True).stdout

    def test_the_installed_system_waits_two_seconds(self):
        text = (ROOT / 'overlays/etc/default/grub').read_text(encoding='utf-8')
        self.assertIn('\nGRUB_TIMEOUT=2\n', text)
        self.assertEqual(self.menu_time("menuentry 'Spaced Linux' --class gnu-linux {\n}\n"), '')

    def test_another_system_in_the_menu_gets_five_seconds(self):
        out = self.menu_time("menuentry 'Windows Boot Manager (on /dev/sda1)' --class windows "
                             "$menuentry_id_option 'osprober-efi-1234' {\n}\n")
        self.assertIn('set timeout=5', out)

    def test_live_grub_waits_five_seconds(self):
        text = GRUB_CFG.read_text(encoding='utf-8')
        self.assertIn('set timeout=5', text)
        self.assertNotIn('set timeout=8', text)


class DeadConfigTests(unittest.TestCase):
    def test_the_unread_desktop_and_vm_spec_files_are_gone(self):
        self.assertFalse(DESKTOP_CONFIG.exists())
        self.assertFalse(VM_SPEC_CONFIG.exists())

    def test_no_doc_claims_the_dead_files_still_matter(self):
        for name in ('docs/troubleshooting/desktop-app-integrations.md',
                     'docs/design/sound-manager/ARCHITECTURE.md',
                     'docs/design/sound-manager/TODAY.md'):
            text = (ROOT / name).read_text(encoding='utf-8')
            self.assertNotIn('desktop.yaml', text, name)
            self.assertNotIn('vm-spec.yaml', text, name)


if __name__ == '__main__':
    unittest.main()