"""Issue #480: the Spaced Sound Manager's dead controls, its test sound and
its icon.

Fake data only, in the style of test_sound_manager_outputs.py: the backend is
driven through an injected ``pactl`` runner fed recorded JSON/text, and the UI
handlers are called on a stub, so no display and no real sound device is
needed. Nothing is played, no microphone is touched.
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

ONBOARD = "alsa_output.pci-0000_10_00.6.analog-stereo"
ONBOARD_CARD = "alsa_card.pci-0000_10_00.6"
USB_SINK = "alsa_output.usb-Generic_Blue_Microphones_000000000000-00.analog-stereo"
USB_CARD = "alsa_card.usb-Generic_Blue_Microphones_000000000000-00"
USB_SOURCE = "alsa_input.usb-Generic_Blue_Microphones_000000000000-00.analog-stereo"
ONBOARD_DESC = "Built-in Audio Analog Stereo"
USB_DESC = "Blue Microphones Analog Stereo"

WAV = ROOT / "overlays/usr/share/sounds/spaced/sound-test.wav"
ICON = ROOT / "overlays/usr/share/icons/hicolor/scalable/apps/spaced-sound-manager.svg"
DESKTOP = ROOT / "overlays/usr/share/applications/spaced-sound-manager.desktop"


def _profile(name, description, priority=100, available=True):
    return {"description": description, "sinks": 1, "sources": 0,
            "priority": priority, "available": available}


CARDS_FIXTURE = [
    {"index": 0, "name": ONBOARD_CARD,
     "active_profile": "output:analog-stereo",
     "profiles": {
         "off": _profile("off", "Off", 0),
         "output:analog-stereo": _profile("output:analog-stereo",
                                          "Analog Stereo Output", 6500),
         "input:analog-stereo": _profile("input:analog-stereo",
                                         "Analog Stereo Input", 65),
     }},
    {"index": 1, "name": USB_CARD,
     "active_profile": "output:analog-stereo+input:analog-stereo",
     "profiles": {
         "off": _profile("off", "Off", 0),
         "output:analog-stereo": _profile("output:analog-stereo",
                                          "Analog Stereo Output", 6500),
         "input:analog-stereo": _profile("input:analog-stereo",
                                         "Analog Stereo Input", 65),
     }},
]

SINK_INPUTS_FIXTURE = [
    {"index": 12, "id": "sink-input-12", "sink": 2,
     "properties": {"application.name": "Firefox", "media.name": "Firefox",
                    "application.icon_name": "firefox-esr"},
     "volume": {"front-left": {"value_percent": "60%"},
                "front-right": {"value_percent": "60%"}},
     "mute": False, "state": "RUNNING"},
]

SOURCE_OUTPUTS_FIXTURE = [
    {"index": 3, "id": "source-output-3", "source": 1,
     "properties": {"application.name": "Voice2Text", "media.name": "capture"},
     "volume": {},
     "mute": False, "state": "RUNNING"},
]

SINK_TEXT = (
    "Index: 12\n"
    "\tSink: 2\n"
    "\tapplication-name: Firefox\n"
    "\tVolume: front-left: 39321 /  60% / -13.20 dB\n"
)
SOURCE_TEXT = (
    "Index: 3\n"
    "\tSource: 1\n"
    "\tapplication-name: Voice2Text\n"
    "\tVolume: front-left: 55705 /  85% / -4.41 dB\n"
)


def _devices_runner(args, seen=None):
    """Devices/sinks/sources from the #467 fixtures; streams from #480's."""
    joined = " ".join(args)
    if seen is not None:
        seen.append(list(args))
    if "-f json" in joined:
        if "list sinks" in joined:
            return json.dumps(_sinks_fixture())
        if "list sources" in joined:
            return json.dumps(_sources_fixture())
        if "list sink-inputs" in joined:
            return json.dumps(SINK_INPUTS_FIXTURE)
        if "list source-outputs" in joined:
            return json.dumps(SOURCE_OUTPUTS_FIXTURE)
        if "list cards" in joined:
            return json.dumps(CARDS_FIXTURE)
    if "get-default-sink" in joined:
        return ONBOARD + "\n"
    if "get-default-source" in joined:
        return USB_SOURCE + "\n"
    if "list sink-inputs" in joined:
        return SINK_TEXT
    if "list source-outputs" in joined:
        return SOURCE_TEXT
    return ""


