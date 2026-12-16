"""Issue #467: readable output names, switching with a USB DAC plugged in,
and the two dead buttons of the Spaced Sound Manager.

Fake data only. The backend is driven through an injected ``pactl`` runner fed
a recorded ``pactl -f json list sinks`` fixture of this machine's shape: one
USB audio sink, the onboard analog card with Line Out + Headphones ports, and
two HDMI sinks (Radeon and the NVIDIA AD103). No real sound device is opened,
no sound is played and no microphone is touched. The UI buttons are checked at
the source level and by calling their handlers on a stub, so no display is
needed for this file.
"""

import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LIB = ROOT / "overlays/usr/lib/spaced-linux"
sys.path.insert(0, str(LIB))

import spaced_sound  # noqa: E402

APP = ROOT / "overlays/usr/lib/spaced-linux/spaced-sound-manager.py"

# The four outputs of this machine, by raw server name.
USB_SINK = "alsa_output.usb-Generic_Blue_Microphones_000000000000-00.analog-stereo"
ONBOARD = "alsa_output.pci-0000_10_00.6.analog-stereo"
HDMI_RADEON = "alsa_output.pci-0000_10_00.1.hdmi-stereo"
HDMI_NVIDIA = "alsa_output.pci-0000_01_00.1.hdmi-stereo"

USB_DESC = "Blue Microphones Analog Stereo"
ONBOARD_DESC = "Built-in Audio Analog Stereo"
RADEON_DESC = "Radeon High Definition Audio Controller Digital Stereo (HDMI)"
NVIDIA_DESC = "AD103 High Definition Audio Controller Digital Stereo (HDMI)"


def _port(name, description, ptype, availability):
    return {"name": name, "description": description, "type": ptype,
            "availability": availability}


def _sink(index, name, description, *, driver, bus, card_name="",
          profile_desc="Analog Stereo", ports=(), active_port="",
          mute=False, percent="100%"):
    return {
        "index": index,
        "name": name,
        "description": description,
        "state": "IDLE",
        "mute": mute,
        "volume": {"front-left": {"value_percent": percent + "%"},
                   "front-right": {"value_percent": percent + "%"}},
        "base_volume": {"value_percent": percent + "%"},
        "properties": {
            "device.description": description,
            "alsa.driver_name": driver,
            "device.bus": bus,
            "alsa.card_name": card_name,
            "device.profile.name": "analog-stereo",
            "device.profile.description": profile_desc,
        },
        "ports": list(ports),
        "active_port": active_port,
    }


# This machine's shape: USB sink, onboard analog (Line Out available,
# Headphones not), Radeon HDMI (available) and NVIDIA AD103 HDMI (not).
SINKS_FIXTURE = [
    _sink(0, USB_SINK, USB_DESC, driver="snd_usb_audio", bus="usb",
          card_name="Blue Microphones",
          ports=[_port("analog-output-speaker", "Speakers", "Speaker",
                       "availability unknown")],
          active_port="analog-output-speaker"),
    _sink(1, HDMI_RADEON, RADEON_DESC, driver="snd_hda_intel", bus="pci",
          card_name="HD-Audio Generic", profile_desc="Digital Stereo (HDMI)",
          ports=[_port("hdmi-output-0", "HDMI / DisplayPort", "HDMI",
                       "available")],
          active_port="hdmi-output-0"),
    _sink(2, ONBOARD, ONBOARD_DESC, driver="snd_hda_intel", bus="pci",
          card_name="HD-Audio Generic",
          ports=[_port("analog-output-lineout", "Line Out", "Line",
                       "available"),
                 _port("analog-output-headphones", "Headphones",
                       "Headphones", "not available")],
          active_port="analog-output-lineout", percent="77%"),
    _sink(3, HDMI_NVIDIA, NVIDIA_DESC, driver="snd_hda_intel", bus="pci",
          card_name="HDA NVidia", profile_desc="Digital Stereo (HDMI)",
          ports=[_port("hdmi-output-0", "HDMI / DisplayPort", "HDMI",
                       "not available")],
          active_port="hdmi-output-0"),
]

