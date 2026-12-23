"""scripts/vm/footprint/install.sh replays the installer's own steps for the soak, boot and footprint rigs.

For 12.26.4 the installer started to create the initramfs (-c) while the copy still updated one that was
not there (-u): the rig's disk stopped with a kernel panic.
"""
import re
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
MODULES = ROOT / 'overlays/etc/calamares/modules'
INSTALL = ROOT / 'scripts/vm/footprint/install.sh'


class MirrorTests(unittest.TestCase):
    def setUp(self):
        # '"'"' is how a quote is written inside the single-quoted chroot scripts.
        self.lines = [line.strip().strip("'").strip() for line in
                      INSTALL.read_text().replace("'\"'\"'", "\0").splitlines()]
        self.lines = [re.sub(r"^chroot_target '", '', line).replace("\0", "'") for line in self.lines]

    def test_every_hook_line_is_replayed_in_order(self):
        for name in ('spaced-firmware-prune', 'spaced-postinstall', 'spaced-cleanup'):
            script = yaml.safe_load((MODULES / f'shellprocess@{name}.conf').read_text())['script']
            places = []
            for command in script:
                with self.subTest(hook=name, command=command):
                    self.assertIn(command, self.lines)
                    places.append(self.lines.index(command))
            self.assertEqual(places, sorted(places), name)

    def test_the_same_packages_are_removed(self):
        conf = yaml.safe_load((MODULES / 'packages.conf').read_text())
        wanted = {name for step in conf['operations'] for name in step.get('remove', [])}
        removal = re.search(r'apt-get remove -y \\\n(.*?)"', INSTALL.read_text(), re.S).group(1)
        self.assertEqual(set(removal.replace('\\\n', ' ').split()), wanted)


if __name__ == '__main__':
    unittest.main()