def _sinks_fixture():
    return [
        {"index": 0, "name": USB_SINK, "description": USB_DESC,
         "properties": {"device.description": USB_DESC},
         "ports": [], "active_port": ""},
        {"index": 1, "name": "alsa_output.pci-0000_10_00.1.hdmi-stereo",
         "description": "Radeon HDMI", "properties": {}, "ports": [],
         "active_port": ""},
        {"index": 2, "name": ONBOARD, "description": ONBOARD_DESC,
         "properties": {"device.description": ONBOARD_DESC},
         "ports": [{"name": "analog-output-lineout", "description": "Line Out",
                    "type": "Line", "availability": "available"},
                   {"name": "analog-output-headphones",
                    "description": "Headphones", "type": "Headphones",
                    "availability": "not available"}],
         "active_port": "analog-output-lineout"},
    ]


def _sources_fixture():
    return [
        {"index": 0, "name": USB_SINK + ".monitor",
         "description": "Monitor of " + USB_DESC, "properties": {},
         "ports": [], "active_port": ""},
        {"index": 1, "name": USB_SOURCE, "description": USB_DESC,
         "properties": {"device.description": USB_DESC}, "ports": [],
         "active_port": ""},
    ]


def load_app_module():
    """Import spaced-sound-manager.py (a hyphenated file) headless."""
    spec = importlib.util.spec_from_file_location("spaced_sound_manager_app",
                                                  str(APP))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _port(name, raw, available=True):
    return types.SimpleNamespace(name=name, available=available, raw=raw)


def _device(raw=ONBOARD, friendly=ONBOARD_DESC, ports=(), active_port=""):
    return types.SimpleNamespace(raw=raw, friendly=friendly, ports=list(ports),
                                 active_port=active_port, is_input=False,
                                 is_default=False, detail="")


class CardAndPortTests(unittest.TestCase):
    """Backend: card profiles, connector switches, stream moves."""

    def test_profiles_come_from_the_cards_json(self):
        b = spaced_sound.PactlBackend(runner=_devices_runner)
        profiles = b.profiles(ONBOARD)
        self.assertIn(("output:analog-stereo", "Analog Stereo Output", True),
                      profiles)
        self.assertIn(("off", "Off", False), profiles)

    def test_profiles_resolve_a_usb_device_to_its_card(self):
        b = spaced_sound.PactlBackend(runner=_devices_runner)
        self.assertEqual([p[0] for p in b.profiles(USB_SINK)],
                         ["off", "output:analog-stereo", "input:analog-stereo"])

    def test_profiles_are_empty_for_an_unknown_device(self):
        b = spaced_sound.PactlBackend(runner=_devices_runner)
        self.assertEqual(b.profiles("not-a-device"), [])

    def test_set_profile_writes_the_card_name(self):
        seen = []
        b = spaced_sound.PactlBackend(runner=lambda a: (
            seen.append(list(a)) or _devices_runner(a)))
        b.set_profile(ONBOARD, "off")
        self.assertIn(["set-card-profile", ONBOARD_CARD, "off"], seen)

    def test_set_port_writes_sink_or_source(self):
        seen = []
        b = spaced_sound.PactlBackend(runner=lambda a: (
            seen.append(list(a)) or _devices_runner(a)))
        b.set_port(ONBOARD, "analog-output-headphones")
        b.set_port(USB_SOURCE, "analog-input-mic")
        self.assertIn(["set-sink-port", ONBOARD, "analog-output-headphones"],
                      seen)
        self.assertIn(["set-source-port", USB_SOURCE, "analog-input-mic"],
                      seen)

    def test_move_stream_picks_the_right_command(self):
        seen = []
        b = spaced_sound.PactlBackend(runner=lambda a: (
            seen.append(list(a)) or _devices_runner(a)))
        b.move_stream("playing", "12", ONBOARD)
        b.move_stream("recording", "3", USB_SOURCE)
        self.assertIn(["move-sink-input", "12", ONBOARD], seen)
        self.assertIn(["move-source-output", "3", USB_SOURCE], seen)

    def test_card_name_derivation_for_pci_and_usb(self):
        self.assertEqual(spaced_sound.PactlBackend._card_for(ONBOARD),
                         ONBOARD_CARD)
        self.assertEqual(spaced_sound.PactlBackend._card_for(USB_SINK),
                         USB_CARD)
        self.assertEqual(spaced_sound.PactlBackend._card_for(USB_SOURCE),
                         USB_CARD)