SOURCES_FIXTURE = [
    {
        "index": 0,
        "name": USB_SINK + ".monitor",
        "description": "Monitor of " + USB_DESC,
        "state": "IDLE",
        "mute": False,
        "volume": {"front-left": {"value_percent": "100%"}},
        "properties": {"device.description": "Monitor of " + USB_DESC,
                       "alsa.driver_name": "snd_usb_audio",
                       "device.bus": "usb"},
        "ports": [],
        "active_port": "",
    },
    {
        "index": 1,
        "name": "alsa_input.usb-Generic_Blue_Microphones_000000000000-00.analog-stereo",
        "description": USB_DESC,
        "state": "IDLE",
        "mute": False,
        "volume": {"front-left": {"value_percent": "80%"}},
        "properties": {"device.description": USB_DESC,
                       "alsa.driver_name": "snd_usb_audio",
                       "device.bus": "usb",
                       "device.profile.description": "Analog Stereo"},
        "ports": [_port("analog-input-mic", "Microphone", "Mic",
                        "available")],
        "active_port": "analog-input-mic",
    },
]


def _fixture_runner(args, seen=None):
    """The fake pactl: JSON like this machine's pulseaudio 17."""
    joined = " ".join(args)
    if seen is not None:
        seen.append(list(args))
    if "-f json" in joined:
        if "list sinks" in joined:
            return json.dumps(SINKS_FIXTURE)
        if "list sources" in joined:
            return json.dumps(SOURCES_FIXTURE)
    if "get-default-sink" in joined:
        return ONBOARD + "\n"
    if "get-default-source" in joined:
        return "alsa_input.usb-Generic_Blue_Microphones_000000000000-00.analog-stereo\n"
    return ""


def load_app_module():
    """Import spaced-sound-manager.py (a hyphenated file) headless."""
    spec = importlib.util.spec_from_file_location("spaced_sound_manager_app",
                                                  str(APP))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class OutputListNameTests(unittest.TestCase):
    """Step 1: every sink by its human name, the default marked."""

    def setUp(self):
        self.backend = spaced_sound.PactlBackend(runner=_fixture_runner)
        self.devices = self.backend.devices()
        self.outputs = [d for d in self.devices if not d.is_input]

    def test_every_sink_is_listed_by_its_human_description(self):
        by_raw = {d.raw: d for d in self.outputs}
        self.assertEqual(len(self.outputs), 4)
        self.assertEqual(by_raw[USB_SINK].friendly, USB_DESC)
        self.assertEqual(by_raw[ONBOARD].friendly, ONBOARD_DESC)
        self.assertEqual(by_raw[HDMI_RADEON].friendly, RADEON_DESC)
        self.assertEqual(by_raw[HDMI_NVIDIA].friendly, NVIDIA_DESC)

    def test_no_alsa_name_or_function_string_is_shown_as_a_name(self):
        for d in self.devices:
            self.assertNotIn("alsa_", d.friendly)
            self.assertNotIn("pci-", d.friendly)
            self.assertNotIn("snd_", d.friendly)

    def test_the_current_default_sink_is_marked(self):
        default = [d for d in self.outputs if d.is_default]
        self.assertEqual(len(default), 1)
        self.assertEqual(default[0].raw, ONBOARD)

    def test_monitor_sources_are_not_listed_as_microphones(self):
        inputs = [d for d in self.devices if d.is_input]
        self.assertEqual(len(inputs), 1)
        self.assertEqual(inputs[0].friendly, USB_DESC)

    def test_volume_and_mute_come_from_the_json(self):
        by_raw = {d.raw: d for d in self.outputs}
        self.assertEqual(by_raw[ONBOARD].volume, 77)
        self.assertFalse(by_raw[ONBOARD].muted)


class PortListTests(unittest.TestCase):
    """Step 1: every port of a multi-port card by its human name."""

    def setUp(self):
        self.backend = spaced_sound.PactlBackend(runner=_fixture_runner)
        self.by_raw = {d.raw: d for d in self.backend.devices()}

    def test_onboard_card_lists_line_out_and_headphones_by_name(self):
        ports = self.by_raw[ONBOARD].ports
        self.assertEqual([p.name for p in ports], ["Line Out", "Headphones"])
        self.assertTrue(ports[0].available)
        self.assertFalse(ports[1].available)

    def test_hdmi_card_lists_its_port_by_name(self):
        ports = self.by_raw[HDMI_RADEON].ports
        self.assertEqual([p.name for p in ports], ["HDMI / DisplayPort"])
        self.assertTrue(ports[0].available)

    def test_unknown_availability_does_not_claim_disconnected(self):
        ports = self.by_raw[USB_SINK].ports
        self.assertEqual([p.name for p in ports], ["Speakers"])
        self.assertTrue(ports[0].available)
        self.assertTrue(self.by_raw[USB_SINK].available)


