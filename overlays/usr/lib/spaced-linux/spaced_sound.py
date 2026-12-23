#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Sound backend for Spaced Sound Manager (issue #429, 11.26.4).

One module owns every conversation with the sound server so the UI never calls
``pactl`` itself. It speaks the PulseAudio native protocol through ``pactl`` and ``parec`` — the same protocol PipeWire's PulseAudio server implements — and never
touches ALSA directly (no ``amixer``, ``alsactl``, ``asoundrc``) and never a
PipeWire-only ``wpctl`` (docs/notes and DESIGN.md §12).

Two backends implement the same :class:`Backend` interface:

* :class:`PactlBackend` — reads and writes the live server through ``pactl``.
* :class:`FakeBackend`  — bigboy's fake devices (DESIGN.md §5). Used by the
  tests and by ``--fake``/``--preview`` so a source tree, a screenshot render
  or a unit test never opens a real device, plays a sound or listens to a
  microphone.

Devices carry a *friendly* name built by :mod:`spaced_sound_names` (the headless
naming layer shipped on this branch); raw server strings live only on
``Device.raw`` and are shown only on the Advanced page. Every level meter obeys
the microphone-listening guard: a microphone is only ever opened when the caller
is on the Input page and the user pressed the listening button
(:meth:`Backend.open_microphone_level`).
"""

from __future__ import annotations

import json
import math
import os
import struct
import re
import shutil
import subprocess
from dataclasses import dataclass, field, replace

try:  # naming layer is a sibling module under /usr/lib/spaced-linux
    import spaced_sound_names
except ImportError:  # pragma: no cover - offline import fallback for tests
    from . import spaced_sound_names  # type: ignore

PACTL = "pactl"
# pactl translates its output; every parser here reads the English words (#541).
C_LOCALE = {**os.environ, "LC_ALL": "C"}

# ---------------------------------------------------------------------------
# Device model
# ---------------------------------------------------------------------------


@dataclass
class Port:
    """One connector on a device, spelled in plain words (never HDMI1-1)."""

    name: str                 # "HDMI 1", "Green jack", "Speaker"
    available: bool = True    # nothing plugged in -> False
    kind: str = ""            # "HDMI", "3.5 mm jack", "Optical", "USB"
    raw: str = ""             # the server token (issue #480: set-sink-port)


@dataclass
class Device:
    """A sound device after the naming layer; raw strings kept for Advanced."""

    raw: str                          # server name, e.g. alsa_output.pci-...
    friendly: str                     # "LG monitor (HDMI on RTX 4070 Ti SUPER)"
    icon_kind: str                    # spaced_sound_names.ICON_KINDS or None
    is_input: bool = False
    detail: str = ""                  # "HDMI · stereo · plugged in"
    ports: tuple[Port, ...] = ()
    volume: int = 100
    muted: bool = False
    is_default: bool = False
    levels: tuple[float, ...] = ()    # 0..1 per channel, empty when no data
    peak_db: float | None = None      # dBFS peak, None when unknown
    available: bool = True            # plugged in / present
    profile: str = ""
    active_port: str = ""             # server token of the plugged connector
    gpu: str = ""                     # GPU an HDMI/DP output belongs to
    connectors_detail: str = ""

    @property
    def icon(self) -> str:
        return spaced_sound_names.ICON_NAMES.get(self.icon_kind,
                                                 "audio-x-generic-symbolic")

    @property
    def has_level(self) -> bool:
        return bool(self.levels) and any(v > 0.0 for v in self.levels)

    @property
    def input_warning(self) -> str:
        if not self.is_input:
            return ""
        warnings = []
        if self.muted:
            warnings.append("Microphone muted.")
        if self.volume > 100:
            warnings.append("Gain above 100% adds noise.")
        return " ".join(warnings)

    def descriptor(self) -> dict:
        """The raw field mapping consumed by the naming layer."""
        return {"name": self.raw}


# ---------------------------------------------------------------------------
# Backend interface
# ---------------------------------------------------------------------------


class BackendUnavailable(Exception):
    """No ``pactl`` binary or no reachable server (DESIGN.md §11)."""


MIC_RATE = 48000
NORMAL_VOLUME = 65536
TARGET_DBFS = -7.0  # Voxa's voxa/miclevel.py, TARGET_PEAK_DBFS (#498)


@dataclass
class MicCalibration:
    """Five seconds of mono PCM statistics. No recorded audio is retained."""

    raw: str
    original: tuple[int, ...]
    count: int = 0
    peak: float = 0.0
    energy: float = 0.0

    @property
    def remaining(self):
        return 5 * MIC_RATE - self.count

    def add(self, count, peak, energy):
        self.count += count
        self.peak = max(self.peak, peak)
        self.energy += energy

    def result(self):
        if self.remaining or not max(self.original):
            raise BackendUnavailable("Incomplete measurement. Check microphone gain and try again.")
        rms = math.sqrt(self.energy / self.count)
        if self.peak < 0.003 or rms < 0.001:
            raise BackendUnavailable("Too little sound. Speak closer to the microphone and try again.")
        peak_db = 20 * math.log10(self.peak)
        rms_db = 20 * math.log10(rms)
        # PulseAudio's software amplitude is the cube of its volume fraction.
        # Scale all channels together so stereo balance and zeroes survive.
        ratio = min(10 ** ((TARGET_DBFS - peak_db) / 60),
                    NORMAL_VOLUME / max(self.original))
        levels = tuple(round(v * ratio) for v in self.original)
        summary = f"Peak {peak_db:.1f} dBFS · RMS {rms_db:.1f} dBFS"
        if self.peak >= 0.999:
            # A clipped sample hides how loud the speech really was, so one
            # correction may not be enough.
            summary += " · It was clipping, so press Set level for me once more"
        return levels, summary


class Backend:
    """The stable surface the UI talks to. Subclasses implement the calls."""

    def info(self) -> dict:
        raise NotImplementedError

    def devices(self) -> list[Device]:
        raise NotImplementedError

    def streams(self) -> list[dict]:
        raise NotImplementedError

    def set_default_output(self, raw: str) -> None:
        raise NotImplementedError

    def set_default_input(self, raw: str) -> None:
        raise NotImplementedError

    def set_volume(self, raw: str, percent: int) -> None:
        raise NotImplementedError

    def set_stream_volume(self, kind: str, stream_id: str, percent: int) -> None:
        """The volume of one app's stream (issue #492: the per-app sliders)."""
        raise NotImplementedError

    def set_mute(self, raw: str, muted: bool) -> None:
        raise NotImplementedError

    # ----- issue #492: tracking volume changed outside the app -------------
    def subscribe_events(self):
        """A readable stream of sound-server events, or None when unsupported.

        The Sound Manager watches it so its slider and meter follow volume
        changes made outside the app (keyboard volume keys, the panel applet,
        pactl, another mixer). The returned object has ``fileno()``; the
        caller reads it until it ends and must call :meth:`close_events`.
        """
        return None

    def close_events(self) -> None:
        """Release the :meth:`subscribe_events` child process, if any."""

    # ----- issue #480: connectors, card profiles, stream moves ------------
    def set_port(self, raw: str, port: str) -> None:
        raise NotImplementedError

    def set_profile(self, raw: str, profile: str) -> None:
        raise NotImplementedError

    def profiles(self, raw: str) -> list:
        """[(profile name, description, is_active), ...] for the device's card."""
        raise NotImplementedError

    def move_stream(self, kind: str, stream_id: str, target: str) -> None:
        raise NotImplementedError

    # ----- microphone-listening guard -------------------------------------
    # The only path that may open a capture monitor. It is refused unless
    # ``on_input_page`` and ``user_authorized`` are both true (DESIGN.md §7).
    def open_microphone_level(self, raw: str, on_input_page: bool,
                              user_authorized: bool) -> bool:
        if not (on_input_page and user_authorized):
            return False
        return self._open_monitor(raw)

    def source_levels(self, raw):
        """Native PulseAudio channel values, including any channel imbalance."""
        raise NotImplementedError

    def set_source_levels(self, raw, levels):
        raise NotImplementedError

    def microphone_peak(self, measurement=None) -> float | None:
        """Peak amplitude in [0, 1], or None while waiting for data."""
        raise NotImplementedError

    def close_microphone(self) -> None:
        raise NotImplementedError

    def _open_monitor(self, raw: str) -> bool:  # pragma: no cover - overridden
        raise NotImplementedError


