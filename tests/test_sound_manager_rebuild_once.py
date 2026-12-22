"""crhy/spaced#508: choosing a connector or a card profile rebuilds the pages
once. _reload() returned True, which GLib.idle_add reads as "call me again", so
the window rebuilt itself endlessly. The real window runs in a hidden display
with the built-in fake backend; no sound server is contacted."""
import os
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

LIB = Path(__file__).resolve().parents[1] / 'overlays/usr/lib/spaced-linux'

PROBE = '''
import importlib.util, sys
from types import SimpleNamespace
sys.dont_write_bytecode = True
sys.path.insert(0, sys.argv[1])
spec = importlib.util.spec_from_file_location('manager', sys.argv[1] + '/spaced-sound-manager.py')
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
import spaced_sound
from gi.repository import GLib, Gtk
app = m.SoundManager(spaced_sound.make_backend(fake=True), m.resolve_palette('dark'))
app.win.show_all()
rebuilds = []
reload_pages = app._reload
app._reload = lambda *args: (rebuilds.append(1), reload_pages())[1]
def wait(ms):
    GLib.timeout_add(ms, Gtk.main_quit, priority=GLib.PRIORITY_HIGH); Gtk.main()
wait(300)
device = next(d for d in app._devices() if len(d.ports) > 1)
other = 1
rebuilds.clear(); app._set_port(SimpleNamespace(get_active=lambda: other), device.raw); wait(700)
print('connector', len(rebuilds))
app.backend.profiles = lambda raw: [('a', 'A', True), ('b', 'B', False)]
app.backend.set_profile = lambda raw, name: None
rebuilds.clear(); app._set_profile(SimpleNamespace(get_active=lambda: 1), 'card'); wait(700)
print('profile', len(rebuilds))
'''


class RebuildOnceTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which('xvfb-run') and shutil.which('Xvfb'), 'requires Xvfb')
    def test_a_connector_or_profile_change_rebuilds_the_pages_once(self):
        result = subprocess.run(['xvfb-run', '-a', sys.executable, '-c', PROBE, str(LIB)],
                                env=dict(os.environ, NO_AT_BRIDGE='1', GDK_BACKEND='x11'),
                                text=True, capture_output=True, timeout=120)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.splitlines()[-2:], ['connector 1', 'profile 1'])


if __name__ == '__main__':
    unittest.main()
