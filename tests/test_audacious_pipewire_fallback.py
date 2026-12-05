"""sp01: a fresh Audacious Flatpak on a PulseAudio-only system picks the
PipeWire output it cannot use; the login helper must switch only that
setting (backup first, change nothing else) and skip everything else."""
import os
from pathlib import Path
import socket
import subprocess
import tempfile
import time
import unittest

REPO = Path(__file__).resolve().parents[1]
HELPER = REPO / 'overlays/usr/lib/spaced-linux/spaced-audacious-pipewire-fallback'
XSESSION = REPO / 'overlays/etc/X11/Xsession.d/28spaced-audacious-pipewire-fallback'

# The block layout a shipped org.atheme.audacious 4.6.2 writes (fresh
# registry, trimmed to the blocks that matter; pipewire won the probe).
REGISTRY = """format 11
transport /app/lib/audacious/Transport/gio.so
stamp 0
version 49
flags 0
name GIO Plugin
domain audacious-plugins
priority 0
about 1
config 0
enabled 1
scheme ftp
scheme sftp
output /app/lib/audacious/Output/pipewire.so
stamp 0
version 49
flags 0
name PipeWire Output
domain audacious-plugins
priority 2
about 1
config 0
enabled {pipewire}
output /app/lib/audacious/Output/pulse_audio.so
stamp 0
version 49
flags 0
name PulseAudio Output
domain audacious-plugins
priority 2
about 1
config 1
enabled {pulse}
output /app/lib/audacious/Output/alsa.so
stamp 0
version 49
flags 0
name ALSA Output
domain audacious-plugins
priority 5
about 1
config 1
enabled 0
iface /app/lib/audacious/General/qtui.so
stamp 0
version 49
flags 2
name Qt Interface
domain audacious-plugins
priority 0
about 0
config 1
enabled 1
"""


def enabled_of(text, plugin_path):
    """The enabled value of one output block in registry text."""
    block = False
    for line in text.splitlines():
        if line.startswith('output ') and line != f'output {plugin_path}':
            block = False
        elif line == f'output {plugin_path}':
            block = True
        elif block and line.startswith('enabled '):
            return line.split(' ', 1)[1]
    return None


class AudaciousPipewireFallbackTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.base = Path(self.temp.name)
        self.home = self.base / 'home'
        self.home.mkdir()
        self.cache = self.base / 'cache'
        self.registry = self.base / 'plugin-registry'
        self.pw_socket = self.base / 'pipewire-0'
        self.env = dict(os.environ)
        self.env.update({
            'HOME': str(self.home),
            'XDG_CACHE_HOME': str(self.cache),
            'XDG_RUNTIME_DIR': str(self.base / 'runtime'),
            'SPACED_AUDACIOUS_REGISTRY': str(self.registry),
            'SPACED_PIPEWIRE_SOCKET': str(self.pw_socket),
        })

    def tearDown(self):
        self.temp.cleanup()

    def write_registry(self, pipewire, pulse):
        self.registry.write_text(REGISTRY.format(pipewire=pipewire, pulse=pulse),
                                encoding='utf-8')

    def run_helper(self):
        return subprocess.run(['sh', str(HELPER)], env=self.env,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def log_text(self):
        log = self.cache / 'spaced/audacious-pipewire-fallback.log'
        return log.read_text(encoding='utf-8') if log.exists() else ''

    def backups(self):
        return list(self.base.glob('plugin-registry.spaced-backup-*'))

    def test_pipewire_choice_switched_to_pulse(self):
        self.write_registry(pipewire=1, pulse=0)
        original = self.registry.read_bytes()
        self.assertEqual(self.run_helper().returncode, 0)
        text = self.registry.read_text(encoding='utf-8')
        self.assertEqual(enabled_of(text, '/app/lib/audacious/Output/pipewire.so'), '0')
        self.assertEqual(enabled_of(text, '/app/lib/audacious/Output/pulse_audio.so'), '1')
        # Nothing else moves: alsa stays off, iface stays on, extra keys kept.
        self.assertEqual(enabled_of(text, '/app/lib/audacious/Output/alsa.so'), '0')
        self.assertEqual(text.count('iface /app/lib/audacious/General/qtui.so'), 1)
        self.assertIn('enabled 1\n', text.split(
            'iface /app/lib/audacious/General/qtui.so')[1])
        self.assertIn('scheme sftp', text)
        # The original bytes are kept in exactly one backup.
        self.assertEqual([p.read_bytes() for p in self.backups()], [original])
        log = self.log_text()
        self.assertEqual(len(log.strip().splitlines()), 1)
        self.assertIn('pipewire.so -> pulse_audio.so', log)

    def test_already_pulse_untouched(self):
        self.write_registry(pipewire=0, pulse=1)
        original = self.registry.read_bytes()
        self.assertEqual(self.run_helper().returncode, 0)
        self.assertEqual(self.registry.read_bytes(), original)
        self.assertEqual(self.backups(), [])
        self.assertEqual(self.log_text(), '')

    def test_pipewire_server_present_untouched(self):
        # A real PipeWire socket answering: the pipewire.so choice is right,
        # and Spaced must leave the registry alone.
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as listener:
            listener.bind(str(self.pw_socket))
            listener.listen(1)
            self.write_registry(pipewire=1, pulse=0)
            original = self.registry.read_bytes()
            self.assertEqual(self.run_helper().returncode, 0)
        self.assertEqual(self.registry.read_bytes(), original)
        self.assertEqual(self.backups(), [])
        self.assertEqual(self.log_text(), '')

    def test_no_audacious_flatpak_nothing_happens(self):
        self.assertEqual(self.run_helper().returncode, 0)
        self.assertFalse(self.registry.exists())
        self.assertEqual(self.backups(), [])
        self.assertEqual(self.log_text(), '')
        self.assertFalse((self.cache / 'spaced').exists())

    def test_second_run_repairs_nothing_again(self):
        self.write_registry(pipewire=1, pulse=0)
        self.assertEqual(self.run_helper().returncode, 0)
        after = self.registry.read_bytes()
        self.assertEqual(self.run_helper().returncode, 0)
        self.assertEqual(self.registry.read_bytes(), after)
        self.assertEqual(len(self.backups()), 1)
        self.assertEqual(len(self.log_text().strip().splitlines()), 1)

    def test_xsession_fragment_wires_the_helper(self):
        # The fragment is sourced with set -e (etc/X11/Xsession); it must
        # succeed silently and start the helper, which fixes the registry.
        self.write_registry(pipewire=1, pulse=0)
        script = XSESSION.read_text(encoding='utf-8').replace(
            '/usr/lib/spaced-linux/spaced-audacious-pipewire-fallback', str(HELPER))
        self.assertEqual(subprocess.run(['sh', '-ec', script], env=self.env,
                                        stdout=subprocess.DEVNULL,
                                        stderr=subprocess.DEVNULL).returncode, 0)
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            text = self.registry.read_text(encoding='utf-8')
            if enabled_of(text, '/app/lib/audacious/Output/pulse_audio.so') == '1':
                break
            time.sleep(0.1)
        self.assertEqual(enabled_of(text, '/app/lib/audacious/Output/pipewire.so'), '0')
        self.assertEqual(enabled_of(text, '/app/lib/audacious/Output/pulse_audio.so'), '1')


if __name__ == '__main__':
    unittest.main()