# ---------------------------------------------------------------------------
# pactl parsers (recorded outputs are fed to these in tests)
# ---------------------------------------------------------------------------

_VOLUME_RE = re.compile(r"([0-9]+)%")
_PORT_AVAIL_RE = re.compile(r"available:\s*(yes|no)", re.I)


def _first(text: str, key: str) -> str:
    m = re.search(r"^\s*%s:\s*(.+)$" % re.escape(key), text, re.M)
    return m.group(1).strip() if m else ""


def parse_volume(text: str, default: int = 100) -> int:
    m = _VOLUME_RE.search(text)
    return int(m.group(1)) if m else default


def _json_ports(item: dict) -> tuple[list[Port], list[str]]:
    """Ports in human words for the UI, plus the raw ALSA tokens the naming
    layer reads (issue #467: show "Line Out", never "analog-output-lineout")."""
    ports: list[Port] = []
    tokens: list[str] = []
    for port in item.get("ports") or []:
        if not isinstance(port, dict):
            continue
        raw_name = str(port.get("name", ""))
        human = str(port.get("description") or "").strip() or raw_name
        availability = str(port.get("availability", "")).lower()
        ports.append(Port(name=human,
                          available=availability != "not available",
                          kind=str(port.get("type", "")),
                          raw=raw_name))
        tokens.append(raw_name)
    return ports, tokens


