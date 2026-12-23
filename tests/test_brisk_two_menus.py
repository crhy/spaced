"""Brisk Menu with two menus in one panel process (issue #595).

The panel hosts one Brisk Menu per Menu button in one process, and each Menu
fills itself from its own apps backend. The backend used to keep one global
instance between them, so both loads filled the second Menu and the first
stayed empty until the panel was restarted. The harness in
tests/brisk-two-menus.c builds two apps backends - one per Menu - in a single
process on a private screen and bus with a throwaway HOME, reloads both menus
through a desktop-file change, removes one, and demands the remaining menu
stays full and keeps updating. It fails on the package before
patches/brisk-menu/0004-per-instance-apps-backend.patch.
"""
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
HARNESS = REPO / 'tests' / 'brisk-two-menus.c'
PREPARE = REPO / 'scripts' / 'iso' / 'build-brisk-menu.sh'
PREPARED = REPO / 'build' / 'brisk-menu' / 'prepared-source'
NEEDED = ('xvfb-run', 'dbus-run-session', 'meson', 'ninja', 'cc', 'apt-get', 'dpkg')

MENU_HEADER = ('<!DOCTYPE Menu PUBLIC "-//freedesktop//DTD Menu 1.0//EN"\n'
               '  "http://www.freedesktop.org/Standards/menu-spec/menu-1.0.dtd">\n')

MENUS = {
    'mate-applications.menu': MENU_HEADER + (
        '<Menu>\n  <Name>mate-applications</Name>\n'
        '  <Directory>accessories.menu</Directory>\n'
        '  <Directory>internet.menu</Directory>\n</Menu>\n'),
    'accessories.menu': (
        '<Menu>\n  <Name>Accessories</Name>\n'
        '  <App>brisk-base-a.desktop</App>\n'
        '  <App>brisk-base-b.desktop</App>\n</Menu>\n'),
    'internet.menu': (
        '<Menu>\n  <Name>Internet</Name>\n'
        '  <App>brisk-base-c.desktop</App>\n</Menu>\n'),
    'mate-settings.menu': MENU_HEADER + (
        '<Menu>\n  <Name>mate-settings</Name>\n'
        '  <Directory>settings.menu</Directory>\n</Menu>\n'),
    'settings.menu': (
        '<Menu>\n  <Name>Control Center</Name>\n'
        '  <App>brisk-base-c.desktop</App>\n</Menu>\n'),
}

DESKTOP = ('[Desktop Entry]\nType=Application\nName={name}\nExec=/bin/true\n')

MESON_SNIPPET = """
two_menus_harness = executable(
    'brisk-two-menus',
    sources: ['brisk-two-menus.c'],
    dependencies: mate_applet_dependencies,
    include_directories: [config_h_dir],
    install: false,
)
"""


def schemas():
    return subprocess.run(['gsettings', 'list-schemas'], capture_output=True, text=True).stdout


def dev_deps(env, temp):
    """The MATE build headers a bare host lacks, unpacked without root."""
    prefix = Path(temp) / 'devdeps'
    pkgdir = prefix / 'usr/lib/x86_64-linux-gnu/pkgconfig'
    env['PKG_CONFIG_PATH'] = str(pkgdir)
    if subprocess.run(['pkg-config', '--exists', 'libmatepanelapplet-4.0'],
                      env=env, capture_output=True).returncode == 0:
        return env
    debs = Path(temp) / 'debs'
    debs.mkdir()
    subprocess.run(['apt-get', 'download', 'libmate-panel-applet-dev', 'libmate-menu-dev',
                    'libnotify-dev'], cwd=debs, env=env, check=True, capture_output=True)
    for deb in sorted(debs.glob('*.deb')):
        subprocess.run(['dpkg', '-x', str(deb), str(prefix)], env=env, check=True,
                       capture_output=True)
    for pc in pkgdir.glob('*.pc'):
        pc.write_text(pc.read_text().replace('prefix=/usr', f'prefix={prefix}/usr'))
    system_lib = Path('/usr/lib/x86_64-linux-gnu')
    libdir = prefix / 'usr/lib/x86_64-linux-gnu'
    for stem in ('libmate-menu', 'libmate-panel-applet-4', 'libnotify'):
        runtime = sorted(system_lib.glob(f'{stem}.so.*'))[-1]
        link = libdir / f'{stem}.so'
        link.unlink(missing_ok=True)
        link.symlink_to(runtime)
    return env


@unittest.skipUnless(all(map(shutil.which, NEEDED)) and 'com.solus-project.brisk-menu' in schemas()
                     and os.geteuid() != 0, 'needs a MATE desktop and a build toolchain')
class TwoMenusTests(unittest.TestCase):
    def test_both_menus_fill_and_survive_removal(self):
        with tempfile.TemporaryDirectory(prefix='brisk-two-menus-') as temp:
            home = Path(temp)
            apps = home / '.local' / 'share' / 'applications'
            apps.mkdir(parents=True)
            for name, text in MENUS.items():
                (apps / name).write_text(text)
            for name in ('brisk-base-a', 'brisk-base-b', 'brisk-base-c'):
                (apps / f'{name}.desktop').write_text(DESKTOP.format(name=name))

            # Build with the real HOME so the user-site meson finds mesonbuild;
            # only the harness run looks at the throwaway HOME.
            env = {k: v for k, v in os.environ.items()
                   if not k.startswith('XDG_') and k not in ('DISPLAY', 'DBUS_SESSION_BUS_ADDRESS')}
            os.mkdir(f'{temp}/run', 0o700)

            subprocess.run([str(PREPARE), '--prepare-only'], env=env, check=True,
                           capture_output=True, text=True, timeout=300)
            source = Path(PREPARED.read_text().strip())
            shutil.copy(HARNESS, source / 'src' / 'mate-applet' / 'brisk-two-menus.c')
            meson = source / 'src' / 'mate-applet' / 'meson.build'
            meson.write_text(meson.read_text() + MESON_SNIPPET)

            env = dev_deps(env, temp)
            subprocess.run(['meson', 'setup', 'obj'], cwd=source, env=env, check=True,
                           capture_output=True, text=True, timeout=300)
            subprocess.run(['ninja', '-C', 'obj', 'src/mate-applet/brisk-two-menus'], cwd=source,
                           env=env, check=True, capture_output=True, text=True, timeout=600)

            run_env = dict(env, HOME=temp, XDG_RUNTIME_DIR=f'{temp}/run',
                           GSETTINGS_BACKEND='keyfile', NO_AT_BRIDGE='1')
            harness = source / 'obj' / 'src' / 'mate-applet' / 'brisk-two-menus'
            result = subprocess.run(
                ['xvfb-run', '-a', '-s', '-screen 0 1024x768x24', 'dbus-run-session', '--',
                 str(harness)], env=run_env, capture_output=True, text=True, timeout=120)
            self.assertEqual(result.returncode, 0, (result.stdout + result.stderr)[-3000:])
            self.assertIn('TWO-MENUS OK', result.stdout)
            self.assertNotIn('CRITICAL', result.stderr)


if __name__ == '__main__':
    unittest.main()