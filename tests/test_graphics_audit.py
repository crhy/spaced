"""Graphics findings of the 2026-12-22 audit: #528 to #535, #566 and #567."""
import base64
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import time
import types
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
LIB = ROOT / 'overlays/usr/lib/spaced-linux'
sys.dont_write_bytecode = True
sys.path.insert(0, str(LIB))


def load(name, filename):
    spec = importlib.util.spec_from_file_location(name, LIB / filename)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


import spaced_gpu as gpu
config = load('spaced_nvidia_config_audit', 'spaced-nvidia-config.py')
if importlib.util.find_spec('gi') is not None:
    manager = load('spaced_gpu_manager_audit', 'spaced-gpu-manager.py')
    installer = load('spaced_nvidia_installer_audit', 'spaced-nvidia-installer.py')
else:
    manager = installer = None

XRANDR = ('Screen 0: minimum 8 x 8, current 1920 x 1080, maximum 32767 x 32767\n'
          'HDMI-A-0 connected {word}1920x1080+0+0 (normal left inverted right x axis y axis) '
          '155mm x 87mm\n   1920x1080     60.00*+\nDP-1 disconnected (normal left)\n')


@unittest.skipIf(manager is None, 'requires GTK')
class ScreenTests(unittest.TestCase):
    def test_the_main_screen_is_measured_too(self):
        for word in ('', 'primary '):
            with self.subTest(word=word), \
                    patch.object(manager, 'command', lambda *_: XRANDR.format(word=word)):
                backend = manager.Backend()
                self.assertEqual(backend.screen_width(), 1920)
                self.assertGreater(backend.screen_dpi(), 250)

    def test_no_size_means_no_density(self):
        with patch.object(manager, 'command',
                          lambda *_: 'VGA-1 connected primary 1024x768+0+0 (normal) 0mm x 0mm\n'):
            self.assertEqual(manager.Backend().screen_dpi(), 0)


@unittest.skipIf(manager is None, 'requires GTK')
class TrialQuestionTests(unittest.TestCase):
    def answer(self, code):
        quits = []
        window = types.SimpleNamespace(
            busy=True, unconfirmed=False, tick=lambda: True,
            buttons=types.SimpleNamespace(set_sensitive=lambda _on: None))
        with patch.object(manager.Gtk, 'main_quit', lambda: quits.append(1)):
            manager.CountDown.acted(window, code)
        return bool(quits), window

    def test_a_cancelled_password_keeps_the_question_open(self):
        closed, window = self.answer(126)
        self.assertFalse(closed)
        self.assertTrue(window.unconfirmed)
        self.assertFalse(window.busy)

    def test_a_carried_out_choice_closes_it(self):
        self.assertTrue(self.answer(0)[0])


@unittest.skipIf(installer is None, 'requires GTK')
class InstallerTests(unittest.TestCase):
    def test_a_hanging_nvidia_smi_does_not_stop_the_window(self):
        with tempfile.TemporaryDirectory() as temp:
            fake = Path(temp) / 'nvidia-smi'
            fake.write_text('#!/bin/bash\nexec sleep 60\n')
            fake.chmod(0o755)
            original = subprocess.Popen.wait
            with patch.dict(os.environ, {'PATH': f'{temp}:/usr/bin:/bin'}), \
                    patch.object(subprocess.Popen, 'wait',
                                 lambda self, timeout=None: original(self, 0.5)):
                start = time.monotonic()
                self.assertIsNone(installer.Installer.detect_working_nvidia())
                self.assertLess(time.monotonic() - start, 5)

    def test_only_the_amd_vendor_number_counts(self):
        source = (LIB / 'spaced-nvidia-installer.py').read_text()
        self.assertIn('self.has_amd = bool(self.gpu and "[1002:" in self.gpu)', source)
        for line, amd in (('VGA compatible controller [0300]: Intel Corporation UHD [8086:9bc8]', 1),
                          ('VGA compatible controller [0300]: AMD/ATI Navi [1002:744c]', 0)):
            result = subprocess.run(['grep', '-qF', '[1002:'], input=line, text=True)
            self.assertEqual(result.returncode, amd)
        self.assertIn("grep -qF '[1002:'", (LIB / 'spaced-nvidia-helper').read_text())


