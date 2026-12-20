"""Issue #492: the Spaced Sound Manager's volume slider had no handler, so
dragging it changed nothing audible while the keyboard volume keys (which act
on the default sink through the desktop) still worked.

Fake data only, in the style of test_sound_manager_devices.py: the handlers
are called on a stub, and the real slider is driven under Xvfb with the
deterministic FakeBackend. No real sound device is opened, nothing is played
and no microphone is touched — bigboy's audio is never written to.
"""

import importlib.util
import json
import os
import shutil
import subprocess
import sys
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LIB = ROOT / "overlays/usr/lib/spaced-linux"
sys.path.insert(0, str(LIB))

import spaced_sound  # noqa: E402

APP = ROOT / "overlays/usr/lib/spaced-linux/spaced-sound-manager.py"

HDMI = "alsa_output.pci-0000_01_00.1.hdmi-stereo"
ONBOARD = "alsa_output.pci-0000_00_1f.3.analog-stereo"
MIC = "alsa_input.usb-BLUE_MICROPHONE_00000000.0.mono-input"


def load_app_module():
    """Import spaced-sound-manager.py (a hyphenated file) headless."""
    spec = importlib.util.spec_from_file_location("spaced_sound_manager_app",
                                                  str(APP))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _stub(backend):
    return types.SimpleNamespace(
        backend=backend,
        _devices=lambda: backend.devices(),
        _set_status=lambda text, kind="ok": None)


class InputWarningTests(unittest.TestCase):
    def test_only_warn_for_muted_or_boosted_microphones(self):
        mic = spaced_sound.Device(MIC, "Mic", "microphone", is_input=True)
        self.assertEqual(mic.input_warning, "")
        mic.volume = 101
        self.assertIn("noise", mic.input_warning)
        mic.muted = True
        self.assertIn("muted", mic.input_warning)
        self.assertIn("noise", mic.input_warning)
        mic.volume = 100
        self.assertEqual(mic.input_warning, "Microphone muted.")
        mic.is_input = False
        mic.volume = 110
        self.assertEqual(mic.input_warning, "")