class SwitchMovesStreamsTests(unittest.TestCase):
    """Step 2: selecting an output sets the default AND moves the streams."""

    def test_set_default_sink_then_move_every_playing_stream(self):
        seen = []
        sink_inputs = [
            {"index": 12, "id": "sink-input-12", "name": "Firefox"},
            {"index": 15, "id": "sink-input-15", "name": "VLC"},
        ]

        def runner(args):
            seen.append(list(args))
            joined = " ".join(args)
            if "-f json" in joined and "list sink-inputs" in joined:
                return json.dumps(sink_inputs)
            return _fixture_runner(args)

        backend = spaced_sound.PactlBackend(runner=runner)
        backend.set_default_output(ONBOARD)
        self.assertEqual(seen[0], ["set-default-sink", ONBOARD])
        moves = [a for a in seen if a[0] == "move-sink-input"]
        self.assertEqual(moves, [
            ["move-sink-input", "12", ONBOARD],
            ["move-sink-input", "15", ONBOARD],
        ])

    def test_a_move_that_fails_does_not_break_the_switch(self):
        seen = []

        def runner(args):
            seen.append(list(args))
            joined = " ".join(args)
            if "-f json" in joined and "list sink-inputs" in joined:
                return json.dumps([{"index": 12}])
            if "move-sink-input" in joined:
                raise spaced_sound.BackendUnavailable("stream busy")
            return _fixture_runner(args)

        backend = spaced_sound.PactlBackend(runner=runner)
        backend.set_default_output(ONBOARD)  # must not raise
        self.assertEqual(seen[0], ["set-default-sink", ONBOARD])

    def test_selecting_the_other_output_works_with_the_dac_plugged_in(self):
        seen = []
        backend = spaced_sound.PactlBackend(runner=lambda a: (
            seen.append(list(a)) or _fixture_runner(a)))
        # The USB DAC is still listed; picking the onboard speakers is a
        # plain default-sink write, nothing about unplugging anything.
        backend.set_default_output(ONBOARD)
        self.assertIn(["set-default-sink", ONBOARD], seen)
        self.assertIn(USB_SINK, {d.raw for d in backend.devices()})


class AboutButtonTests(unittest.TestCase):
    """Step 3: the About button opens a dialog with name/version/licence/site."""

    def test_the_about_button_has_a_clicked_handler(self):
        src = APP.read_text(encoding="utf-8")
        self.assertIn('info_btn.connect("clicked", self._show_about)', src)
        self.assertIn('dlg.set_program_name', src)
        self.assertIn('dlg.set_version', src)
        self.assertIn('dlg.set_license', src)
        self.assertIn('dlg.set_website', src)

    def test_about_details_carry_name_version_licence_and_website(self):
        mod = load_app_module()
        with tempfile.NamedTemporaryFile("w", suffix=".release",
                                         delete=False) as fh:
            fh.write('VERSION_ID="12.26.1"\n'
                     'HOME_URL="https://github.com/crhy/spaced"\n')
            path = fh.name
        try:
            info = mod._about_details(release_path=path)
        finally:
            os.unlink(path)
        self.assertEqual(info["name"], "Spaced Sound Manager")
        self.assertEqual(info["version"], "12.26.1")
        self.assertIn("GNU General Public License", info["license"])
        self.assertEqual(info["website"], "https://github.com/crhy/spaced")

    def test_about_details_fall_back_without_an_os_release(self):
        mod = load_app_module()
        info = mod._about_details(release_path="/nonexistent/os-release")
        self.assertEqual(info["name"], "Spaced Sound Manager")
        self.assertTrue(info["version"])
        self.assertEqual(info["website"], "https://github.com/crhy/spaced")


class OldPreferencesButtonTests(unittest.TestCase):
    """Step 3: the old-preferences button spawns classic, then falls back."""

    def test_the_button_has_a_clicked_handler(self):
        src = APP.read_text(encoding="utf-8")
        self.assertIn('self._open_old_sound_preferences', src)

    def test_classic_is_spawned_detached_when_present(self):
        mod = load_app_module()
        spawned = []
        stub = types.SimpleNamespace(
            _spawn=lambda argv: spawned.append(list(argv)),
            _set_status=lambda text, kind="ok": None,
            _which=lambda exe: "/usr/bin/" + exe
            if exe == "mate-volume-control-classic" else None)
        mod.SoundManager._open_old_sound_preferences(stub, None)
        self.assertEqual(spawned, [["/usr/bin/mate-volume-control-classic"]])

    def test_it_falls_back_to_mate_volume_control(self):
        mod = load_app_module()
        spawned = []
        stub = types.SimpleNamespace(
            _spawn=lambda argv: spawned.append(list(argv)),
            _set_status=lambda text, kind="ok": None,
            _which=lambda exe: "/usr/bin/" + exe
            if exe == "mate-volume-control" else None)
        mod.SoundManager._open_old_sound_preferences(stub, None)
        self.assertEqual(spawned, [["/usr/bin/mate-volume-control"]])

    def test_it_says_so_when_neither_app_is_installed(self):
        mod = load_app_module()
        spawned = []
        statuses = []
        stub = types.SimpleNamespace(
            _spawn=lambda argv: spawned.append(list(argv)),
            _set_status=lambda text, kind="ok": statuses.append((text, kind)),
            _which=lambda exe: None)
        mod.SoundManager._open_old_sound_preferences(stub, None)
        self.assertEqual(spawned, [])
        self.assertEqual(len(statuses), 1)
        self.assertEqual(statuses[0][1], "warn")
        self.assertIn("old Sound Preferences", statuses[0][0])