def _json_volume(item: dict) -> int:
    for section in ("volume", "base_volume"):
        data = item.get(section)
        if isinstance(data, dict):
            for channel in data.values():
                if isinstance(channel, dict) and channel.get("value_percent"):
                    return parse_volume(str(channel["value_percent"]))
    return 100


def _json_stream_volume(item: dict) -> int:
    # A stream's own volume; older servers omit value_percent, so 100 is the
    # safe default (issue #480).
    data = item.get("volume")
    if isinstance(data, dict):
        for channel in data.values():
            if isinstance(channel, dict) and channel.get("value_percent"):
                return parse_volume(str(channel["value_percent"]))
    return 100


def _split_blocks(blob: str) -> list[str]:
    blocks, cur = [], []
    for line in blob.splitlines():
        if re.match(r"^\s*Index:\s*\d+", line) and cur:
            blocks.append("\n".join(cur))
            cur = []
        cur.append(line)
    if cur:
        blocks.append("\n".join(cur))
    return blocks


class PactlBackend(Backend):
    """Live PulseAudio/PipeWire-Pulse backend through ``pactl``."""

    def __init__(self, runner=None):
        self._monitor = None
        self._device_types = {}
        self._event_proc = None  # issue #492: the "pactl subscribe" child
        self._balance = {}  # last uneven channel levels per device (issue #570)
        if runner is None:
            if shutil.which(PACTL) is None:
                raise BackendUnavailable("pactl is not installed")
            self._run = self._pactl
        else:  # tests inject a callable(command) -> stdout
            self._run = runner

    @staticmethod
    def _pactl(args: list[str]) -> str:
        try:
            out = subprocess.run([PACTL, *args], check=True,
                                 capture_output=True, text=True, timeout=5,
                                 env=C_LOCALE)
        except (subprocess.SubprocessError, OSError) as exc:
            raise BackendUnavailable(str(exc)) from exc
        return out.stdout

    def info(self) -> dict:
        text = self._run(["info"])
        return {
            "server_name": _first(text, "Server Name"),
            "server_version": _first(text, "Server Protocol Version"),
        }

    def devices(self) -> list[Device]:
        default_sink = self._run(["get-default-sink"]).strip()
        default_source = self._run(["get-default-source"]).strip()
        out: list[Device] = []
        out.extend(self._list_json_then_text(
            ["-f", "json", "list", "sinks"], ["list", "sinks"],
            is_input=False, default_name=default_sink))
        out.extend(self._list_json_then_text(
            ["-f", "json", "list", "sources"], ["list", "sources"],
            is_input=True, default_name=default_source))
        self._device_types = {d.raw: "source" if d.is_input else "sink" for d in out}
        return out

    def _list_json_then_text(self, json_args, text_args, *, is_input,
                             default_name) -> list[Device]:
        """Prefer ``pactl -f json`` (issue #467): its device.description,
        port descriptions and availability give the human names, while the
        text form only yields ALSA strings. The text parser stays as the
        fallback for servers without ``-f json``."""
        text = None
        try:
            text = self._run(json_args)
        except BackendUnavailable:
            text = None
        if text is not None:
            try:
                data = json.loads(text)
            except ValueError:
                data = None
            if isinstance(data, list):
                out = []
                for item in data:
                    if not isinstance(item, dict):
                        continue
                    if is_input and str(item.get("name", "")).endswith(
                            ".monitor"):
                        continue  # a monitor is not a microphone
                    out.append(self._device_from_json(
                        item, is_input=is_input, default_name=default_name))
                return out
        out = []
        for blob in _split_blocks(self._run(text_args)):
            if is_input and _first(blob, "Kind") == "monitor":
                continue
            out.append(self._device(blob, is_input=is_input,
                                    default_name=default_name))
        return out

    @staticmethod
    def _device_from_json(item: dict, *, is_input: bool,
                          default_name: str) -> Device:
        raw = str(item.get("name", ""))
        props = item.get("properties")
        if not isinstance(props, dict):
            props = {}
        desc = str(props.get("device.description")
                   or item.get("description") or "").strip()
        driver = str(props.get("alsa.driver_name", ""))
        bus = str(props.get("device.bus", "")) or (
            "usb" if "usb" in raw.lower() else "pci")
        product = str(props.get("device.product.name")
                      or props.get("alsa.card_name") or "").strip()
        ports, port_tokens = _json_ports(item)
        descriptor = {"name": raw, "description": desc, "driver": driver,
                      "bus": bus, "product": product, "ports": port_tokens,
                      "media_class": "source" if is_input else "sink"}
        classified, kind = spaced_sound_names.classify(descriptor)
        if ports:
            detail = " · ".join(
                p.name if p.available else "%s (nothing plugged in)" % p.name
                for p in ports)
        else:
            detail = str(props.get("device.profile.description") or "")
        return Device(
            raw=raw, friendly=desc or classified, icon_kind=kind,
            is_input=is_input, detail=detail, ports=tuple(ports),
            volume=_json_volume(item),
            muted=bool(item.get("mute")),
            is_default=(raw == default_name),
            available=any(p.available for p in ports) if ports else True,
            profile=str(props.get("device.profile.description")
                        or props.get("device.profile.name") or ""),
            active_port=str(item.get("active_port") or ""),
        )

    def _device(self, blob: str, *, is_input: bool,
                default_name: str) -> Device:
            raw = _first(blob, "Name")
            desc = _first(blob, "device.description") or _first(blob, "Name")
            driver = _first(blob, "alsa.driver_name")
            bus = "usb" if "usb" in raw.lower() else "pci"
            ports: list[Port] = []
            for m in re.finditer(r"^\s+(\S+): .*"
                                 r"\n(?:.*\n)*?\s+available:\s*(yes|no)",
                                 blob, re.M):
                name = m.group(1).replace("_", " ")
                avail = m.group(2).lower() == "yes"
                ports.append(Port(name=name, available=avail,
                                  raw=m.group(1)))
            available = any(p.available for p in ports) if ports else True
            active_port = _first(blob, "active port")
            active_port = re.sub(r"^<(.*)>$", r"\1", active_port)
            descriptor = {"name": raw, "description": desc, "driver": driver,
                          "bus": bus,
                          "media_class": "source" if is_input else "sink"}
            friendly, kind = spaced_sound_names.classify(descriptor)
            return Device(
                raw=raw, friendly=friendly, icon_kind=kind, is_input=is_input,
                detail=desc, ports=tuple(ports),
                volume=parse_volume(_first(blob, "Volume") or blob),
                muted=_first(blob, "Mute").lower() in ("yes", "true"),
                is_default=(raw == default_name),
                available=available,
                active_port=active_port,
                profile=_first(blob, "Active Profile") or _first(blob, "Profile"),
            )

    def streams(self) -> list[dict]:
        # Issue #480: the Applications page paints route, volume, levels and
        # needs the stream id to move a stream, so the live backend used to
        # raise KeyError on a real system. JSON is preferred (the same
        # fallback pattern as devices()); the text parser stays for servers
        # without -f json and fills every key the UI reads.
        by_index = self._index_to_names()
        out = []
        data = self._json_or_none(["-f", "json", "list", "sink-inputs"])
        if isinstance(data, list):
            for item in data:
                if isinstance(item, dict):
                    out.append(self._stream_from_json(
                        item, by_index, kind="playing", index_key="sink"))
        else:
            for blob in _split_blocks(self._run(["list", "sink-inputs"])):
                out.append(self._stream_from_text(
                    blob, by_index, kind="playing", index_key="Sink"))
        data = self._json_or_none(["-f", "json", "list", "source-outputs"])
        if isinstance(data, list):
            for item in data:
                if isinstance(item, dict):
                    out.append(self._stream_from_json(
                        item, by_index, kind="recording", index_key="source"))
        else:
            for blob in _split_blocks(self._run(["list", "source-outputs"])):
                out.append(self._stream_from_text(
                    blob, by_index, kind="recording", index_key="Source"))
        return out

    def _json_or_none(self, args):
        try:
            return json.loads(self._run(args))
        except (BackendUnavailable, ValueError):
            return None

    def _index_to_names(self) -> dict:
        """Sink/source index -> human name, for the stream route line."""
        names: dict[str, str] = {}
        for args in (["-f", "json", "list", "sinks"],
                     ["-f", "json", "list", "sources"]):
            try:
                data = json.loads(self._run(args))
            except (BackendUnavailable, ValueError):
                continue
            if not isinstance(data, list):
                continue
            for item in data:
                if not isinstance(item, dict):
                    continue
                name = str(item.get("description")
                           or item.get("name") or "")
                if "index" in item and name:
                    names[str(item["index"])] = name
        return names

    def _stream_from_json(self, item: dict, by_index: dict, *, kind: str,
                          index_key: str) -> dict:
        props = item.get("properties")
        if not isinstance(props, dict):
            props = {}
        route = by_index.get(str(item.get(index_key, "")), "")
        stream = {
            "name": str(props.get("application.name")
                        or item.get("name") or ""),
            "media": str(props.get("media.name") or ""),
            "kind": kind,
            "id": str(item.get("id") or item.get("index") or ""),
            "route": route,
            "volume": _json_stream_volume(item),
            "levels": (),
        }
        icon = str(props.get("application.icon_name") or "")
        if icon:  # absent, never empty: the UI falls back to its own icon
            stream["icon"] = icon
        return stream

    def _stream_from_text(self, blob: str, by_index: dict, *, kind: str,
                          index_key: str) -> dict:
        sink = _first(blob, index_key)
        return {
            "name": _first(blob, "application-name"),
            "media": _first(blob, "media.name"),
            "kind": kind,
            "id": _first(blob, "Index"),
            "route": by_index.get(sink, ""),
            "volume": parse_volume(_first(blob, "Volume") or ""),
            "levels": (),
        }

    @staticmethod
    def _card_for(raw: str) -> str:
        # alsa_output.pci-0000_10_00.6.analog-stereo -> alsa_card.pci-0000_10_00.6
        for prefix in ("alsa_output.", "alsa_input."):
            if raw.startswith(prefix):
                return "alsa_card." + raw[len(prefix):].rsplit(".", 1)[0]
        # bluez_sink.AA_BB_CC_DD_EE_FF.a2dp_sink -> bluez_card.AA_BB_CC_DD_EE_FF (#539)
        bluez = re.match(r"bluez_[a-z]+\.((?:[0-9A-Fa-f]{2}[_:]){5}[0-9A-Fa-f]{2})", raw)
        return "bluez_card." + bluez.group(1).replace(":", "_") if bluez else ""

    def set_port(self, raw: str, port: str) -> None:
        self._run([f"set-{self._device_type(raw)}-port", raw, port])

    def set_profile(self, raw: str, profile: str) -> None:
        card = self._card_for(raw)
        if not card:
            raise BackendUnavailable("no sound card for %s" % raw)
        self._run(["set-card-profile", card, profile])

    def profiles(self, raw: str) -> list:
        card = self._card_for(raw)
        if not card:
            return []
        try:
            data = json.loads(self._run(["-f", "json", "list", "cards"]))
        except (BackendUnavailable, ValueError):
            return []
        if not isinstance(data, list):
            return []
        for item in data:
            if not isinstance(item, dict) or item.get("name") != card:
                continue
            active = str(item.get("active_profile") or "")
            out = []
            profiles = item.get("profiles")
            if isinstance(profiles, dict):
                for name, info in profiles.items():
                    desc = ""
                    if isinstance(info, dict):
                        desc = str(info.get("description") or "")
                    out.append((str(name), desc, str(name) == active))
            return out
        return []

    def move_stream(self, kind: str, stream_id: str, target: str) -> None:
        if kind == "recording":
            self._run(["move-source-output", stream_id, target])
        else:
            self._run(["move-sink-input", stream_id, target])

    def set_default_output(self, raw: str) -> None:
        self._run(["set-default-sink", raw])
        # Issue #467: streams already playing must follow the switch, so
        # moving from a USB DAC to the speakers works with the DAC still in.
        for stream in self._sink_inputs():
            try:
                self._run(["move-sink-input", stream, raw])
            except BackendUnavailable:
                pass  # one busy stream must not break the whole switch

    def _sink_inputs(self) -> list[str]:
        try:
            text = self._run(["-f", "json", "list", "sink-inputs"])
        except BackendUnavailable:
            return []
        try:
            data = json.loads(text)
        except ValueError:
            return []
        ids = []
        if isinstance(data, list):
            for item in data:
                if not isinstance(item, dict):
                    continue
                if "index" in item:
                    ids.append(str(item["index"]))
                elif "id" in item:
                    ids.append(str(item["id"]))
        return ids

    def set_default_input(self, raw: str) -> None:
        self._run(["set-default-source", raw])

    def _device_type(self, raw: str) -> str:
        # Use the enumerated type for USB, Bluetooth and virtual devices.
        # Direct callers can also supply a standard ALSA name before listing.
        if raw in self._device_types:
            return self._device_types[raw]
        if raw.startswith("alsa_input."):
            return "source"
        if raw.startswith("alsa_output."):
            return "sink"
        self.devices()
        if raw not in self._device_types:
            raise BackendUnavailable("Sound device is no longer available")
        return self._device_types[raw]

    def set_volume(self, raw: str, percent: int) -> None:
        percent = max(0, min(150, int(percent)))
        kind = self._device_type(raw)
        # Keep a left/right balance: scale every channel by the same factor (#570).
        try:
            text = self._run([f"get-{kind}-volume", raw])
        except BackendUnavailable:
            text = ""
        levels = [int(v) for v in re.findall(r"(\d+)\s*/\s*\d+%", text)]
        if len(set(levels)) > 1:
            self._balance[raw] = levels
        elif levels and max(levels) > 0:
            self._balance.pop(raw, None)
        shape = self._balance.get(raw)  # survives a slider dragged down to zero
        if shape and len(shape) == len(levels):
            factor = percent * NORMAL_VOLUME / 100 / max(shape)
            values = [str(round(level * factor)) for level in shape]
        else:
            values = [f"{percent}%"]
        self._run([f"set-{kind}-volume", raw, *values])

    def set_stream_volume(self, kind: str, stream_id: str, percent: int) -> None:
        # Issue #492: the per-app sliders were dead; each one writes its own
        # stream's volume, exactly like pavucontrol's per-app sliders do.
        percent = max(0, min(150, int(percent)))
        verb = ("set-source-output-volume" if kind == "recording"
                else "set-sink-input-volume")
        self._run([verb, stream_id, "%d%%" % percent])

    def set_mute(self, raw: str, muted: bool) -> None:
        self._run([f"set-{self._device_type(raw)}-mute", raw, "1" if muted else "0"])

    def subscribe_events(self):
        # Issue #492: "pactl subscribe" in a child process; the Sound Manager
        # reads its stdout through a GLib IO watch so the app follows volume
        # changes made outside it. The same protocol PipeWire implements.
        if self._event_proc is not None:
            return self._event_proc.stdout
        if shutil.which(PACTL) is None:
            return None
        try:
            self._event_proc = subprocess.Popen(
                [PACTL, "subscribe"], stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, env=C_LOCALE)
        except OSError:
            self._event_proc = None
            return None
        return self._event_proc.stdout

    def close_events(self) -> None:
        proc, self._event_proc = self._event_proc, None
        if proc is None:
            return
        try:
            proc.terminate()
            proc.wait(timeout=2)
        except (OSError, subprocess.SubprocessError):
            try:
                proc.kill()
            except OSError:
                pass

    def source_levels(self, raw):
        text = self._run(["get-source-volume", raw])
        levels = tuple(int(v) for v in re.findall(r"(\d+)\s*/\s*\d+%", text))
        if not levels:
            raise BackendUnavailable("Could not read microphone gain.")
        return levels

    def set_source_levels(self, raw, levels):
        self._run(["set-source-volume", raw, *map(str, levels)])

    def _open_monitor(self, raw: str) -> bool:
        self.close_microphone()
        try:
            self._monitor = subprocess.Popen(
                ["parec", "--device=" + raw, "--raw", "--format=s16le",
                 "--channels=1", f"--rate={MIC_RATE}", "--latency-msec=50"],
                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL)
            os.set_blocking(self._monitor.stdout.fileno(), False)
        except OSError as exc:
            self.close_microphone()
            raise BackendUnavailable("Could not start the microphone meter") from exc
        self._remainder = b""
        return True

    def microphone_peak(self, measurement=None) -> float | None:
        data = self._monitor.stdout.read(65536)
        if data is None:
            return None
        if not data:
            raise BackendUnavailable("Microphone stream ended")
        data = self._remainder + data
        end = len(data) - len(data) % 2
        self._remainder = data[end:]
        if not end:
            return None
        if measurement is not None:
            end = min(end, measurement.remaining * 2)
        samples = struct.unpack(f"<{end // 2}h", data[:end])
        peak = min(1.0, max(map(abs, samples)) / 32767)
        if measurement is not None:
            measurement.add(len(samples), peak, sum(v * v for v in samples) / 32768**2)
        return peak

    def close_microphone(self) -> None:
        proc, self._monitor = self._monitor, None
        if proc is None:
            return
        proc.stdout.close()
        proc.terminate()
        try:
            proc.wait(timeout=0.25)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()