class VolumeSliderWiringTests(unittest.TestCase):
    """Issue #492: the slider must be connected and must write the volume."""

    def setUp(self):
        self.mod = load_app_module()

    def test_the_big_card_slider_has_a_value_changed_handler(self):
        src = APP.read_text(encoding="utf-8")
        self.assertTrue('connect("value-changed", self._set_volume' in src,
                        "the volume slider is still dead (issue #492)")

    def test_moving_the_slider_writes_the_current_default_sink(self):
        b = spaced_sound.FakeBackend()
        self.mod.SoundManager._set_volume(
            _stub(b), types.SimpleNamespace(get_value=lambda: 40.0), HDMI)
        self.assertIn(("set-volume", HDMI, 40), b.calls)

    def test_the_slider_follows_a_default_sink_switch(self):
        # The default moved while the window was open (a switch made outside
        # the app never rebuilds the page): the slider must act on the new
        # default sink, exactly like the keyboard volume keys do.
        b = spaced_sound.FakeBackend()
        b.set_default_output(ONBOARD)
        self.mod.SoundManager._set_volume(
            _stub(b), types.SimpleNamespace(get_value=lambda: 75.0), HDMI)
        self.assertIn(("set-volume", ONBOARD, 75), b.calls)

    def test_the_input_page_slider_stays_on_the_default_source(self):
        # The same handler serves the Input page's big card: it must never
        # write the default sink for a source card.
        b = spaced_sound.FakeBackend()
        self.mod.SoundManager._set_volume(
            _stub(b), types.SimpleNamespace(get_value=lambda: 55.0), MIC)
        self.assertIn(("set-volume", MIC, 55), b.calls)
        self.assertNotIn(("set-volume", HDMI, 55), b.calls)

    def _calibration_app(self):
        if not self.mod.Gdk.Display.get_default():
            self.skipTest("requires a GTK display")
        app = self.mod.SoundManager(spaced_sound.FakeBackend(), self.mod.resolve_palette("light"))
        app._switch_page(None, "input")
        self.addCleanup(app._stop_microphone)
        return app

    def test_calibration_and_undo(self):
        app = self._calibration_app()
        b = app.backend
        app._calibrate_button.clicked()
        self.assertTrue(b.opened_microphone)
        app._reload()  # A sound-server event rebuilds the card mid-measurement.
        self.assertFalse(app._calibrate_button.get_sensitive())
        measurement = app._calibration
        measurement.add(measurement.remaining, 0.5, measurement.remaining * 0.1)
        app._finish_calibration(measurement)
        self.assertFalse(b.opened_microphone)
        self.assertEqual(b.calls, [("set-volume", MIC, 77)])
        self.assertTrue(app._undo_button.get_sensitive())
        app._undo_button.clicked()
        self.assertEqual(b.calls[-1], ("set-volume", MIC, 80))
        self.assertNotIn(MIC, app._mic_undo)

    def test_undo_preserves_later_gain_changes_even_below_one_percent(self):
        app = self._calibration_app()
        b = app.backend
        b.set_source_levels(MIC, (52000, 45000))
        app._calibrate_button.clicked()
        measurement = app._calibration
        measurement.add(measurement.remaining, 0.5, measurement.remaining * 0.1)
        app._finish_calibration(measurement)
        left, right = b.source_levels(MIC)
        b.set_source_levels(MIC, (left, right + 1))
        b.calls.clear()
        app._undo_button.clicked()
        self.assertEqual(b.calls, [])
        self.assertEqual(b.source_levels(MIC), (left, right + 1))
        self.assertFalse(app._undo_button.get_sensitive())
        self.assertNotIn(MIC, app._mic_undo)

    def test_mute_stops_meter_and_cancels_calibration_until_explicit_restart(self):
        app = self._calibration_app()
        b = app.backend
        for button in ("_mic_button", "_calibrate_button"):
            getattr(app, button).clicked()
            self.assertTrue(b.opened_microphone)
            measurement = app._calibration
            app._toggle_mute(None, MIC)
            self.assertFalse(b.opened_microphone)
            self.assertIsNone(app._mic_timer)
            self.assertIsNone(app._calibration)
            app._mic_button.clicked()
            self.assertFalse(b.opened_microphone)
            app._toggle_mute(None, MIC)
            self.assertFalse(b.opened_microphone)
            if measurement:
                measurement.add(measurement.remaining, 0.5, measurement.remaining * 0.1)
                app._finish_calibration(measurement)
            self.assertFalse(any(call[0] == "set-volume" for call in b.calls))

    def test_calibration_cancels_without_writing(self):
        app = self._calibration_app()
        b = app.backend
        app._calibrate_button.clicked()
        app._mic_button.clicked()
        self.assertIsNone(app._calibration)
        self.assertFalse(b.opened_microphone)
        app._calibrate_button.clicked()
        app._switch_page(None, "output")
        self.assertFalse(b.opened_microphone)
        self.assertEqual(b.calls, [])

    def test_calibration_respects_mute_gain_and_device_changes(self):
        app = self._calibration_app()
        b = app.backend
        b.set_mute(MIC, True)
        app._calibrate_button.clicked()
        self.assertFalse(b.opened_microphone)
        b.set_mute(MIC, False)
        for change in (lambda: b.set_volume(MIC, 33),
                       lambda: b.set_default_input(app._inputs()[1].raw)):
            app._calibrate_button.clicked()
            measurement = app._calibration
            measurement.add(measurement.remaining, 0.5, measurement.remaining * 0.1)
            change()
            b.calls.clear()
            app._finish_calibration(measurement)
            self.assertEqual(b.calls, [])

    def test_clipping_and_reset_belong_to_the_selected_microphone(self):
        app = self._calibration_app()
        b = app.backend
        other = app._inputs()[1].raw
        b.microphone_peak = lambda: 1
        app._mic_button.clicked()
        app._read_microphone()
        app._mic_button.clicked()
        app._use_device(None, other, True)
        self.assertFalse(app._clip_reset.get_visible())
        app._mic_button.clicked()
        app._read_microphone()
        self.assertTrue(app._clip_reset.get_visible())
        app._clip_reset.clicked()
        app._use_device(None, MIC, True)
        self.assertTrue(app._clip_reset.get_visible())
        app._use_device(None, other, True)
        self.assertFalse(app._clip_reset.get_visible())

    def test_stalled_meter_closes_and_can_restart_but_silence_is_valid(self):
        from unittest.mock import patch
        app = self._calibration_app()
        b = app.backend
        with patch.object(self.mod.time, "monotonic", return_value=10) as clock:
            app._mic_button.clicked()
            # Drive the callback ourselves instead of leaving a live GLib timer.
            self.mod.GLib.source_remove(app._mic_timer)
            app._mic_timer = None
            b.microphone_peak = lambda: 0
            clock.return_value = 16
            self.assertTrue(app._read_microphone())
            self.assertEqual(app._mic_readout.get_text(), "Silent")
            b.microphone_peak = lambda: 0.4
            clock.return_value = 17
            self.assertTrue(app._read_microphone())
            b.microphone_peak = lambda: None
            clock.return_value = 21
            self.assertTrue(app._read_microphone())
            clock.return_value = 22
            self.assertFalse(app._read_microphone())
            self.assertFalse(b.opened_microphone)
            self.assertEqual(app._mic_readout.get_text(), "")
            self.assertIn("No microphone data", app._status_label.get_text())
            app._mic_button.clicked()
            self.assertTrue(b.opened_microphone)
            self.assertTrue(app._read_microphone())

    def test_microphone_clip_hold_reset_and_page_exit(self):
        if not self.mod.Gdk.Display.get_default():
            self.skipTest("requires a GTK display")
        backend = spaced_sound.FakeBackend()
        app = self.mod.SoundManager(backend, self.mod.resolve_palette("light"))
        app._switch_page(None, "input")
        app._mic_button.clicked()
        self.addCleanup(app._stop_microphone)
        self.assertTrue(backend.opened_microphone)
        backend.microphone_peak = lambda: 1
        app._read_microphone()
        backend.microphone_peak = lambda: 0
        app._read_microphone()
        self.assertTrue(app._clip_reset.get_visible())
        self.assertEqual(app._mic_meter.peak_db, 0)
        app._clip_reset.clicked()
        self.assertFalse(app._clip_reset.get_visible())
        app._switch_page(None, "output")
        self.assertFalse(backend.opened_microphone)
        self.assertIsNone(app._mic_timer)

    def test_mute_reports_a_disconnected_server(self):
        def disconnected():
            raise spaced_sound.BackendUnavailable("server disconnected")

        statuses = []
        stub = types.SimpleNamespace(
            _devices=disconnected,
            _set_status=lambda text, kind: statuses.append((text, kind)))
        self.mod.SoundManager._toggle_mute(stub, None, HDMI)
        self.assertEqual(statuses, [("Could not change mute: server disconnected", "warn")])

    def test_a_failed_write_reports_instead_of_crashing(self):
        class RaisingBackend:
            def devices(self):
                return []

            def set_volume(self, raw, percent):
                raise spaced_sound.BackendUnavailable("server is gone")

        statuses = []
        stub = types.SimpleNamespace(
            backend=RaisingBackend(),
            _devices=lambda: RaisingBackend().devices(),
            _set_status=lambda text, kind="ok": statuses.append((text, kind)))
        self.mod.SoundManager._set_volume(
            stub, types.SimpleNamespace(get_value=lambda: 40.0), HDMI)
        self.assertEqual(len(statuses), 1)
        self.assertEqual(statuses[0][1], "warn")