class FailedSwitchStatusTests(unittest.TestCase):
    """Step 4: a failed switch shows the error in the window."""

    def test_a_failed_switch_shows_the_error_and_no_reload(self):
        mod = load_app_module()
        statuses = []
        reloads = []

        class RaisingBackend:
            def set_default_output(self, raw):
                raise spaced_sound.BackendUnavailable("socket is gone")

        stub = types.SimpleNamespace(
            backend=RaisingBackend(),
            _set_status=lambda text, kind="ok": statuses.append((text, kind)),
            _reload=lambda: reloads.append(True),
            _devices=lambda: [types.SimpleNamespace(raw=ONBOARD,
                                                    friendly=ONBOARD_DESC)])
        mod.SoundManager._use_device(stub, None, ONBOARD, False)
        self.assertEqual(len(statuses), 1)
        self.assertEqual(statuses[0][1], "warn")
        self.assertIn("socket is gone", statuses[0][0])
        self.assertIn(ONBOARD_DESC, statuses[0][0])
        self.assertEqual(reloads, [])

    def test_a_successful_switch_reports_the_new_output(self):
        mod = load_app_module()
        statuses = []
        reloads = []

        class RecordingBackend:
            def set_default_output(self, raw):
                statuses.append(("set", raw))

        stub = types.SimpleNamespace(
            backend=RecordingBackend(),
            _set_status=lambda text, kind="ok": statuses.append((text, kind)),
            _reload=lambda: reloads.append(True),
            _devices=lambda: [types.SimpleNamespace(raw=ONBOARD,
                                                    friendly=ONBOARD_DESC)])
        mod.SoundManager._use_device(stub, None, ONBOARD, False)
        self.assertEqual(reloads, [True])
        final = statuses[-1]
        self.assertEqual(final[1], "ok")
        self.assertIn(ONBOARD_DESC, final[0])


class DialogRenderTests(unittest.TestCase):
    """The about dialog really builds under Xvfb with its four fields."""

    def test_about_dialog_carries_the_four_fields(self):
        if shutil.which("xvfb-run") is None:
            self.skipTest("no xvfb-run")
        script = (
            "import sys, importlib.util, json\n"
            "sys.path.insert(0, %r)\n"
            "spec = importlib.util.spec_from_file_location('app', %r)\n"
            "m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)\n"
            # Read Spaced's own os-release, not the host's: on a build or CI
            # machine /etc/os-release names another distribution's website.
            "import functools\n"
            "m._about_details = functools.partial(m._about_details, %r)\n"
            "import spaced_sound, spaced_family_style as family\n"
            "app = m.SoundManager(spaced_sound.FakeBackend(), family.palette_for(True))\n"
            "dlg = app._build_about_dialog()\n"
            "print(json.dumps([dlg.get_program_name(), dlg.get_version(),\n"
            "                  dlg.get_license(), dlg.get_website()]))\n"
            % (str(LIB), str(APP), str(ROOT / "overlays/etc/os-release"))
        )
        proc = subprocess.run(
            ["xvfb-run", "-a", sys.executable, "-c", script],
            capture_output=True, text=True, timeout=60,
            env={**dict(os.environ), "NO_AT_BRIDGE": "1"})
        self.assertEqual(proc.returncode, 0, proc.stderr)
        name, version, licence, website = json.loads(proc.stdout.strip())
        self.assertEqual(name, "Spaced Sound Manager")
        self.assertTrue(version)
        self.assertIn("GNU General Public License", licence)
        self.assertEqual(website, "https://github.com/crhy/spaced")


if __name__ == "__main__":
    unittest.main()