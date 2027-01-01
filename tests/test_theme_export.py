"""Flatpak apps and the desktop use one installed copy of every theme."""
import os
from pathlib import Path
import re
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
OVERLAY = ROOT / 'overlays'
DROP = OVERLAY / 'usr/lib/spaced-linux/spaced-drop-theme-copies'


class ThemeCopyTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.copies = self.root / 'data/themes'
        for theme in ('installed/Spaced-Clear', 'data/themes/Spaced-Clear', 'data/themes/My-Theme',
                      'data/themes/Spaced-Of-Mine'):
            (self.root / theme / 'gtk-3.0').mkdir(parents=True)

    def drop(self):
        env = dict(os.environ, HOME=str(self.root), XDG_DATA_HOME=str(self.root / 'data'),
                   SPACED_THEMES_ROOT=str(self.root / 'installed'))
        subprocess.run([str(DROP)], env=env, check=True, timeout=20)

    def test_the_old_copies_go_and_the_persons_own_themes_stay(self):
        (self.copies / '.spaced-export-stamp').write_text('1')
        self.drop()
        self.assertEqual(sorted(p.name for p in self.copies.iterdir()), ['My-Theme', 'Spaced-Of-Mine'])

    def test_without_the_stamp_nothing_is_touched(self):
        self.drop()
        self.assertTrue((self.copies / 'Spaced-Clear').is_dir())

    def test_the_copies_go_before_the_panel_starts_and_none_is_made(self):
        # The panel read an outdated copy at the first login after an update.
        hook = (OVERLAY / 'etc/X11/Xsession.d/40spaced-application-theming').read_text()
        self.assertIn('spaced-drop-theme-copies', hook)
        switcher = (OVERLAY / 'usr/local/bin/spaced-switch-theme').read_text()
        self.assertNotIn('rsync', switcher)

    def test_flatpak_gets_a_link_to_every_installed_theme(self):
        script = (ROOT / 'scripts/iso/build-local-packages.sh').read_text()
        loop = re.search(r'    for path in "\$ROOT"/overlays/usr/share/themes/Spaced-\*; do\n.*?\n    done\n',
                         script, re.DOTALL).group(0)
        stage = self.root / 'stage'
        stage.mkdir()
        subprocess.run(['bash', '-euc', loop], check=True, timeout=60,
                       env=dict(os.environ, ROOT=str(ROOT), stage=str(stage)))
        themes = sorted((OVERLAY / 'usr/share/themes').glob('Spaced-*'))
        self.assertGreater(len(themes), 16)
        for theme in themes:
            link = stage / f'var/lib/flatpak/extension/org.gtk.Gtk3theme.{theme.name}/x86_64/3.22'
            self.assertEqual(os.readlink(link), f'/usr/share/themes/{theme.name}/gtk-3.0')
            self.assertTrue((stage / os.readlink(link).lstrip('/') / 'gtk.css').is_file())


if __name__ == '__main__':
    unittest.main()