def microphone_reading(peak):
    """Return the meter fraction and speech guidance on a -60 to 0 dBFS scale."""
    if not peak:
        return 0.0, "Silent"
    db = 20 * math.log10(peak)
    verdict = "Too quiet" if db < -18 else "Good" if db < -6 else "Too loud"
    return max(0.0, 1 + db / 60), f"{db:.1f} dBFS · {verdict}"


# ---------------------------------------------------------------------------
# Fake backend (bigboy's devices; DESIGN.md §5). Never opens a real device.
# ---------------------------------------------------------------------------

FAKE_OUTPUTS = [
    dict(raw="alsa_output.pci-0000_01_00.1.hdmi-stereo",
         friendly="LG monitor (HDMI on RTX 4070 Ti SUPER)",
         icon_kind="hdmi_output", gpu="GeForce RTX 4070 Ti SUPER",
         detail="HDMI · stereo · plugged into the GeForce RTX 4070 Ti SUPER",
         ports=[Port("HDMI 1", True, "HDMI"),
                Port("DisplayPort", False, "DisplayPort")],
         volume=60, muted=False, is_default=True, levels=(0.62, 0.58),
         peak_db=-4.0, available=True),
    dict(raw="alsa_output.pci-0000_01_00.1.hdmi-stereo-extra1",
         friendly="TCL TV (HDMI on RTX 4070 Ti SUPER)",
         icon_kind="hdmi_output", gpu="GeForce RTX 4070 Ti SUPER",
         detail="HDMI · stereo · nothing plugged in",
         ports=[Port("HDMI 2", False, "HDMI")],
         volume=45, muted=False, is_default=False, levels=(),
         peak_db=None, available=False),
    dict(raw="alsa_output.pci-0000_00_1f.3.analog-stereo",
         friendly="Speakers (onboard audio)", icon_kind="speakers",
         detail="3.5 mm jack · green socket",
         ports=[Port("Speaker", True, "3.5 mm jack")],
         volume=75, muted=False, is_default=False, levels=(0.31, 0.34),
         peak_db=-12.0, available=True),
    dict(raw="alsa_output.pci-0000_00_1f.3.analog-stereo.hp",
         friendly="Headphones (onboard audio, green jack)",
         icon_kind="headphones",
         detail="3.5 mm jack · plugged in",
         ports=[Port("Green jack", True, "3.5 mm jack")],
         volume=40, muted=True, is_default=False, levels=(),
         peak_db=None, available=True),
]