class StreamListTests(unittest.TestCase):
    """Backend: streams() carries every key the Applications page reads."""

    KEYS = ("name", "kind", "id", "route", "volume", "levels")

    def test_playing_and_recording_streams_carry_the_ui_keys(self):
        b = spaced_sound.PactlBackend(runner=_devices_runner)
        streams = b.streams()
        self.assertEqual(len(streams), 2)
        playing = next(s for s in streams if s["kind"] == "playing")
        recording = next(s for s in streams if s["kind"] == "recording")
        for s in streams:
            for key in self.KEYS:
                self.assertIn(key, s)
        self.assertEqual(playing["name"], "Firefox")
        self.assertEqual(playing["id"], "sink-input-12")
        self.assertEqual(playing["route"], ONBOARD_DESC)
        self.assertEqual(playing["volume"], 60)
        self.assertEqual(playing["icon"], "firefox-esr")
        self.assertEqual(recording["route"], USB_DESC)
        self.assertEqual(recording["volume"], 100)  # no data -> safe default

    def test_the_app_row_can_consume_every_stream_without_keyerror(self):
        b = spaced_sound.PactlBackend(runner=_devices_runner)
        for s in b.streams():
            s["name"]
            s["route"]
            s["levels"]
            s["volume"]
            s.get("icon", "application-x-executable-symbolic")

    def test_text_fallback_also_fills_every_key(self):
        def runner(args, seen=None):
            joined = " ".join(args)
            if "-f json" in joined and (
                    "list sink-inputs" in joined
                    or "list source-outputs" in joined):
                raise spaced_sound.BackendUnavailable("no -f json")
            return _devices_runner(args)
        b = spaced_sound.PactlBackend(runner=runner)
        streams = b.streams()
        self.assertEqual(len(streams), 2)
        for s in streams:
            for key in self.KEYS:
                self.assertIn(key, s)
        playing = next(s for s in streams if s["kind"] == "playing")
        self.assertEqual(playing["id"], "12")
        self.assertEqual(playing["route"], ONBOARD_DESC)
        self.assertEqual(playing["volume"], 60)


class FakeBackendAdditionsTests(unittest.TestCase):
    def test_fake_records_port_profile_and_move_calls(self):
        b = spaced_sound.FakeBackend()
        b.set_port(ONBOARD, "analog-output-headphones")
        b.set_profile(ONBOARD, "off")
        b.move_stream("playing", "sink-input-1", ONBOARD)
        self.assertIn(("set-port", ONBOARD, "analog-output-headphones"),
                      b.calls)
        self.assertIn(("set-profile", ONBOARD, "off"), b.calls)
        self.assertIn(("move-stream", "playing", "sink-input-1", ONBOARD),
                      b.calls)

    def test_fake_profiles_are_deterministic(self):
        b = spaced_sound.FakeBackend()
        self.assertEqual(b.profiles(b._outputs[0].raw),
                         [("analog-stereo", "Analog Stereo", True),
                          ("off", "Off", False)])
        self.assertEqual(b.profiles("nope"), [])

    def test_fake_streams_carry_an_id_for_moving(self):
        b = spaced_sound.FakeBackend()
        for s in b.streams():
            self.assertTrue(s.get("id"))


