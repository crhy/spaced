"""Desktop findings of the audit: #521, #525, #540, #542, #548, #577, #578, #580 to #584, #590."""
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_theme_switcher_extras import SwitcherHarness

ROOT = Path(__file__).resolve().parents[1]
BIN = ROOT / 'overlays/usr/local/bin'
THEMER = ROOT / 'packages/spaced-themer'


class Harness(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.bin = self.root / 'bin'
        self.bin.mkdir()
        self.env = dict(os.environ, PATH=f'{self.bin}:/usr/bin:/bin', HOME=str(self.root),
                        LOG=str(self.root / 'log'))
        for name in ('XDG_CONFIG_HOME', 'XDG_DATA_HOME'):
            self.env.pop(name, None)

    def command(self, name, body):
        path = self.bin / name
        path.write_text('#!/bin/bash\n' + body + '\n')
        path.chmod(0o755)

    def run_script(self, *args, **env):
        return subprocess.run([str(a) for a in args], env=dict(self.env, **env),
                              capture_output=True, text=True, timeout=60)

    def log(self):
        path = self.root / 'log'
        return path.read_text() if path.exists() else ''


class FlatpakTests(Harness):
    def install(self, *args, uid=1000, long_list=False):
        extra = 'printf "%01048576d" 1' if long_list else ':'
        self.command('real', 'case $1 in remotes) touch "$HOME/queried"; echo flathub; '
                     + extra + ';; *) echo "$*" >> "$LOG";; esac')
        text = (BIN / 'flatpak').read_text()
        text = re.sub(r'(?m)^real_flatpak=.*$', f'real_flatpak={self.bin}/real', text)
        self.assertIn(f'{self.bin}/real', text)
        script = self.root / 'flatpak'
        script.write_text(text.replace('EUID', str(uid)))
        for name in ('update-desktop-database', 'xdg-desktop-menu'):
            self.command(name, 'exit 0')
        (self.root / 'queried').unlink(missing_ok=True)
        (self.root / 'log').unlink(missing_ok=True)
        result = self.run_script('bash', script, *args)
        self.assertEqual(result.returncode, 0, result.stderr)
        return self.log().strip()

    def test_flathub_installs_without_a_question(self):
        self.assertEqual(self.install('install', '-y', 'flathub', 'org.gnome.Characters'),
                         'install --user -y flathub org.gnome.Characters')
        self.assertEqual(self.install('install', 'flathub', 'org.a.B', uid=0),
                         'install --system flathub org.a.B')
        self.assertEqual(self.install('install', '-y', 'org.a.B'), 'install --user -y org.a.B')

    def test_existing_remote_at_start_of_long_list_is_not_added_again(self):
        # More than a pipe buffer follows the match. An early reader exit
        # gives the writer SIGPIPE and makes the pipeline fail under pipefail.
        self.assertEqual(self.install('install', 'flathub', 'org.a.B', long_list=True),
                         'install --user flathub org.a.B')

    def test_only_user_installs_check_per_user_remotes(self):
        for options in (('--system',), ('--installation=extra',),
                        ('--installation', 'extra'), ('--user',)):
            with self.subTest(options=options):
                args = ('install', *options, 'flathub', 'org.a.B')
                self.assertEqual(self.install(*args), ' '.join(args))
                self.assertEqual((self.root / 'queried').exists(), options == ('--user',))

    def test_an_explicit_or_unknown_place_is_left_alone(self):
        for args in (('install', '--system', 'flathub', 'org.a.B'),
                     ('install', '--installation=extra', 'flathub', 'org.a.B'),
                     ('install', 'my-remote', 'org.a.B'),
                     ('update', '-y')):
            self.assertEqual(self.install(*args), ' '.join(args))


class AppActionTests(Harness):
    def setUp(self):
        super().setUp()
        self.desktop = self.root / 'editor.desktop'
        self.command('zenity', 'echo "$*" > "$LOG"; [[ $1 != --question ]]')
        self.command('dpkg-query', 'echo "editor: $2"')
        self.command('flatpak', 'exit 0')

    def test_properties_ignore_secondary_action_fields(self):
        self.desktop.write_text('[Desktop Entry]\nName=Editor\nDBusActivatable=true\n'
                                '[Desktop Action New]\nName=New\nExec=editor --new\n'
                                'X-Flatpak=org.example.Other\n')
        self.run_script('bash', BIN / 'spaced-app-action', 'properties', self.desktop)
        self.assertIn('Command: Not declared', self.log())
        self.assertIn('Type: Debian package (editor)', self.log())
        self.assertIn('Name: Editor', self.log())


    def test_update_query_distinguishes_failure_from_no_updates(self):
        self.command('apt', 'echo "$LISTING"; exit "$STATUS"')
        self.command('flatpak', '[[ $1 == info ]] && exit 0; echo "$LISTING"; exit "$STATUS"')
        for key, match in (('', 'editor/stable 2 amd64'),
                           ('X-Flatpak=org.example.Editor', 'org.example.Editor')):
            self.desktop.write_text(f'[Desktop Entry]\nName=Editor\n{key}\n')
            for status, listing, expected in (
                    (1, '', '--error'), (1, match, '--error'),
                    (0, '', 'No update found'), (0, match, 'Update available')):
                with self.subTest(key=key, status=status, listing=listing):
                    result = self.run_script('bash', BIN / 'spaced-app-action',
                                             'check-updates', self.desktop,
                                             STATUS=str(status), LISTING=listing)
                    self.assertIn(expected, self.log())
                    if status:
                        self.assertNotEqual(result.returncode, 0)


class ChangeIconTests(Harness):
    def test_icon_and_launcher_use_the_same_data_home(self):
        desktop = self.root / 'editor.desktop'
        original = '[Desktop Entry]\nName=Editor\nIcon=old\n[Desktop Action New]\nIcon=new\n'
        desktop.write_text(original)
        image = self.root / 'custom icon.svg'
        image.write_text('<svg/>')
        self.command('zenity', 'if [[ $1 == --file-selection ]]; then echo "$IMAGE"; fi')
        self.command('dpkg-query', 'exit 1')
        self.command('update-desktop-database', 'echo "$1" > "$LOG"')
        for location in ('custom data', ''):
            with self.subTest(location=location):
                data = self.root / (location or '.local/share')
                result = self.run_script('bash', BIN / 'spaced-app-action', 'change-icon',
                                         desktop, IMAGE=str(image),
                                         XDG_DATA_HOME=str(data) if location else '')
                self.assertEqual(result.returncode, 0, result.stderr)
                apps = data / 'applications'
                icon = data / 'icons/spaced-custom/editor.svg'
                self.assertEqual(self.log().strip(), str(apps))
                self.assertEqual(icon.read_bytes(), image.read_bytes())
                self.assertEqual((apps / desktop.name).read_text(),
                                 original.replace('Icon=old', f'Icon={icon}'))
                self.assertEqual(desktop.read_text(), original)


class UninstallTests(Harness):
    def uninstall(self, status, output=''):
        desktop = self.root / 'eom.desktop'
        desktop.write_text('[Desktop Entry]\nName=Eye of MATE\nExec=eom\n')
        self.command('dpkg-query', f'echo "eom: {desktop}"')
        self.command('zenity', 'echo "$*" >> "$LOG"')
        self.command('pkexec', f'echo "{output}"; exit {status}')
        self.run_script('bash', BIN / 'spaced-app-action', 'uninstall', desktop)
        return self.log()

    def test_the_result_is_always_shown(self):
        self.assertIn('was removed', self.uninstall(0))
        self.assertIn('could not be removed. Spaced Update: Refusing removal of a core',
                      self.uninstall(100, 'Spaced Update: Refusing removal of a core package'))

    def test_replaceable_apps_are_only_recommended(self):
        build = (ROOT / 'scripts/iso/build-local-packages.sh').read_text()
        code = build.split("DEBIAN/control\" <<'PY'\n", 1)[1].split('\nPY\n', 1)[0]
        control = self.root / 'control'
        control.write_text((ROOT / 'packages/spaced-meta/DEBIAN/control').read_text())
        subprocess.run([sys.executable, '-', str(ROOT), str(control)], input=code, text=True, check=True)
        fields = dict(line.split(': ', 1) for line in control.read_text().splitlines()
                      if re.match(r'[A-Z][\w-]*: ', line))
        depends = {item.split()[0] for item in fields['Depends'].split(', ')}
        recommends = {item.split()[0] for item in fields['Recommends'].split(', ')}
        self.assertLessEqual({'eom', 'pluma', 'atril', 'mate-calc', 'blueman'}, recommends)
        self.assertFalse((depends & recommends) - {'fonts-noto-cjk'})
        self.assertLessEqual({'mate-panel', 'lightdm', 'network-manager', 'cups', 'logrotate',
                              'linux-image-amd64'}, depends)


class WineTests(Harness):
    def enable(self, before):
        path = self.root / '.config/mimeapps.list'
        path.parent.mkdir(exist_ok=True)
        path.write_text(before)
        self.assertEqual(self.run_script('bash', BIN / 'spaced-wine-run', '--enable-mime').returncode, 0)
        return path.read_text()

    LINE = 'application/x-ms-dos-executable=spaced-wine-run.desktop\n'

    def test_the_line_goes_into_the_right_section(self):
        self.assertEqual(
            self.enable('[Default Applications]\ntext/plain=pluma.desktop\n\n'
                        '[Removed Associations]\n' + self.LINE + 'a/b=c.desktop\n'),
            '[Default Applications]\n' + self.LINE + 'text/plain=pluma.desktop\n\n'
            '[Removed Associations]\na/b=c.desktop\n')
        self.assertEqual(self.enable('[Added Associations]\na/b=c\n'),
                         '[Added Associations]\na/b=c\n[Default Applications]\n' + self.LINE)
        once = self.enable('')
        self.assertEqual(self.enable(once), once)


class WorkspacesTests(Harness):
    def test_turning_it_off_brings_every_file_back(self):
        store = self.root / '.local/share/spaced-workspaces/desktops/workspace-2'
        store.mkdir(parents=True)
        (store / 'letter.txt').write_text('x')
        (self.root / 'Desktop').mkdir()
        self.command('xdg-user-dir', f'echo {self.root}/Desktop')
        result = self.run_script(sys.executable, '-B', THEMER / 'usr/local/bin/spaced-themer', 'disable')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertTrue((self.root / 'Desktop/letter.txt').exists(), result.stderr)

    def test_the_default_conky_files_are_shipped(self):
        text = (THEMER / 'usr/local/bin/spaced-workspaces').read_text()
        paths = re.findall(r'(?m)^conky = (\S+)$', text)
        self.assertEqual(len(paths), 2)
        for path in paths:
            self.assertTrue((THEMER / path.lstrip('/')).is_file(), path)
        self.assertTrue(os.access(THEMER / 'DEBIAN/prerm', os.X_OK))


class LoginRepairTests(Harness):
    def test_repaired_applets_use_the_layouts_positions(self):
        repair = (BIN / 'spaced-first-login-repair').read_text()
        layout = next(ROOT.glob('overlays/**/spaced-linux.layout')).read_text()
        for name, factory in (('notification-area', 'NotificationArea'),
                              ('volume-control-applet', 'GvcApplet'), ('clock', 'ClockApplet')):
            section = next(part for part in layout.split('[Object ') if f'::{factory}' in part)
            position = re.search(r'(?m)^position=(\d+)', section).group(1)
            self.assertRegex(repair, rf"'{name}\|\w+::{factory}\|{position}\|true'")

    def test_the_pointer_is_repaired_once_only(self):
        self.command('gsettings', """
case "$*" in
  *"get org.mate.interface gtk-theme"*) echo "'Spaced-Clear'" ;;
  *cursor-theme*) [[ $1 == set ]] && echo "$*" >> "$LOG"; echo "'Adwaita'" ;;
  list-schemas) ;;
esac""")
        script = self.root / 'repair'
        script.write_text((BIN / 'spaced-first-login-repair').read_text()
                          .replace('/usr/lib/spaced-linux/', '/nonexistent/')
                          .replace('/usr/local/bin/', '/nonexistent/'))
        for _ in range(2):
            self.run_script('bash', script)
        self.assertEqual(self.log().count('set '), 1)


class DesktopIconTests(unittest.TestCase):
    def test_a_later_event_adds_to_the_waiting_ones(self):
        text = (BIN / 'spaced-desktop-icon-repair').read_text()
        watch = text.split('def watch(', 1)[1].split('def repair_once', 1)[0]
        self.assertIn('waiting.add(target)', watch)
        self.assertIn('if ALL in work:', watch)
        self.assertNotIn('settle_file', watch)


class SmallTests(Harness):
    def test_no_rustdesk_folders_without_rustdesk(self):
        import importlib.machinery
        import importlib.util
        loader = importlib.machinery.SourceFileLoader('palette_audit', str(BIN / 'spaced-theme-palette'))
        module = importlib.util.module_from_spec(importlib.util.spec_from_loader('palette_audit', loader))
        sys.dont_write_bytecode = True
        loader.exec_module(module)
        config = self.root / 'config'
        module.sync_rustdesk_theme(config, self.root, True)
        self.assertFalse(config.exists())
        self.assertFalse((self.root / '.var').exists())
        (config / 'RustDesk').mkdir(parents=True)
        module.sync_rustdesk_theme(config, self.root, True)
        self.assertIn('dark', (config / 'RustDesk/RustDesk_local.toml').read_text())

    def test_the_lock_line_does_not_silence_the_script(self):
        for name in ('spaced-theme-monitor', 'spaced-frame-scale-watch'):
            self.assertNotRegex((BIN / name).read_text(), r'(?m)^exec [0-9].*2>/dev/null')

    def test_the_lock_screen_picture_exists(self):
        override = next(ROOT.glob('overlays/**/90_spaced-linux.gschema.override')).read_text()
        section = override.split('[org.mate.screensaver]', 1)[1].split('\n[', 1)[0]
        picture = re.search(r"picture-filename='(.+)'", section).group(1)
        self.assertTrue((ROOT / 'overlays' / picture.lstrip('/')).exists(), picture)

    def test_the_wheel_grab_gives_the_keyboard_back(self):
        patch = (ROOT / 'patches/compiz-plugins-main/0001-ezoom-consume-smooth-scroll.patch').read_text()
        grab = patch.index('pushScreenGrab (s, None, "ezoom-wheel")')
        self.assertGreater(patch.index('XUngrabKeyboard'), grab)


class DockTests(SwitcherHarness):
    def test_only_the_dock_spaced_started_is_stopped(self):
        # issue #583
        script = self.script.read_text()
        function = script.split('stop_spaced_dock() {', 1)[1].split('\n}', 1)[0]
        (self.bin / 'pgrep').write_text(
            '#!/bin/bash\necho "101 cairo-dock -o"\n'
            'echo "103 cairo-dock --verbose -c -f -a -d $XDG_CONFIG_HOME/cairo-dock"\n'
            'echo "104 cairo-dock -c -f -a -d /tmp/custom"\n'
            'echo "105 cairo-dock -c -f -a -d $XDG_CONFIG_HOME/cairo-dock-android"\n'
            'echo "102 cairo-dock -c -f -a -d $XDG_CONFIG_HOME/cairo-dock"\n')
        result = subprocess.run(
            ['bash', '-c', 'kill() { echo "kill $*"; }\nstop_spaced_dock() {' + function + '\n}\nstop_spaced_dock'],
            env=self.env, capture_output=True, text=True)
        self.assertEqual(result.stdout, 'kill 105\nkill 102\n', result.stderr)
        self.assertNotIn('pkill -u "$(id -u)" -x cairo-dock', script)


if __name__ == '__main__':
    unittest.main()