FAKE_INPUTS = [
    dict(raw="alsa_input.usb-BLUE_MICROPHONE_00000000.0.mono-input",
         friendly="Blue Yeti microphone (USB)", icon_kind="microphone",
         detail="USB · mono · plugged in",
         ports=[Port("Microphone", True, "USB")],
         volume=80, muted=False, is_default=True, levels=(0.44,),
         peak_db=-8.0, available=True),
    dict(raw="alsa_input.usb-Galyimage_HD_Webcam_2009-02.analog-stereo",
         friendly="Galyimage webcam microphone", icon_kind="webcam",
         detail="USB · mono · plugged in",
         ports=[Port("Microphone", True, "USB")],
         volume=55, muted=False, is_default=False, levels=(0.05,),
         peak_db=-28.0, available=True),
]

FAKE_STREAMS = [
    dict(name="Firefox", media="Firefox", kind="playing",
         route="LG monitor (HDMI on RTX 4070 Ti SUPER)", volume=70,
         muted=False, levels=(0.51, 0.47), icon="firefox-esr",
         id="sink-input-1"),
    dict(name="VLC media player", media="VLC input", kind="playing",
         route="LG monitor (HDMI on RTX 4070 Ti SUPER)", volume=100,
         muted=False, levels=(0.83, 0.79), icon="vlc",
         id="sink-input-2"),
    dict(name="Voice2Text", media="microphone capture", kind="recording",
         route="Blue Yeti microphone (USB)", volume=85, muted=False,
         levels=(0.44,), icon="audio-input-microphone-symbolic",
         id="source-output-3"),
]