class DeviceSettingsHandlerTests(unittest.TestCase):
    """UI: the handlers behind the formerly dead controls."""

    def setUp(self):
        self.mod = load_app_module()

    def test_connector_switch_writes_the_port_token(self):
        calls = []

        class Backend:
            def set_port(self, raw, port):
                calls.append((raw, port))

        ports = [_port("Line Out", "analog-output-lineout"),
                 _port("Headphones", "analog-output-headphones", False)]
        dev = _device(ports=ports, active_port="analog-output-lineout")
        statuses = []
        stub = types.SimpleNamespace(
            backend=Backend(),
            _devices=lambda: [dev],
            _set_status=lambda text, kind="ok": statuses.append((text, kind)),
            _reload=lambda: None,
            GLib=types.SimpleNamespace(idle_add=lambda fn, *a: fn()))
        self.mod.SoundManager._set_port(stub, types.SimpleNamespace(
            get_active=lambda: 1), ONBOARD)
        self.assertEqual(calls, [(ONBOARD, "analog-output-headphones")])
        self.assertEqual(statuses[-1][1], "ok")

    def test_connector_switch_that_fails_reports_and_does_not_reload(self):
        reloads = []

        class Backend:
            def set_port(self, raw, port):
                raise spaced_sound.BackendUnavailable("port is gone")

        ports = [_port("Line Out", "analog-output-lineout"),
                 _port("Headphones", "analog-output-headphones")]
        dev = _device(ports=ports, active_port="analog-output-lineout")
        statuses = []
        stub = types.SimpleNamespace(
            backend=Backend(),
            _devices=lambda: [dev],
            _set_status=lambda text, kind="ok": statuses.append((text, kind)),
            _reload=lambda: reloads.append(True),
            GLib=types.SimpleNamespace(idle_add=lambda fn, *a: fn()))
        self.mod.SoundManager._set_port(stub, types.SimpleNamespace(
            get_active=lambda: 1), ONBOARD)
        self.assertEqual(reloads, [])
        self.assertEqual(statuses[-1][1], "warn")
        self.assertIn("port is gone", statuses[-1][0])

    def test_a_device_that_vanished_does_not_crash_the_handler(self):
        calls = []

        class Backend:
            def set_port(self, raw, port):
                calls.append((raw, port))

        stub = types.SimpleNamespace(
            backend=Backend(),
            _devices=lambda: [],  # hot-unplug between build and click
            _set_status=lambda text, kind="ok": None,
            _reload=lambda: None,
            GLib=types.SimpleNamespace(idle_add=lambda fn, *a: fn()))
        self.mod.SoundManager._set_port(stub, types.SimpleNamespace(
            get_active=lambda: 0), ONBOARD)
        self.assertEqual(calls, [])

    def test_profile_switch_writes_the_profile_name(self):
        calls = []

        class Backend:
            def profiles(self, raw):
                return [("off", "Off", False),
                        ("output:analog-stereo", "Analog Stereo Output", True)]

            def set_profile(self, raw, profile):
                calls.append((raw, profile))

        statuses = []
        stub = types.SimpleNamespace(
            backend=Backend(),
            _set_status=lambda text, kind="ok": statuses.append((text, kind)),
            _reload=lambda: None,
            GLib=types.SimpleNamespace(idle_add=lambda fn, *a: fn()))
        self.mod.SoundManager._set_profile(stub, types.SimpleNamespace(
            get_active=lambda: 0), ONBOARD)
        self.assertEqual(calls, [(ONBOARD, "off")])
        self.assertEqual(statuses[-1][1], "ok")

    def test_profile_switch_that_fails_reports_and_does_not_reload(self):
        reloads = []

        class Backend:
            def profiles(self, raw):
                return [("off", "Off", False)]

            def set_profile(self, raw, profile):
                raise spaced_sound.BackendUnavailable("card is busy")

        statuses = []
        stub = types.SimpleNamespace(
            backend=Backend(),
            _set_status=lambda text, kind="ok": statuses.append((text, kind)),
            _reload=lambda: reloads.append(True),
            GLib=types.SimpleNamespace(idle_add=lambda fn, *a: fn()))
        self.mod.SoundManager._set_profile(stub, types.SimpleNamespace(
            get_active=lambda: 0), ONBOARD)
        self.assertEqual(reloads, [])
        self.assertEqual(statuses[-1][1], "warn")

    def test_device_settings_apply_writes_port_then_profile(self):
        calls = []

        class Backend:
            def set_port(self, raw, port):
                calls.append(("port", raw, port))

            def profiles(self, raw):
                return [("off", "Off", False),
                        ("output:analog-stereo", "Analog Stereo Output", True)]

            def set_profile(self, raw, profile):
                calls.append(("profile", raw, profile))

        ports = [_port("Line Out", "analog-output-lineout"),
                 _port("Headphones", "analog-output-headphones")]
        dev = _device(ports=ports, active_port="analog-output-lineout")
        statuses = []
        reloads = []
        stub = types.SimpleNamespace(
            backend=Backend(),
            _set_status=lambda text, kind="ok": statuses.append((text, kind)),
            _reload=lambda: reloads.append(True))
        port_combo = types.SimpleNamespace(get_active=lambda: 1)
        profile_combo = types.SimpleNamespace(get_active=lambda: 0)
        self.mod.SoundManager._device_settings_apply(
            stub, None, ONBOARD, dev, port_combo, profile_combo)
        self.assertEqual(calls, [("port", ONBOARD, "analog-output-headphones"),
                                 ("profile", ONBOARD, "off")])
        self.assertEqual(reloads, [True])
        self.assertEqual(statuses[-1][1], "ok")

    def test_device_settings_apply_stops_when_the_connector_fails(self):
        calls = []

        class Backend:
            def set_port(self, raw, port):
                raise spaced_sound.BackendUnavailable("connector is gone")

            def profiles(self, raw):
                return [("off", "Off", False)]

            def set_profile(self, raw, profile):
                calls.append(("profile", raw, profile))

        ports = [_port("Line Out", "analog-output-lineout"),
                 _port("Headphones", "analog-output-headphones")]
        dev = _device(ports=ports, active_port="analog-output-lineout")
        statuses = []
        stub = types.SimpleNamespace(
            backend=Backend(),
            _set_status=lambda text, kind="ok": statuses.append((text, kind)),
            _reload=lambda: None)
        port_combo = types.SimpleNamespace(get_active=lambda: 1)
        profile_combo = types.SimpleNamespace(get_active=lambda: 0)
        self.mod.SoundManager._device_settings_apply(
            stub, None, ONBOARD, dev, port_combo, profile_combo)
        self.assertEqual(calls, [])  # the profile write never happened
        self.assertEqual(statuses[-1][1], "warn")


