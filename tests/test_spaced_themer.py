"""Issue #482 packaging: the spacedthemer component ships installed but OFF.

Logan's Spaced Workspaces (crhy/spacedthemer, discussion #411) themes each
Compiz cube face with its own wallpaper, conky, icons and pointer. It is
packaged as the optional ``spaced-themer`` component: installed into the image
but with no autostart entry until it is enabled. The ``spaced-themer`` CLI
(enable/disable/status) creates or removes the single XDG autostart entry,
byte-for-byte the one the settings window's "Start at login" switch writes, so
the component stays sysvinit-safe and never reaches for an init system.

This builds the package in a scratch directory and checks that the payload
lands where it should, that the default state is off, and that enabling
creates only the XDG autostart entry while disabling removes it again.
"""
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PKG = ROOT / 'packages/spaced-themer'
CLI = PKG / 'usr/local/bin/spaced-themer'
EXPECTED_FILES = (
    'usr/local/bin/spaced-themer',
    'usr/local/bin/spaced-workspaces',
    'usr/local/bin/spaced-workspaces-settings',
    'usr/share/applications/spaced-workspaces-settings.desktop',
    'usr/share/spaced-themer/conky/clock.conkyrc',
    'usr/share/spaced-themer/conky/system.conkyrc',
)


class SpacedThemerPackageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if shutil.which('dpkg-deb') is None:
            raise unittest.SkipTest('dpkg-deb is not installed')
        cls._tmp = tempfile.TemporaryDirectory(prefix='spaced-themer-')
        tmp = Path(cls._tmp.name)
        stage = tmp / 'pkg'
        shutil.copytree(PKG, stage)
        cls.deb = str(tmp / 'spaced-themer_1.6.0_all.deb')
        subprocess.run(['dpkg-deb', '--build', str(stage), cls.deb],
                       check=True, capture_output=True)

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def _listing(self):
        return subprocess.run(['dpkg-deb', '-c', self.deb],
                              check=True, capture_output=True,
                              text=True).stdout

    def test_package_builds_and_lands_every_file(self):
        listing = self._listing()
        for path in EXPECTED_FILES:
            self.assertIn('./' + path, listing, f'{path} missing from the package')
        control = subprocess.run(['dpkg-deb', '-f', self.deb, 'Package', 'Version'],
                                 check=True, capture_output=True, text=True).stdout
        self.assertIn('spaced-themer', control)
        self.assertIn('1.6.0', control)

    def test_default_is_off_no_autostart_or_init_script_ships(self):
        # The component installs but stays off: the package carries no XDG
        # autostart entry and no init script, so nothing starts it on install.
        listing = self._listing()
        self.assertNotIn('autostart', listing)
        self.assertNotIn('init.d', listing)

    def test_maintainer_script_is_executable(self):
        postinst = PKG / 'DEBIAN/postinst'
        self.assertTrue(postinst.stat().st_mode & 0o100,
                        'DEBIAN/postinst must be executable')

    def test_package_never_names_systemd(self):
        # Spaced is sysvinit-only and even naming systemd is unwelcome
        # (docs/notes/spaced-no-systemd.md): no shipped file may mention it.
        for path in sorted(PKG.rglob('*')):
            if not path.is_file():
                continue
            text = path.read_text(encoding='utf-8', errors='ignore')
            self.assertNotIn('systemd', text.lower(),
                             f'{path.relative_to(PKG)} names systemd')

    def _run_cli(self, config_home, *args):
        # disable brings desktop files back: never those of the person running this.
        env = dict(os.environ, XDG_CONFIG_HOME=str(config_home), HOME=str(self._tmp.name),
                   XDG_DATA_HOME=f'{self._tmp.name}/data')
        return subprocess.run(['python3', str(CLI), *args],
                              check=False, capture_output=True, text=True,
                              env=env)

    def test_enable_creates_only_the_xdg_autostart_entry(self):
        with tempfile.TemporaryDirectory(prefix='themer-cfg-') as cfg:
            cfg = Path(cfg)
            result = self._run_cli(cfg, 'enable')
            self.assertEqual(result.returncode, 0, result.stderr)
            created = sorted(p.relative_to(cfg).as_posix()
                             for p in cfg.rglob('*') if p.is_file())
            # Enabling writes exactly one file: the XDG autostart entry. It
            # does not seed a config or copy the conky samples.
            self.assertEqual(created, ['autostart/spaced-workspaces.desktop'])
            entry = (cfg / 'autostart/spaced-workspaces.desktop').read_text()
            self.assertIn('[Desktop Entry]', entry)
            self.assertIn('Exec=', entry)
            self.assertIn('spaced-workspaces', entry)

    def test_disable_removes_the_autostart_entry_and_leaves_nothing(self):
        with tempfile.TemporaryDirectory(prefix='themer-cfg-') as cfg:
            cfg = Path(cfg)
            self._run_cli(cfg, 'enable')
            entry = cfg / 'autostart/spaced-workspaces.desktop'
            self.assertTrue(entry.exists())
            result = self._run_cli(cfg, 'disable')
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertFalse(entry.exists())
            self.assertEqual([p for p in cfg.rglob('*') if p.is_file()], [])

    def test_every_default_config_wallpaper_is_shipped(self):
        # The vendored app's built-in default config (DEFAULT_CONFIG) points
        # every workspace at a wallpaper under /usr/share/backgrounds/spaced.
        # The ESA Euclid pictures were removed in 12.26.2 (rhY replaced them
        # with his own imagery), so a default that still names one leaves a
        # workspace with no picture (#482). Every path the shipped default
        # names must exist in the wallpaper tree spaced-wallpapers installs.
        text = (PKG / 'usr/local/bin/spaced-workspaces').read_text(encoding='utf-8')
        paths = re.findall(r'(?m)^wallpaper = (\S+)$', text)
        self.assertTrue(paths, 'no wallpaper lines found in the default config')
        root = ROOT / 'overlays' / 'usr/share/backgrounds/spaced'
        for path in paths:
            with self.subTest(wallpaper=path):
                self.assertTrue(path.startswith('/usr/share/backgrounds/spaced/'),
                                path)
                shipped = root / Path(path).name
                self.assertTrue(shipped.is_file(),
                                f'{path} is not shipped by spaced-wallpapers')

    def test_status_reflects_the_state(self):
        with tempfile.TemporaryDirectory(prefix='themer-cfg-') as cfg:
            cfg = Path(cfg)
            off = self._run_cli(cfg, 'status')
            self.assertIn('disabled', off.stdout)
            self.assertNotEqual(off.returncode, 0)
            self._run_cli(cfg, 'enable')
            on = self._run_cli(cfg, 'status')
            self.assertIn('enabled', on.stdout)
            self.assertEqual(on.returncode, 0)


if __name__ == '__main__':
    unittest.main()