"""Issue #485: the session-start hook offers 2x scaling once on a very dense
small screen and never on an ordinary screen, an answered machine, or one that
is already scaled. The hook runs in-process over a fake GPU set with its dialog
recorded and a fake backend injected, so no host display, gsettings or graphics
device is ever touched."""
import importlib.machinery
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
LIB = ROOT / 'overlays/usr/lib/spaced-linux'
HOOK = ROOT / 'overlays/usr/local/bin/spaced-hidpi-scaling'
sys.dont_write_bytecode = True


def load_module(name, path):
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@unittest.skipUnless(importlib.util.find_spec('gi'), 'requires GTK introspection')
class HidpiHookTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(LIB))
        cls.ui = load_module('hook_test_gpu_manager', LIB / 'spaced-gpu-manager.py')
        cls.hook = load_module('spaced_hidpi_hook', HOOK)
        cls.hook.LIB = LIB
        from gi.repository import Gtk
        cls.Gtk = Gtk

    def fake_machine(self, mode, size_cm=None, factor=0, answer=None):
        connector = {'name': 'eDP-1', 'status': 'connected', 'mode': mode}
        if size_cm:
            connector['size_cm'] = size_cm
        data = {'gpus': [{'pci': '0000:01:00.0', 'connectors': [connector]}],
                'trial': {}, 'roles': {}, 'seen': True,
                'window_scaling_factor': factor}
        if answer is not None:
            data['hidpi_answer'] = answer
        with tempfile.NamedTemporaryFile('w', suffix='.json', delete=False) as handle:
            handle.write(json.dumps(data))
            path = handle.name
        backend = self.ui.Backend(path)
        Path(path).unlink()
        return backend

    def run_hook(self, backend, responses):
        from gi.repository import Gtk
        log = []

        class FakeDialog:
            def __init__(self, buttons=None, message_type=None, text=None):
                self.text = text
                self.message_type = message_type
                self.added = []
                self.secondary = None
                log.append(self)

            def add_button(self, label, response_id):
                self.added.append(label)

            def format_secondary_text(self, text):
                self.secondary = text

            def run(self):
                return responses.pop(0) if responses else Gtk.ResponseType.CANCEL

            def destroy(self):
                pass

        with patch.object(sys, 'argv', ['spaced-hidpi-scaling']), \
                patch.object(Gtk, 'MessageDialog', FakeDialog):
            code = self.hook.main(backend=backend)
        return code, log

    def test_accepting_on_a_dense_panel_scales_remembers_and_offers_logout(self):
        backend = self.fake_machine('1920x1080', size_cm=[15.5, 8.7])
        code, log = self.run_hook(
            backend, [self.Gtk.ResponseType.OK, self.Gtk.ResponseType.OK])
        self.assertEqual(code, 0)
        self.assertEqual(len(log), 2, 'expected an offer and then a logout offer')
        self.assertIn('very dense', log[0].text)
        self.assertIn('Twice as big', log[0].added)
        self.assertIn('Leave it', log[0].added)
        self.assertEqual(backend.fake.get('window_scaling_factor'), 2)
        self.assertEqual(backend.fake.get('hidpi_answer'), 'yes')
        self.assertEqual(backend.fake.get('launched'),
                         [['mate-session-save', '--logout-dialog']])

    def test_declining_on_a_dense_panel_changes_nothing_and_is_remembered(self):
        backend = self.fake_machine('1920x1080', size_cm=[15.5, 8.7])
        code, log = self.run_hook(backend, [self.Gtk.ResponseType.CANCEL])
        self.assertEqual(code, 0)
        self.assertEqual(len(log), 1, 'declining must not offer a logout')
        self.assertIn('very dense', log[0].text)
        self.assertEqual(backend.fake.get('window_scaling_factor'), 0)
        self.assertEqual(backend.fake.get('hidpi_answer'), 'no')
        self.assertIsNone(backend.fake.get('launched'))

    def test_an_ordinary_1080p_monitor_is_never_offered(self):
        backend = self.fake_machine('1920x1080', size_cm=[59.8, 33.6])
        code, log = self.run_hook(backend, [])
        self.assertEqual(code, 0)
        self.assertEqual(log, [], 'an ordinary screen must not be offered')
        self.assertEqual(backend.fake.get('window_scaling_factor'), 0)
        self.assertIsNone(backend.fake.get('hidpi_answer'))

    def test_a_4k_screen_without_a_move_is_left_to_gpu_manager(self):
        backend = self.fake_machine('3840x2160', size_cm=[94, 53])
        code, log = self.run_hook(backend, [])
        self.assertEqual(code, 0)
        self.assertEqual(log, [], 'the early hook qualifies on density, not width')

    def test_a_screen_with_no_reported_size_is_never_offered(self):
        backend = self.fake_machine('1920x1080')
        code, log = self.run_hook(backend, [])
        self.assertEqual(code, 0)
        self.assertEqual(log, [], 'no validated size means no offer')

    def test_an_already_scaled_machine_is_left_alone(self):
        backend = self.fake_machine('1920x1080', size_cm=[15.5, 8.7], factor=2)
        code, log = self.run_hook(backend, [])
        self.assertEqual(code, 0)
        self.assertEqual(log, [])
        self.assertEqual(backend.fake.get('window_scaling_factor'), 2)

    def test_a_machine_that_already_answered_is_never_asked_again(self):
        for answer in ('yes', 'no'):
            backend = self.fake_machine('1920x1080', size_cm=[15.5, 8.7],
                                        answer=answer)
            code, log = self.run_hook(backend, [])
            self.assertEqual(code, 0)
            self.assertEqual(log, [], 'an answered machine must not be asked again')


if __name__ == '__main__':
    unittest.main()