class MoveStreamHandlerTests(unittest.TestCase):
    def setUp(self):
        self.mod = load_app_module()

    def test_move_writes_the_stream_to_the_chosen_device(self):
        calls = []

        class Backend:
            def move_stream(self, kind, stream_id, target):
                calls.append((kind, stream_id, target))

        targets = [_device(USB_SINK, USB_DESC), _device(ONBOARD, ONBOARD_DESC)]
        statuses = []
        reloads = []
        stub = types.SimpleNamespace(
            backend=Backend(),
            _set_status=lambda text, kind="ok": statuses.append((text, kind)),
            _reload=lambda: reloads.append(True))
        stream = {"name": "Firefox", "kind": "playing", "id": "sink-input-12"}
        combo = types.SimpleNamespace(get_active=lambda: 1)
        self.mod.SoundManager._move_stream_apply(
            stub, None, stream, combo, targets)
        self.assertEqual(calls, [("playing", "sink-input-12", ONBOARD)])
        self.assertEqual(reloads, [True])
        self.assertIn(ONBOARD_DESC, statuses[-1][0])

    def test_a_stream_without_an_id_reports_instead_of_crashing(self):
        statuses = []
        stub = types.SimpleNamespace(
            backend=object(),
            _set_status=lambda text, kind="ok": statuses.append((text, kind)),
            _reload=lambda: None)
        stream = {"name": "Firefox", "kind": "playing"}
        combo = types.SimpleNamespace(get_active=lambda: 0)
        self.mod.SoundManager._move_stream_apply(
            stub, None, stream, combo, [_device(ONBOARD, ONBOARD_DESC)])
        self.assertEqual(statuses[-1][1], "warn")
        self.assertIn("stream id", statuses[-1][0])

    def test_a_failed_move_reports_and_does_not_reload(self):
        reloads = []

        class Backend:
            def move_stream(self, kind, stream_id, target):
                raise spaced_sound.BackendUnavailable("stream ended")

        statuses = []
        stub = types.SimpleNamespace(
            backend=Backend(),
            _set_status=lambda text, kind="ok": statuses.append((text, kind)),
            _reload=lambda: reloads.append(True))
        stream = {"name": "Firefox", "kind": "playing", "id": "sink-input-12"}
        combo = types.SimpleNamespace(get_active=lambda: 0)
        self.mod.SoundManager._move_stream_apply(
            stub, None, stream, combo, [_device(ONBOARD, ONBOARD_DESC)])
        self.assertEqual(reloads, [])
        self.assertEqual(statuses[-1][1], "warn")


