"""Offline guards for the never-tested pactl output parsers of spaced_sound (f520).

Everything here is pure strings/dicts: no pactl is called, no sound device is
opened, no microphone is touched. These pin the behaviour of _split_blocks,
_first, parse_volume, _to_device and make_backend, which the recorded-pactl
tests (test_sound_manager.py / test_sound_names_guard.py) never exercise.
"""

from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys_path = str(ROOT / "overlays/usr/lib/spaced-linux")
import sys
sys.path.insert(0, sys_path)

import spaced_sound  # noqa: E402

SINK_BLOCK_1 = """\
        Index: 1
	Name: alsa_output.pci-0000_00_1f.3.analog-stereo
        Module: module-alsa-card.c
        State: IDLE
        Mute: no
        Volume: front-left: 42500 /  65% / 0.50
        Description: Built-audio Analog Stereo
"""

SINK_BLOCK_2 = """\
        Index: 2
	Name: alsa_output.pci-0000_01_00.1.hdmi-stereo
        State: IDLE
        Mute: yes
        Volume: front-left: 78643 / 120% / 1.00
        Description: LG monitor HDMI
"""

TWO_SINKS_BLOB = SINK_BLOCK_1 + "\n" + SINK_BLOCK_2


class SplitBlocksTests(unittest.TestCase):
    def test_two_index_blocks_split_in_two(self):
        blocks = spaced_sound._split_blocks(TWO_SINKS_BLOB)
        self.assertEqual(len(blocks), 2)

    def test_first_block_keeps_its_index_line(self):
        first, second = spaced_sound._split_blocks(TWO_SINKS_BLOB)
        self.assertIn("Index: 1", first)
        self.assertNotIn("Index: 2", first)
        self.assertIn("Index: 2", second)
        self.assertIn("hdmi-stereo", second)
        self.assertNotIn("analog-stereo", second)

    def test_single_block_stays_one_block(self):
        blocks = spaced_sound._split_blocks(SINK_BLOCK_1)
        self.assertEqual(len(blocks), 1)
        self.assertEqual(blocks[0], SINK_BLOCK_1.rstrip("\n"))


class FirstTests(unittest.TestCase):
    def test_found_key_value_is_stripped(self):
        self.assertEqual(
            spaced_sound._first(SINK_BLOCK_1, "Name"),
            "alsa_output.pci-0000_00_1f.3.analog-stereo",
        )
        self.assertEqual(spaced_sound._first(SINK_BLOCK_1, "Description"),
                         "Built-audio Analog Stereo")

    def test_missing_key_returns_empty_string(self):
        self.assertEqual(spaced_sound._first(SINK_BLOCK_1, "Nope"), "")


class ParseVolumeTests(unittest.TestCase):
    def test_first_percent_wins(self):
        self.assertEqual(spaced_sound.parse_volume(
            "Volume: front-left: 42500 /  65% / 0.50"), 65)

    def test_default_argument_honoured(self):
        self.assertEqual(spaced_sound.parse_volume("no volume line",
                                                   default=42), 42)

    def test_default_is_100_when_omitted(self):
        self.assertEqual(spaced_sound.parse_volume("no volume line"), 100)


class ToDeviceTests(unittest.TestCase):
    def base_dict(self):
        return {
            "raw": "r",
            "friendly": "LG monitor (HDMI)",
            "icon_kind": "hdmi",
            "detail": "HDMI · stereo · plugged in",
            "ports": [],
            "volume": 65,
            "muted": True,
            "is_default": False,
            "levels": (0.5, 0.25),
            "peak_db": -12.5,
            "available": True,
        }

    def test_field_mapping_with_input_flag_and_gpu(self):
        d = self.base_dict()
        d["gpu"] = "NVIDIA GeForce RTX 4070"
        dev = spaced_sound._to_device(d, True)
        self.assertEqual(dev.raw, "r")
        self.assertTrue(dev.is_input)
        self.assertEqual(dev.friendly, "LG monitor (HDMI)")
        self.assertEqual(dev.icon_kind, "hdmi")
        self.assertEqual(dev.detail, "HDMI · stereo · plugged in")
        self.assertEqual(dev.volume, 65)
        self.assertTrue(dev.muted)
        self.assertEqual(dev.levels, (0.5, 0.25))
        self.assertEqual(dev.peak_db, -12.5)
        self.assertTrue(dev.available)
        self.assertEqual(dev.gpu, "NVIDIA GeForce RTX 4070")

    def test_output_flag_and_missing_gpu_key_becomes_empty(self):
        dev = spaced_sound._to_device(self.base_dict(), False)
        self.assertFalse(dev.is_input)
        self.assertEqual(dev.gpu, "")


class MakeBackendTests(unittest.TestCase):
    def test_fake_true_selects_fake_backend(self):
        self.assertIsInstance(spaced_sound.make_backend(fake=True),
                              spaced_sound.FakeBackend)

    def test_fake_false_selects_pactl_backend(self):
        self.assertIsInstance(spaced_sound.make_backend(fake=False),
                              spaced_sound.PactlBackend)


if __name__ == "__main__":
    unittest.main()
