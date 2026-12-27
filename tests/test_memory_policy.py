"""The image must ship a memory configuration for small machines (a09 F9).

A 4 GB machine running MATE, Compiz and the always-on Spaced daemons
otherwise gets stock kernel behaviour: no swap bias, no compressed swap
and no low-memory killer, so the OOM killer picks victims at random.
"""
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class MemoryPolicyTests(unittest.TestCase):
    def test_small_machine_memory_configuration_is_shipped(self):
        conf = ROOT / 'overlays/etc/sysctl.d/70-spaced-memory.conf'
        self.assertTrue(conf.is_file(),
                        'no memory sysctl configuration for 4 GB machines')
        self.assertIn('vm.swappiness', conf.read_text(encoding='utf-8'))
        self.assertIn('vm.compaction_proactiveness = 0', conf.read_text(encoding='utf-8'))

    def test_compressed_swap_and_low_memory_killer_ship_with_the_image(self):
        packages = (ROOT / 'config/packages.yaml').read_text(encoding='utf-8')
        self.assertIn('zram-tools', packages)
        self.assertIn('earlyoom', packages)

    def test_zramswap_starts_under_sysvinit(self):
        init = ROOT / 'overlays/etc/init.d/zramswap'
        self.assertTrue(init.is_file(),
                        'zram-tools ships only a systemd unit; sysvinit needs the wrapper')
        text = init.read_text(encoding='utf-8')
        self.assertIn('/usr/sbin/zramswap', text)
        self.assertIn('### BEGIN INIT INFO', text)
        services_boot = (ROOT / 'scripts/iso/configure.d/50-services-boot.sh'
                         ).read_text(encoding='utf-8')
        self.assertIn('update-rc.d zramswap', services_boot)

    def test_the_memory_files_reach_installed_systems(self):
        builder = (ROOT / 'scripts/iso/build-local-packages.sh'
                   ).read_text(encoding='utf-8')
        self.assertIn('etc/sysctl.d/70-spaced-memory.conf', builder)
        self.assertIn('etc/init.d/zramswap', builder)

    def test_every_icon_theme_gets_its_cache(self):
        # live-build deletes them all; a desktop without Papirus's cache needs
        # 26 MB more in every GTK program (#610).
        hook = (ROOT / 'scripts/iso/configure.d/40-desktop-cleanup.sh').read_text(encoding='utf-8')
        self.assertIn('for icon_theme in /usr/share/icons/*; do', hook)
        postinst = (ROOT / 'packages/spaced-themes/DEBIAN/postinst').read_text(encoding='utf-8')
        for theme in ('Papirus', 'Papirus-Dark', 'Papirus-Light', 'Adwaita', 'hicolor', 'mate'):
            self.assertRegex(postinst, rf'for theme in [^\n]*\b{theme}\b')


if __name__ == '__main__':
    unittest.main()