class TestSoundTests(unittest.TestCase):
    """Issue #480: the test sound plays on the sink, never on a monitor."""

    def setUp(self):
        self.mod = load_app_module()

    def _stub(self, spawned, statuses, which="/usr/bin/paplay",
              devices=None):
        return types.SimpleNamespace(
            _which=lambda exe: which if exe == "paplay" else None,
            _spawn=lambda argv: spawned.append(list(argv)),
            _set_status=lambda text, kind="ok": statuses.append((text, kind)),
            _devices=lambda: devices if devices is not None
            else [_device(ONBOARD, ONBOARD_DESC)])

    def test_it_plays_on_the_sink_and_names_the_device(self):
        spawned, statuses = [], []
        stub = self._stub(spawned, statuses)
        self.mod.TEST_SOUND = str(WAV)
        self.mod.SoundManager._play_test_sound(stub, ONBOARD)
        self.assertEqual(len(spawned), 1)
        argv = spawned[0]
        self.assertEqual(argv[0], "/usr/bin/paplay")
        self.assertEqual(argv[1], "--device=%s" % ONBOARD)
        self.assertNotIn(".monitor", argv[1])
        self.assertEqual(argv[2], str(WAV))
        self.assertEqual(statuses[-1][1], "ok")
        self.assertIn(ONBOARD_DESC, statuses[-1][0])

    def test_it_reports_when_no_player_is_installed(self):
        spawned, statuses = [], []
        stub = self._stub(spawned, statuses, which=None)
        self.mod.SoundManager._play_test_sound(stub, ONBOARD)
        self.assertEqual(spawned, [])
        self.assertEqual(statuses[-1][1], "warn")

    def test_it_reports_when_the_sound_file_is_missing(self):
        spawned, statuses = [], []
        stub = self._stub(spawned, statuses)
        self.mod.TEST_SOUND = "/nonexistent/sound-test.wav"
        self.mod.SoundManager._play_test_sound(stub, ONBOARD)
        self.assertEqual(spawned, [])
        self.assertEqual(statuses[-1][1], "warn")
        self.assertIn("missing", statuses[-1][0])

    def test_the_shipped_sound_file_exists_and_is_a_wav(self):
        self.assertTrue(WAV.is_file())
        with WAV.open("rb") as fh:
            self.assertEqual(fh.read(4), b"RIFF")
            self.assertIn(b"WAVE", fh.read(8))

    def test_the_button_never_plays_against_the_fake_backend(self):
        mod = self.mod
        played = []
        stub = types.SimpleNamespace(
            backend=spaced_sound.FakeBackend(), preview=False,
            _play_test_sound=lambda raw: played.append(raw))
        mod.SoundManager._test_sound(stub, None, ONBOARD)
        self.assertEqual(played, [])


class IconAndPackagingTests(unittest.TestCase):
    def test_the_desktop_entry_uses_the_app_icon(self):
        text = DESKTOP.read_text(encoding="utf-8")
        self.assertIn("Icon=spaced-sound-manager", text)
        self.assertNotIn("Icon=multimedia-volume-control", text)

    def test_the_icon_ships_in_hicolor_scalable(self):
        self.assertTrue(ICON.is_file())
        text = ICON.read_text(encoding="utf-8")
        self.assertIn("<svg", text)
        self.assertIn("viewBox", text)

    def test_the_sound_file_is_packaged(self):
        build = (ROOT / "scripts/iso/build-local-packages.sh").read_text(
            encoding="utf-8")
        self.assertIn("usr/share/sounds/spaced", build)

    def test_every_formerly_dead_control_now_has_a_handler(self):
        src = APP.read_text(encoding="utf-8")
        self.assertIn('dev_btn.connect("clicked", self._device_settings', src)
        self.assertIn('make.connect("clicked", self._use_device', src)
        self.assertIn('move.connect("clicked", self._move_stream', src)
        self.assertIn('combo.connect("changed", self._set_port', src)
        self.assertIn('combo.connect("changed", self._set_profile', src)

    def test_the_about_dialog_carries_the_logo_icon(self):
        src = APP.read_text(encoding="utf-8")
        self.assertIn('dlg.set_logo_icon_name("spaced-sound-manager")', src)
        self.assertIn('self.win.set_icon_name("spaced-sound-manager")', src)

    def test_the_test_sound_nothing_targets_a_monitor(self):
        src = APP.read_text(encoding="utf-8")
        self.assertNotIn("--device=%s.monitor", src)


class RenderTests(unittest.TestCase):
    """The pages really build under Xvfb with the new combos and handlers."""

    def test_all_pages_build_and_reload_with_fake_data(self):
        if shutil.which("xvfb-run") is None:
            self.skipTest("no xvfb-run")
        script = (
            "import sys, importlib.util\n"
            "sys.path.insert(0, %r)\n"
            "spec = importlib.util.spec_from_file_location('app', %r)\n"
            "m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)\n"
            "import spaced_sound, spaced_family_style as family\n"
            "app = m.SoundManager(spaced_sound.FakeBackend(), family.palette_for(True))\n"
            "for page in m.PAGES:\n"
            "    app._switch_page(None, page)\n"
            "app._reload()\n"
            "dlg = app._build_about_dialog()\n"
            "dlg.destroy()\n"
            "print('OK')\n"
            % (str(LIB), str(APP))
        )
        proc = subprocess.run(
            ["xvfb-run", "-a", sys.executable, "-c", script],
            capture_output=True, text=True, timeout=60,
            env={**dict(os.environ), "NO_AT_BRIDGE": "1"})
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("OK", proc.stdout)


if __name__ == "__main__":
    unittest.main()