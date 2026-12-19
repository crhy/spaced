"""Synthetic samples only. Never start a real capture process."""
import struct
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'overlays/usr/lib/spaced-linux'))
import spaced_sound as sound


class MicrophoneTests(unittest.TestCase):
    def test_readings(self):
        self.assertEqual(sound.microphone_reading(0), (0, 'Silent'))
        for db, verdict in [(-40, 'Too quiet'), (-12, 'Good'), (-3, 'Too loud')]:
            level, text = sound.microphone_reading(10 ** (db / 20))
            self.assertAlmostEqual(level, 1 + db / 60)
            self.assertIn(verdict, text)

    @mock.patch.object(sound.os, 'set_blocking')
    @mock.patch.object(sound.subprocess, 'Popen')
    def test_guard_split_samples_and_shutdown(self, spawn, set_blocking):
        runner = mock.Mock()
        backend = sound.PactlBackend(runner=runner)
        for page, consent in [(False, True), (True, False)]:
            self.assertFalse(backend.open_microphone_level('mic', page, consent))
        spawn.assert_not_called()
        backend.open_microphone_level('mic', True, True)
        self.assertIn('--device=mic', spawn.call_args.args[0])
        proc = spawn.return_value
        data = struct.pack('<hhh', 0, -32768, 1024)
        proc.stdout.read.side_effect = [None, data[:3], data[3:], b'']
        self.assertIsNone(backend.microphone_peak())
        self.assertEqual(backend.microphone_peak(), 0)
        self.assertEqual(backend.microphone_peak(), 1)
        with self.assertRaises(sound.BackendUnavailable):
            backend.microphone_peak()
        backend.close_microphone()
        backend.close_microphone()
        proc.terminate.assert_called_once()
        proc.wait.assert_called_once()
        runner.assert_not_called()  # No mute or gain changes.