def _to_device(d: dict, is_input: bool) -> Device:
    return Device(
        raw=d["raw"], friendly=d["friendly"], icon_kind=d["icon_kind"],
        is_input=is_input, detail=d["detail"], ports=tuple(d["ports"]),
        volume=d["volume"], muted=d["muted"], is_default=d["is_default"],
        levels=tuple(d["levels"]), peak_db=d["peak_db"],
        available=d["available"], gpu=d.get("gpu", ""),
    )


class FakeBackend(Backend):
    """Deterministic bigboy data for tests, ``--fake`` and screenshot renders."""

    def __init__(self):
        self._outputs = [_to_device(d, False) for d in FAKE_OUTPUTS]
        self._inputs = [_to_device(d, True) for d in FAKE_INPUTS]
        self._native_levels = {}
        self.opened_microphone = False   # set only when the guard approves it
        self.default_sink = self._outputs[0].raw
        self.default_source = self._inputs[0].raw
        self.calls: list[tuple] = []      # every pactl-style write, for tests

    def info(self) -> dict:
        return {"server_name": "pulseaudio (fake)",
                "server_version": "53.0 (fake)"}

    def devices(self) -> list[Device]:
        return [replace(d) for d in (self._outputs + self._inputs)]

    def streams(self) -> list[dict]:
        return [dict(s) for s in FAKE_STREAMS]

    def _find(self, raw: str):
        for d in self._outputs + self._inputs:
            if d.raw == raw:
                return d
        return None

    def set_default_output(self, raw: str) -> None:
        self.calls.append(("set-default-sink", raw))
        self.default_sink = raw
        for d in self._outputs:
            d.is_default = (d.raw == raw)

    def set_default_input(self, raw: str) -> None:
        self.calls.append(("set-default-source", raw))
        self.default_source = raw
        for d in self._inputs:
            d.is_default = (d.raw == raw)

    def set_volume(self, raw: str, percent: int) -> None:
        percent = max(0, min(150, int(percent)))
        self.calls.append(("set-volume", raw, percent))
        d = self._find(raw)
        if d:
            d.volume = percent
            self._native_levels.pop(raw, None)

    def set_stream_volume(self, kind: str, stream_id: str, percent: int) -> None:
        # Issue #492: record the call so the tests can prove the per-app
        # slider reached the backend; the fake streams are static data.
        percent = max(0, min(150, int(percent)))
        self.calls.append(("set-stream-volume", kind, stream_id, percent))

    def set_mute(self, raw: str, muted: bool) -> None:
        self.calls.append(("set-mute", raw, bool(muted)))
        d = self._find(raw)
        if d:
            d.muted = bool(muted)

    def set_port(self, raw: str, port: str) -> None:
        self.calls.append(("set-port", raw, port))

    def set_profile(self, raw: str, profile: str) -> None:
        self.calls.append(("set-profile", raw, profile))

    def profiles(self, raw: str) -> list:
        d = self._find(raw)
        if d is None:
            return []
        # Deterministic: the deterministic profile plus Off, so the Advanced
        # page and the device-settings dialog render the same everywhere.
        return [("analog-stereo", "Analog Stereo", True),
                ("off", "Off", False)]

    def move_stream(self, kind: str, stream_id: str, target: str) -> None:
        self.calls.append(("move-stream", kind, stream_id, target))

    def _open_monitor(self, raw: str) -> bool:
        self.opened_microphone = True
        return True

    def source_levels(self, raw):
        if raw in self._native_levels:
            return self._native_levels[raw]
        return (round(self._find(raw).volume * NORMAL_VOLUME / 100),)

    def set_source_levels(self, raw, levels):
        self.set_volume(raw, round(max(levels) * 100 / NORMAL_VOLUME))
        # Keep exact channel values separately from the rounded UI percentage.
        self._native_levels[raw] = tuple(levels)

    def microphone_peak(self, measurement=None):
        peak = max(self._find(self.default_source).levels, default=0.0)
        if measurement is not None:
            count = min(measurement.remaining, MIC_RATE * 60 // 1000)
            measurement.add(count, peak, count * peak**2 / 2)
        return peak

    def close_microphone(self):
        self.opened_microphone = False


def make_backend(fake: bool = False):
    """Return a backend; ``fake`` selects the deterministic bigboy data."""
    if fake:
        return FakeBackend()
    return PactlBackend()
