"""Offline guards for the never-tested members of spaced_sound (f574).

Pins the fake-backend data members and the ``pactl`` failure path that no other
test touches: ``Device.has_level``, ``FakeBackend.streams`` / ``._find`` /
``._open_monitor`` and ``PactlBackend._pactl``. Fake data only: no real device
is opened, no sound is played and no microphone is read.
"""

from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "overlays/usr/lib/spaced-linux"))

import spaced_sound  # noqa: E402


def device(**kw):
    """A Device with the three required fields filled in harmlessly."""
    return spaced_sound.Device(raw="", friendly="", icon_kind="", **kw)


class HasLevelTests(unittest.TestCase):
    def test_empty_levels_has_no_level(self):
        self.assertFalse(device(levels=()).has_level)

    def test_all_zero_levels_has_no_level(self):
        self.assertFalse(device(levels=(0.0, 0.0)).has_level)

    def test_any_positive_level_has_level(self):
        self.assertTrue(device(levels=(0.0, 0.3)).has_level)


class FakeStreamsTests(unittest.TestCase):
    def setUp(self):
        self.fb = spaced_sound.FakeBackend()

    def test_three_streams_in_order(self):
        streams = self.fb.streams()
        self.assertEqual(len(streams), 3)
        self.assertEqual([s["kind"] for s in streams],
                         ["playing", "playing", "recording"])

    def test_first_stream_exact_copy(self):
        first = self.fb.streams()[0]
        self.assertEqual(first, {
            "name": "Firefox", "media": "Firefox", "kind": "playing",
            "route": "LG monitor (HDMI on RTX 4070 Ti SUPER)", "volume": 70,
            "muted": False, "levels": (0.51, 0.47), "icon": "firefox-esr",
            "id": "sink-input-1"})

    def test_streams_are_fresh_copies(self):
        streams = self.fb.streams()
        streams[0]["name"] = "mutated"
        streams.append({"kind": "extra"})
        again = self.fb.streams()
        self.assertEqual(len(again), 3)
        self.assertEqual(again[0]["name"], "Firefox")


class FakeFindTests(unittest.TestCase):
    def setUp(self):
        self.fb = spaced_sound.FakeBackend()

    def test_known_raw_returns_matching_device(self):
        raw = spaced_sound.FAKE_INPUTS[0]["raw"]
        found = self.fb._find(raw)
        self.assertIsNotNone(found)
        self.assertEqual(found.raw, raw)
        self.assertEqual(found.friendly, "Blue Yeti microphone (USB)")

    def test_unknown_raw_returns_none(self):
        self.assertIsNone(self.fb._find("no.such.device"))


class FakeOpenMonitorTests(unittest.TestCase):
    def test_open_monitor_sets_flag_and_returns_true(self):
        fb = spaced_sound.FakeBackend()
        self.assertFalse(fb.opened_microphone)
        self.assertTrue(fb._open_monitor(fb.default_source))
        self.assertTrue(fb.opened_microphone)


class PactlFailureTests(unittest.TestCase):
    def test_pactl_oserror_wrapped_as_backend_unavailable(self):
        real_run = spaced_sound.subprocess.run

        def boom(*args, **kwargs):
            raise OSError("pactl missing")

        spaced_sound.subprocess.run = boom
        try:
            with self.assertRaises(spaced_sound.BackendUnavailable) as ctx:
                spaced_sound.PactlBackend._pactl(["info"])
            self.assertEqual(str(ctx.exception), "pactl missing")
        finally:
            spaced_sound.subprocess.run = real_run


if __name__ == "__main__":
    unittest.main()
