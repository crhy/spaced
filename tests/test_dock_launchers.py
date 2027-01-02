"""The first icons of every dock and menu (#700), and the dock's Trash (#699)."""
import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

OVERLAY = Path(__file__).resolve().parents[1] / 'overlays'
DOCK = OVERLAY / 'usr/share/spaced-themes/cairo-dock'
OLD = ('01-files', '02-terminal', '03-calculator', '05-monitor')
NEW = ['00-brave', '01-files', '02-settings', '05-monitor', '06-welcome']


class FirstIcons(unittest.TestCase):
    def migrate(self, home):
        script = (OVERLAY / 'usr/local/bin/spaced-switch-theme').read_text()
        block = re.search(r'\n( +# 1\.27 changed the first icons.*?)        # Launchers only one', script, re.S).group(1)
        block = block.replace('/usr/share/spaced-themes', str(OVERLAY / 'usr/share/spaced-themes'))
        subprocess.run(['bash', '-euc', f'dock_config={home}\n{block}'], check=True)
        return sorted(p.stem for p in (home / 'current_theme/launchers').iterdir())

    def dock(self, home, names):
        launchers = Path(home) / 'current_theme/launchers'
        launchers.mkdir(parents=True)
        for name in names:
            (launchers / f'{name}.desktop').write_text('Exec=old\n')
        return Path(home)

    def test_the_menu_and_the_docks_start_with_the_same_five(self):
        shipped = sorted(p.stem for p in (DOCK / 'launchers').glob('*.desktop') if p.stem != '04-install')
        self.assertEqual(NEW, shipped)
        override = (OVERLAY / 'usr/share/glib-2.0/schemas/90_spaced-linux.gschema.override').read_text()
        self.assertEqual(['com.brave.Browser', 'caja-browser', 'matecc', 'org.spacedlinux.Monitor', 'spaced-welcome'],
                         re.findall(r"'([^']+)\.desktop'", re.search(r'^favourites=.*', override, re.M).group(0)))

    def test_an_unchanged_dock_gets_the_new_icons_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = self.dock(tmp, OLD)
            self.assertEqual(NEW, self.migrate(home))
            (home / 'current_theme/launchers/06-welcome.desktop').unlink()
            self.assertEqual(NEW[:-1], self.migrate(home))

    def test_a_changed_dock_stays(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(list(OLD[1:]), self.migrate(self.dock(tmp, OLD[1:])))

    def test_the_icon_positions_are_locked_once(self):
        """Unlocked, a click during which the finger moves a little opens nothing (#702)."""
        script = (OVERLAY / 'usr/local/bin/spaced-switch-theme').read_text()
        block = re.search(r'\n( +# An unlocked dock takes.*?)        # The button that taps', script, re.S).group(1)
        with tempfile.TemporaryDirectory() as tmp:
            conf = Path(tmp) / 'current_theme/cairo-dock.conf'
            conf.parent.mkdir()

            def switch():
                subprocess.run(['bash', '-euc', f'dock_config={tmp}\n{block}'], check=True)
                return conf.read_text()

            conf.write_text('[Accessibility]\nlock icons=false\nlock all=false\n')
            self.assertEqual('[Accessibility]\nlock icons=true\nlock all=false\n', switch())
            conf.write_text('lock icons=false\n')  # unlocked by the user
            self.assertEqual('lock icons=false\n', switch())

    def test_only_the_new_trash_window_gets_its_own_class(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            stubs = {
                'caja': 'echo "$*" > "$HOME/opened"',
                # Window 11 was open before; 22 appears after Caja has started.
                'xdotool': 'case $1 in search) echo 11; [ ! -e "$HOME/opened" ] || echo 22 ;; *) echo "$*" >> "$HOME/set" ;; esac'}
            for name, body in stubs.items():
                (home / name).write_text(f'#!/bin/sh\n{body}\n')
                (home / name).chmod(0o755)
            subprocess.run([str(OVERLAY / 'usr/lib/spaced-linux/spaced-open-trash')], check=True, timeout=20,
                           env={**os.environ, 'HOME': tmp, 'PATH': f'{tmp}:{os.environ["PATH"]}'})
            self.assertEqual('--no-desktop trash:///\n', (home / 'opened').read_text())
            self.assertEqual('set_window --class Caja-trash --classname caja-trash 22\n', (home / 'set').read_text())


if __name__ == '__main__':
    unittest.main()
