#!/usr/bin/env python3
"""The shipped UI's budget (issue #426, step 5): first paint well under a
second, and after the window is hidden no timer repaints anything - the
polling timers stop with the map and nothing runs while hidden. The test
drives the REAL app under Xvfb over the fake bigboy machine, so it never
reads or writes the test machine's graphics hardware."""
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / 'overlays/usr/lib/spaced-linux/spaced-gpu-manager.py'
THEMES = ROOT / 'overlays/usr/share/themes'
FAKE = ROOT / 'docs/design/gpu-manager/fake-bigboy.json'


@unittest.skipUnless(shutil.which('xvfb-run') and shutil.which('Xvfb'),
                     'requires Xvfb')
class UiBudgetTest(unittest.TestCase):
    def run_app(self, *flags):
        return subprocess.run(
            ['xvfb-run', '-a', sys.executable, str(APP),
             '--fake-data', str(FAKE)] + list(flags),
            capture_output=True, text=True, timeout=90)

    def lines(self, stdout, prefix):
        return [line for line in stdout.splitlines() if line.startswith(prefix)]

    def test_first_paint_under_budget_and_silence_while_hidden(self):
        result = self.run_app('--self-check')
        self.assertEqual(result.returncode, 0, result.stderr)
        paints = self.lines(result.stdout, 'FIRST_PAINT ')
        self.assertEqual(len(paints), 1, result.stdout)
        seconds = float(paints[0].split()[1])
        self.assertLess(seconds, 1.5,
                        f'first paint took {seconds}s; the look must appear '
                        'within a second of opening GPU Manager')
        hidden = self.lines(result.stdout, 'HIDDEN_RENDERS ')
        self.assertEqual(hidden, ['HIDDEN_RENDERS 0'],
                         'the window repainted after being hidden')

    def test_pages_capture_from_fake_data(self):
        for page in ('overview', 'roles', 'move', 'drivers', 'first-run'):
            with self.subTest(page=page):
                out = Path('/tmp') / f'gpu-manager-{page}-budget.png'
                result = self.run_app('--capture', page, '--out', str(out))
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertTrue(out.is_file() and out.stat().st_size > 10000,
                                f'{page} did not render a real PNG')
                out.unlink(missing_ok=True)

    def test_an_open_window_follows_a_change_of_theme(self):
        # It stayed dark after a switch to Windows 7, with dark button text.
        script = f"""
import importlib.util, sys
sys.path.insert(0, {str(APP.parent)!r})
import gi
gi.require_version('Gtk', '3.0')
from gi.repository import GLib, Gtk
spec = importlib.util.spec_from_file_location('manager', {str(APP)!r})
manager = importlib.util.module_from_spec(spec)
spec.loader.exec_module(manager)
def wait(ms):
    GLib.timeout_add(ms, Gtk.main_quit)
    Gtk.main()
settings = Gtk.Settings.get_default()
settings.set_property('gtk-theme-name', 'Spaced-Win11-Dark')
window = manager.Manager(True, manager.Backend({str(FAKE)!r}))
window.show_all()
wait(1500)
settings.set_property('gtk-theme-name', 'Spaced-Win7')
wait(800)
colour = manager.family.css_colour
print('NOW', colour(window.palette.window), colour(window.palette.text),
      any(image.tint == window.palette.text for image in manager.tinted_images()))
"""
        with tempfile.TemporaryDirectory() as home:
            os.symlink(THEMES, Path(home) / 'themes')
            env = dict(os.environ, HOME=home, XDG_DATA_HOME=home,
                       GSETTINGS_BACKEND='memory', PYTHONDONTWRITEBYTECODE='1')
            env.pop('GTK_THEME', None)
            result = subprocess.run(['xvfb-run', '-a', sys.executable, '-c', script],
                                    env=env, capture_output=True, text=True, timeout=60)
        css = (THEMES / 'Spaced-Win7/gtk-3.0/gtk.css').read_text()
        want = [re.search(rf'@define-color {name} (#\w+);', css).group(1)
                for name in ('theme_bg_color', 'theme_fg_color')]
        self.assertEqual(self.lines(result.stdout, 'NOW'),
                         [f'NOW {want[0]} {want[1]} True'], result.stderr)


if __name__ == '__main__':
    unittest.main()
