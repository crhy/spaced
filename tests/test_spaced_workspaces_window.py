"""The Spaced Workspaces window: family look, damaged settings, unsaved changes."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LIB = ROOT / 'overlays/usr/lib/spaced-linux'
APP = ROOT / 'packages/spaced-themer/usr/local/bin/spaced-workspaces-settings'
SCRIPT = """
import importlib.machinery, importlib.util, sys
if LIB: sys.path.insert(0, LIB)
loader = importlib.machinery.SourceFileLoader('ws', APP)
m = importlib.util.module_from_spec(importlib.util.spec_from_loader('ws', loader)); loader.exec_module(m)
assert bool(m.family) == bool(LIB) or not LIB
asked = []
m.SettingsWindow.tell = lambda self, title, text, *_: asked.append(title) or False
w = m.SettingsWindow()
while m.Gtk.events_pending(): m.Gtk.main_iteration()
assert any('could not be read' in a for a in asked), asked
broken = open(m.CONFIG_FILE + '.broken').read()
assert broken.startswith('oops'), 'the damaged file was not kept'
asked.clear()
assert w._on_close() is False and not asked, 'asks although nothing changed'
w.pages[0].on_enter.set_text('true')
assert w._on_close() is True and asked, 'unsaved changes are lost silently'
w.save()
asked.clear()
assert w._on_close() is False and not asked
assert m.style(m.Gtk.Box(), 'card').get_style_context().has_class('card')
print('WINDOW OK')
"""


@unittest.skipUnless(shutil.which('xvfb-run'), 'no xvfb-run')
class WindowTests(unittest.TestCase):
    def run_window(self, library):
        with tempfile.TemporaryDirectory() as temp:
            config = Path(temp) / 'c/spaced-workspaces/config.ini'
            config.parent.mkdir(parents=True)
            config.write_text('oops\n[general]\n')
            env = {**os.environ, 'HOME': temp, 'XDG_CONFIG_HOME': f'{temp}/c', 'XDG_DATA_HOME': f'{temp}/d',
                   'GSETTINGS_BACKEND': 'memory', 'NO_AT_BRIDGE': '1', 'PYTHONDONTWRITEBYTECODE': '1',
                   # The file chooser would start gvfs, whose network helper outlives the test.
                   'GIO_USE_VFS': 'local', 'GIO_USE_VOLUME_MONITOR': 'unix'}
            result = subprocess.run(
                ['xvfb-run', '-a', sys.executable, '-c',
                 f'LIB = {library!r}; APP = {str(APP)!r}\n' + SCRIPT],
                env=env, capture_output=True, text=True, timeout=90)
            self.assertEqual(result.returncode, 0, result.stderr[-2500:])
            self.assertIn('WINDOW OK', result.stdout)

    def test_in_the_family_look(self):
        self.run_window(str(LIB))

    def test_without_the_family_files(self):
        self.run_window('')


if __name__ == '__main__':
    unittest.main()
