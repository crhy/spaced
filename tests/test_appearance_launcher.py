"""Issue #608. Exercise the menu launcher without touching the user's session."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

SHARE = Path(__file__).resolve().parents[1] / 'overlays/usr'
NAME = 'mate-appearance-properties'


class AppearanceTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.launcher = self.root / NAME
        script = (SHARE / 'local/bin' / NAME).read_text()
        self.launcher.write_text(script.replace('/usr/bin/' + NAME, 'capplet'))
        self.launcher.chmod(0o755)
        for name, body in {
            'capplet': 'printf "start\\n"; printf "%s\\n" "$@"',
            'wmctrl': '''if [ "$1" = -lx ]; then
                echo "0x01 0 other.App host Appearance Preferences"
                echo "$WINDOW"
            else
                echo "$*"
                exit "$STATUS"
            fi''',
        }.items():
            stub = self.root / name
            stub.write_text('#!/bin/sh\n' + body + '\n')
            stub.chmod(0o755)

    def launch(self, *args, window=True, status=0):
        row = '0x02 3 mate-appearance-properties.Mate-appearance-properties host Apparence'
        env = dict(os.environ, DISPLAY=':99', PATH=f'{self.root}:/usr/bin:/bin',
                   WINDOW=row if window else '', STATUS=str(status))
        return subprocess.check_output([self.launcher, *args], env=env, text=True).splitlines()

    def test_menu_finds_the_class_even_with_a_translated_title(self):
        self.assertEqual(self.launch(), ['-i -a 0x02'])

    def test_missing_or_disappearing_window_starts_capplet(self):
        self.assertEqual(self.launch(window=False)[0], 'start')
        self.assertIn('start', self.launch(status=1))

    def test_page_and_file_requests_are_forwarded_intact(self):
        for args in (['--show-page=theme'], ['--install-theme', 'my theme.tar.gz'],
                     ['wall paper.jpg']):
            self.assertEqual(self.launch(*args), ['start', *args])

    def test_link_is_a_default_in_the_appearance_schema(self):
        override = (SHARE / 'share/glib-2.0/schemas/90_spaced-linux.gschema.override').read_text()
        self.assertIn("[org.mate.control-center.appearance]\n"
                      "more-themes-url='https://www.mate-look.org/browse?cat=135'", override)
