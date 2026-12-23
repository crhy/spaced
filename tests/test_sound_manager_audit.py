"""Sound Manager findings of the audit that need a window: #536 to #539, #569, #571, #572."""
import os
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LIB = ROOT / 'overlays/usr/lib/spaced-linux'
SCRIPT = r"""
import dataclasses, importlib.util, sys
sys.path.insert(0, LIB)
spec = importlib.util.spec_from_file_location('app', LIB + '/spaced-sound-manager.py')
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
import spaced_sound
from gi.repository import Gtk

def widgets(w, kind):
    found = [w] if isinstance(w, kind) else []
    for child in (w.get_children() if isinstance(w, Gtk.Container) else ()):
        found += widgets(child, kind)
    return found

class Down(spaced_sound.FakeBackend):
    down = True
    def devices(self):
        if self.down: raise spaced_sound.BackendUnavailable('Connection refused')
        return super().devices()
    def profiles(self, raw): return []

started = []
down = Down()
app = m.SoundManager(down, m.resolve_palette('dark'), launcher=started.append)
page = app.stack.get_child_by_name('output')
labels = [b.get_label() for b in widgets(page, Gtk.Button)]
assert labels == ['Fix it for me'], labels
app._start_server()
assert started == [['pulseaudio', '--start']]
app._device_settings(None, 'x')
assert 'does not answer' in app._status_label.get_text()
down.down = False
app._reload()
assert app._status_label.get_text() == 'Sound is working'
assert len(widgets(app.stack.get_child_by_name('output'), Gtk.Scale)) == 1
assert not widgets(app.stack.get_child_by_name('advanced'), Gtk.ComboBoxText), 'made-up profiles'

backend = spaced_sound.FakeBackend()
devices = backend.devices()
loud = [dataclasses.replace(d, volume=130, levels=()) for d in devices]
backend.devices = lambda: loud
app = m.SoundManager(backend, m.resolve_palette('dark'))
page = app.stack.get_child_by_name('output')
assert widgets(page, Gtk.Scale)[0].get_value() == 130
assert not widgets(page, m.Meter), 'a meter without data'

only = [d for d in devices if not d.is_input][:1]
backend.devices = lambda: only
app._move_stream(None, {'name': 'x', 'kind': 'playing', 'route': only[0].friendly})
assert 'no other device' in app._status_label.get_text()

settings = Gtk.Settings.get_default()
seen = set()
settings.set_property('gtk-theme-name', 'Adwaita')
for dark in (False, True):
    settings.set_property('gtk-application-prefer-dark-theme', dark)
    seen.add(m.resolve_palette(None).bg)
app.set_palette(m.resolve_palette('light'))
assert app.pal == m.resolve_palette('light')
assert len(seen) == 2, 'the desktop theme is ignored'
print('OK')
"""


@unittest.skipUnless(shutil.which('xvfb-run'), 'no xvfb-run')
class WindowTests(unittest.TestCase):
    def test_the_window(self):
        result = subprocess.run(
            ['xvfb-run', '-a', sys.executable, '-c', f'LIB = {str(LIB)!r}\n' + SCRIPT],
            capture_output=True, text=True, timeout=90,
            env={**os.environ, 'NO_AT_BRIDGE': '1', 'GSETTINGS_BACKEND': 'memory',
                 'PYTHONDONTWRITEBYTECODE': '1'})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('OK', result.stdout)


if __name__ == '__main__':
    unittest.main()