class VolumeSliderWidgetTests(unittest.TestCase):
    """The real slider under Xvfb: moving it must reach the backend."""

    def test_moving_the_real_slider_reaches_the_backend(self):
        if shutil.which("xvfb-run") is None:
            self.skipTest("no xvfb-run")
        script = (
            "import sys, importlib.util, json\n"
            "sys.path.insert(0, %r)\n"
            "spec = importlib.util.spec_from_file_location('app', %r)\n"
            "m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)\n"
            "import spaced_sound, spaced_family_style as family\n"
            "app = m.SoundManager(spaced_sound.FakeBackend(), family.palette_for(True))\n"
            "app.win.show_all()\n"
            "Gtk = m.Gtk\n"
            "scales = []\n"
            "def walk(w):\n"
            "    if isinstance(w, Gtk.Scale):\n"
            "        scales.append(w)\n"
            "    if isinstance(w, Gtk.Container):\n"
            "        for c in w.get_children():\n"
            "            walk(c)\n"
            "walk(app.win)\n"
            "out = {'scales': len(scales)}\n"
            "if scales:\n"
            "    scales[0].set_value(40)\n"
            "    out['first'] = app.backend.calls\n"
            "    app.backend.set_default_output(%r)\n"
            "    scales[0].set_value(75)\n"
            "    out['after-switch'] = app.backend.calls\n"
            "print(json.dumps(out))\n"
            % (str(LIB), str(APP), ONBOARD)
        )
        proc = subprocess.run(
            ["xvfb-run", "-a", sys.executable, "-c", script],
            capture_output=True, text=True, timeout=60,
            env={**dict(os.environ), "NO_AT_BRIDGE": "1"})
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = json.loads(proc.stdout.strip())
        self.assertGreaterEqual(out["scales"], 1, "no slider was built")
        self.assertIn(["set-volume", HDMI, 40], out["first"])
        self.assertIn(["set-volume", ONBOARD, 75], out["after-switch"])


if __name__ == "__main__":
    unittest.main()