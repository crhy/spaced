"""spaced-mate-default-settings diverts two Debian init scripts (conffiles)
and installs its own wrappers in their place (#495 cups-browsed memory cap,
12.26 network-manager). dpkg unpacks a conffile as <path>.dpkg-new and only
moves it into place when the owning package is configured, so a diversion
added between the owner's unpack and configure renames nothing: the real
script is lost and the wrapper exits. That broke cups-browsed on the
12.26.3 ISO build (network-services gate: "cups-browsed is not running").
Pre-Depends makes dpkg configure the owner first."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PKG = ROOT / 'packages/spaced-mate-default-settings/DEBIAN'

# Diverted conffile -> the Debian package that owns it.
OWNERS = {
    '/etc/init.d/cups-browsed': 'cups-browsed',
    '/etc/init.d/network-manager': 'network-manager',
}


class ConffileDiversionTests(unittest.TestCase):
    def test_every_diverted_etc_file_has_its_owner_in_pre_depends(self):
        preinst = (PKG / 'preinst').read_text()
        diverted = re.findall(r'--rename --add (/etc/\S+)', preinst)
        self.assertTrue(diverted, 'expected the init-script diversions in preinst')
        control = (PKG / 'control').read_text()
        match = re.search(r'^Pre-Depends: (.+)$', control, re.M)
        self.assertIsNotNone(match, 'spaced-mate-default-settings needs Pre-Depends')
        pre = {name.strip().split()[0] for name in match.group(1).split(',')}
        for path in diverted:
            self.assertIn(path, OWNERS,
                          f'{path} is diverted: add its owning package to OWNERS and Pre-Depends')
            self.assertIn(OWNERS[path], pre,
                          f'{OWNERS[path]} must be in Pre-Depends (it owns the diverted {path})')


if __name__ == '__main__':
    unittest.main()
