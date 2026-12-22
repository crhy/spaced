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


class CalibrationTests(unittest.TestCase):
    def test_only_selected_source_and_exact_channel_restore(self):
        runner = mock.Mock(return_value=(
            'Volume: front-left: 45123 / 69% / -9.72 dB, '
            'front-right: 23111 / 35% / -27.16 dB'))
        backend = sound.PactlBackend(runner=runner)
        original = backend.source_levels('usb_mic')
        self.assertEqual(original, (45123, 23111))
        backend.set_source_levels('usb_mic', original)
        self.assertEqual(runner.call_args_list, [
            mock.call(['get-source-volume', 'usb_mic']),
            mock.call(['set-source-volume', 'usb_mic', '45123', '23111'])])

    def test_voxa_target_and_balance(self):
        for peak in (0.06, 0.1, 0.6, 1.0):
            cal = sound.MicCalibration('mic', (32768, 16384, 0))
            cal.add(cal.remaining, peak, cal.remaining * peak**2 / 2)
            levels, summary = cal.result()
            self.assertAlmostEqual(peak * (levels[0] / 32768)**3, 10 ** (-7 / 20), places=4)
            self.assertAlmostEqual(levels[1] / levels[0], 0.5, places=4)
            self.assertEqual(levels[2], 0)
            self.assertIn('RMS', summary)
        self.assertIn('Good', sound.microphone_reading(10 ** (-7 / 20))[1])

    def test_a_clipped_sample_asks_for_a_second_run(self):
        for peak, again in ((32767 / 32768, True), (1.0, True), (0.9, False)):
            cal = sound.MicCalibration('mic', (65536,))
            cal.add(cal.remaining, peak, cal.remaining * 0.3**2)
            levels, summary = cal.result()
            self.assertLess(levels[0], 65536)
            self.assertEqual('once more' in summary, again, peak)

    def test_does_not_apply_software_boost(self):
        cal = sound.MicCalibration('mic', (60000,))
        cal.add(cal.remaining, 0.01, cal.remaining * 0.005**2)
        self.assertEqual(cal.result()[0], (65536,))

    def test_insufficient_audio(self):
        for count, peak, rms in [(100, 0.5, 0.25), (240000, 0, 0),
                                 (240000, 0.01, 0.0001)]:
            cal = sound.MicCalibration('mic', (45000,))
            cal.add(count, peak, count * rms**2)
            with self.assertRaises(sound.BackendUnavailable):
                cal.result()

    @mock.patch.object(sound.os, 'set_blocking')
    @mock.patch.object(sound.subprocess, 'Popen')
    def test_exactly_five_seconds_of_pcm(self, spawn, _blocking):
        backend = sound.PactlBackend(runner=mock.Mock())
        backend.open_microphone_level('mic', True, True)
        self.addCleanup(backend.close_microphone)
        cal = sound.MicCalibration('mic', (32768,))
        stream = spawn.return_value.stdout
        stream.read.return_value = struct.pack('<hh', -16384, 0) * 15000
        for _ in range(7):
            backend.microphone_peak(cal)
        stream.read.return_value += struct.pack('<h', 32767)
        backend.microphone_peak(cal)
        self.assertEqual(cal.count, 240000)
        self.assertAlmostEqual(cal.peak, 0.5, places=4)
        self.assertIn('RMS -9.0 dBFS', cal.result()[1])