class RolesTests(unittest.TestCase):
    CARD = {'name': 'RTX', 'pci': '0000:01:00.0', 'vendor': 'NVIDIA', 'driver': 'nvidia'}

    def test_a_card_without_an_id_marks_the_answer_incomplete(self):
        with patch.object(gpu, 'valid_uuid', lambda value: value == 'good'):
            for card, incomplete in ((dict(self.CARD, uuid=''), True),
                                     (dict(self.CARD, uuid='good'), False),
                                     (dict(self.CARD, driver='Not bound', uuid=''), True)):
                with self.subTest(card=card):
                    env = gpu.session_environment([card], {'0000:01:00.0': ['AI & compute']})
                    self.assertEqual(bool(env.get('_incomplete')), incomplete)


class RestoreTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.manifest = self.root / 'manifest.json'
        self.sources = self.root / 'etc/apt/sources.list.d'
        self.sources.mkdir(parents=True)

    def test_an_interrupted_write_leaves_the_old_file(self):
        grub = self.root / 'grub'
        grub.write_text('current')
        content = {'data': base64.b64encode(b'saved').decode(), 'mode': 0o644, 'uid': 0, 'gid': 0}
        with patch.object(config.os, 'replace', side_effect=OSError('power cut')):
            with self.assertRaises(OSError):
                config.replace_file(grub, content)
        self.assertEqual(grub.read_text(), 'current')
        self.assertEqual([p.name for p in self.root.glob('.grub*')], [])
        config.replace_file(grub, content)
        self.assertEqual(grub.read_text(), 'saved')

    def test_the_source_switched_off_after_the_record_is_the_installers_own_change(self):
        source = self.sources / 'cuda-debian13-x86_64.list'
        disabled = self.sources / 'cuda-debian13-x86_64.list.spaced-legacy-disabled'
        disabled.write_text('nvidia')
        config.backup(self.root, self.manifest)
        disabled.rename(source)          # the installer switches it on ...
        config.capture(self.root, self.manifest)
        source.rename(disabled)          # ... and off again after the record
        self.assertTrue(config.restore(self.root, self.manifest))
        self.assertTrue(disabled.exists())
        self.assertFalse(source.exists())

    def test_old_packages_are_installed_while_the_source_is_on(self):
        disabled = self.sources / 'cuda-debian13-x86_64.list.spaced-legacy-disabled'
        disabled.write_text('nvidia')
        script = (f'dpkg() {{ echo amd64; }}; source {LIB}/spaced-nvidia-helper; trap - ERR EXIT; '
                  f'APT_SOURCES_DIR={self.sources}; '
                  f'apt-get() {{ echo "$* source=$(ls {self.sources})"; }}; '
                  'restore_previous_versions nvidia-driver=1')
        result = subprocess.run(['bash', '-c', script], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        lines = result.stdout.splitlines()
        self.assertIn(' update ', lines[0])
        self.assertIn('install -y nvidia-driver=1', lines[1])
        for line in lines:
            self.assertTrue(line.endswith('source=cuda-debian13-x86_64.list'), line)
        self.assertTrue(disabled.exists())


class InterruptedInstallTests(unittest.TestCase):
    def test_the_public_marker_is_enough_for_the_login_check(self):
        postboot = load('spaced_nvidia_postboot_audit', 'spaced-nvidia-postboot.py')
        with tempfile.TemporaryDirectory() as temp:
            with patch.object(postboot, 'PENDING', Path(temp) / 'reboot-required'), \
                    patch.object(postboot, 'run', lambda *_, **__: (1, '', '')):
                self.assertFalse(postboot.interrupted_transaction('/root-only/run'))
                (Path(temp) / 'in-progress').touch()
                self.assertTrue(postboot.interrupted_transaction('/root-only/run'))


if __name__ == '__main__':
    unittest.main()
