#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Spaced Sound Manager — the approved app that replaces Sound Preferences.

Builds the five pages (Output · Input · Applications · Effects · Advanced) in the
family look rhY approved on 2026-11-26 (docs/design/sound-manager + the
FAMILY-LOOK.md token/icon rules). It talks to the sound server only through the
spaced_sound backend (``pactl`` / the PulseAudio native protocol — the same one
PipeWire implements), never ALSA directly and never a PipeWire-only control.

Colours follow the desktop theme exactly like Spaced Monitor
(spaced_monitor/theme.py): the same layout uses dark or light tokens, the accent
and pill colours never change, and nothing hard-codes a dark-only look. Tokens
are defined once in :class:`Palette` and used everywhere.

Safety carried from the design: it never plays a sound or opens a microphone
unless the user clicked (DESIGN.md §5.1/§7), all meters and timers stop while the
window is hidden, and no microphone monitor is opened unless the caller is on the
Input page and the listening button was pressed (the microphone-listening guard).
"""

from __future__ import annotations

import argparse
import functools
import os
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass

import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
gi.require_version("Pango", "1.0")
from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Gtk, Pango

_HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, "/usr/lib/spaced-linux")
sys.path.insert(0, _HERE)
import spaced_sound  # noqa: E402
from spaced_sound import Backend, Device  # noqa: E402
import spaced_family_style as family  # noqa: E402

# Icons/logo live beside the install prefix: usr/share/spaced-sound-manager when
# installed, overlays/usr/share/spaced-sound-manager when run from a source tree.
ICON_DIR = os.path.normpath(os.path.join(_HERE, "..", "..", "share",
                                         "spaced-sound-manager"))
if not os.path.isdir(ICON_DIR):
    ICON_DIR = "/usr/share/spaced-sound-manager"
PAGES = ["output", "input", "applications", "effects", "advanced"]
TAB_LABEL = {
    "output": "Output", "input": "Input", "applications": "Applications",
    "effects": "Effects", "advanced": "Advanced",
}
# Line icons shipped in the repo (FAMILY-LOOK: no icon-theme or network
# lookup); one consistent stroke width, tinted with the theme text colour.
KIND_ICON = {
    "speakers": "speakers", "headphones": "headphones",
    "microphone": "microphone", "webcam": "webcam",
    "hdmi_output": "hdmi_output", "digital": "digital", None: "generic",
}

# Issue #467: the About button and the old-preferences button were dead.
APP_NAME = "Spaced Sound Manager"
APP_WEBSITE = "https://github.com/crhy/spaced"
# The old C app stays installed as mate-volume-control-classic; the plain
# mate-volume-control name is the compatibility launcher, so it is the fallback.
OLD_SOUND_APPS = ("mate-volume-control-classic", "mate-volume-control")
# Issue #480: the test sound ships with the app; the old path was never
# installed, so the button failed silently.
TEST_SOUND = "/usr/share/sounds/spaced/sound-test.wav"


def _about_details(release_path="/etc/os-release") -> dict:
    """Name, version, licence and website for the About dialog (#467).

    The version and website come from the installed system's os-release
    (the same source spaced-update.py reads); a source tree falls back to
    the VERSION file beside the checkout.
    """
    version = ""
    website = APP_WEBSITE
    try:
        with open(release_path, encoding="utf-8") as source:
            for line in source:
                if line.startswith("VERSION_ID=") and not version:
                    version = line.split("=", 1)[1].strip().strip('"')
                elif line.startswith("HOME_URL="):
                    website = line.split("=", 1)[1].strip().strip('"') or website
    except OSError:
        pass
    if not version:
        try:
            with open(os.path.normpath(os.path.join(
                    _HERE, "..", "..", "..", "..", "VERSION")),
                    encoding="utf-8") as fh:
                version = fh.read().strip()
        except OSError:
            version = "unknown"
    return {"name": APP_NAME, "version": version,
            "license": "GNU General Public License v3 or later",
            "website": website}


def _detached_spawn(argv):
    """Launch a GUI app detached: it must outlive this window (#467)."""
    subprocess.Popen(argv, start_new_session=True,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


# --------------------------------------------------------------- colour tokens
# The family tokens live in spaced_family_style so the GPU and Sound
# managers never drift; Palette/DARK/LIGHT are that module's. Palette carries
# bg (window), meter_track and the level_* colours this app reads.
Palette = family.Palette
DARK = family.DARK
LIGHT = family.LIGHT


def _css_colour(c):
    return family.css_colour(c)


def _rgba(c, a):
    return family.rgba(c, a)


def css(pal: Palette) -> str:
    p = {k: _css_colour(getattr(pal, k)) for k in
         ("bg", "band", "card", "border", "text", "muted", "accent",
          "accent_ink", "ok", "warn", "ai", "off")}
    return f"""
window, .background {{ background-color: {p['bg']}; color: {p['text']}; }}
/* One page background behind the heading and cards (issue #429 review,
   S3): the stack/box paint the family bg, never the GTK theme's grey base. */
stack, stack > box, box.page {{ background-color: {p['bg']}; }}
.band {{ background-color: {p['band']}; }}
.band-title {{ font-weight: bold; font-size: 20px; color: {p['text']}; }}
.band-tagline {{ font-size: 12px; color: {p['muted']}; }}
.logo-divider {{ background-color: {p['border']}; min-width: 1px; }}
button.icon-btn {{ border-radius: 8px; border: 1px solid {p['border']};
  background-color: {p['card']}; color: {p['text']}; padding: 5px 9px;
  min-height: 0; background-image: none; }}
button.icon-btn:hover {{ background-color: {p['border']}; }}
.tabbar {{ border-bottom: 1px solid {p['border']}; }}
button.tab {{ background-color: transparent; background-image: none;
  border: none; border-radius: 999px; color: {p['muted']};
  padding: 5px 12px; min-height: 0; }}
button.tab:hover {{ color: {p['text']}; }}
button.tab label {{ color: {p['muted']}; }}
/* Active tab: a filled accent pill with white text (issue #429 review, S1).
   The label follows the button colour, so it is never muted-on-accent. The
   fill is the darker accent_ink so white text clears WCAG 4.5. */
button.tab.active {{ background-color: {p['accent_ink']}; color: #ffffff; }}
button.tab.active label {{ color: #ffffff; }}
.page-title {{ font-weight: bold; font-size: 28px; color: {p['text']}; }}
.page-sub {{ font-size: 13px; color: {p['muted']}; }}
.accent-bar {{ background-color: {p['accent']}; min-width: 4px;
  border-radius: 2px; }}
.card {{ background-color: {p['card']}; border: 1px solid {p['border']};
  border-radius: 12px; padding: 12px; color: {p['text']}; }}
.card.primary {{ border: 1px solid {p['accent']};
  box-shadow: 0 0 14px {_rgba(pal.accent, 0.35)}; }}
.divider {{ background-color: {p['border']}; min-height: 1px; }}
.vdiv {{ background-color: {p['border']}; min-width: 1px; }}
.dev-name {{ font-weight: bold; font-size: 22px; color: {p['text']}; }}
.dev-name-sm {{ font-weight: bold; font-size: 15px; color: {p['text']}; }}
.detail {{ font-size: 12px; color: {p['muted']}; }}
.raw {{ font-size: 11px; color: {p['muted']}; font-style: italic; }}
.small-label {{ font-size: 11px; color: {p['muted']}; }}
/* Status pills: tinted translucent fill + coloured border + the theme text
   colour (issue #429 review, S1) - never solid colour-on-same-colour, which is
   how "Default output" came out green-on-green. */
.pill {{ border-radius: 999px; padding: 2px 10px; font-size: 11px;
  color: {p['text']}; }}
.pill label {{ color: {p['text']}; }}
.pill.ok {{ background-color: {_rgba(pal.ok, 0.18)}; border: 1px solid {p['ok']}; }}
.pill.warn {{ background-color: {_rgba(pal.warn, 0.18)}; border: 1px solid {p['warn']}; }}
.pill.off {{ background-color: {_rgba(pal.off, 0.20)}; border: 1px solid {p['off']}; }}
.pill.ai {{ background-color: {_rgba(pal.ai, 0.20)}; border: 1px solid {p['ai']}; }}
.pill.value {{ background-color: {p['card']}; border: 1px solid {p['border']}; }}
.footer {{ border-top: 1px solid {p['border']}; }}
.dot-ok {{ background-color: {p['ok']}; min-width: 8px; min-height: 8px;
  border-radius: 50%; }}
.dot-warn {{ background-color: {p['warn']}; min-width: 8px; min-height: 8px;
  border-radius: 50%; }}
/* Footer link (issue #429 review, S7): accent text, no grey box. */
button.link {{ background-color: transparent; background-image: none;
  border: none; color: {p['accent']}; padding: 2px 4px; }}
button.link:hover {{ background-color: transparent; color: {p['accent']}; }}
button.outline {{ border: 1px solid {p['border']}; border-radius: 8px;
  background-image: none; background-color: {p['card']}; color: {p['text']};
  padding: 4px 10px; min-height: 0; }}
button.primary {{ border: none; border-radius: 8px; background-image: none;
  background-color: {p['accent_ink']}; color: #ffffff; padding: 4px 12px;
  min-height: 0; }}
list, row {{ background-color: {p['card']}; color: {p['text']}; border: none; }}
/* Connector dropdown: readable in every theme (11.26.4 review). */
combobox button, combobox box.linked button {{ background-image: none;
  background-color: {p['bg']}; color: {p['text']}; border: 1px solid {p['border']};
  border-radius: 8px; box-shadow: none; text-shadow: none; }}
combobox button label, combobox button arrow, combobox cellview {{ color: {p['text']}; }}
button.link {{ box-shadow: none; outline: none; }}
combobox, combobox button {{ background-color: {p['card']}; color: {p['text']};
  border: 1px solid {p['border']}; border-radius: 6px; }}
combobox window, combobox row, combobox list {{ background-color: {p['card']};
  color: {p['text']}; }}
"""


def resolve_palette(name) -> Palette:
    """"dark" or "light", or None to follow the desktop theme (issue #537)."""
    if name is None:
        context = Gtk.Window().get_style_context()

        def lookup(colour):
            found, rgba = context.lookup_color(colour)
            return (rgba.red, rgba.green, rgba.blue) if found else None
        return family.palette_from_theme(lookup)
    return family.palette_for(name == "dark")


def _sound_settings():
    """MATE's own sound settings, or None where they are not installed."""
    source = Gio.SettingsSchemaSource.get_default()
    if source is None or source.lookup("org.mate.sound", True) is None:
        return None
    return Gio.Settings.new("org.mate.sound")


def _sound_themes(root="/usr/share/sounds"):
    """(id, name) of every installed sound theme."""
    themes = []
    try:
        names = sorted(os.listdir(root))
    except OSError:
        return themes
    for name in names:
        index = GLib.KeyFile()
        try:
            index.load_from_file(os.path.join(root, name, "index.theme"), GLib.KeyFileFlags.NONE)
            themes.append((name, index.get_locale_string("Sound Theme", "Name", None)))
        except GLib.Error:
            continue
    return themes


def _reports_failure(handler):
    """A click while the sound server is gone says so in the status line (#538)."""
    @functools.wraps(handler)
    def wrapped(self, *args, **kwargs):
        try:
            return handler(self, *args, **kwargs)
        except spaced_sound.BackendUnavailable as error:
            self._set_status("The sound server does not answer: %s" % error, "warn")
            return None
    return wrapped


# ------------------------------------------------------------------ widgets
def _lbl(text, cls="detail", wrap=False):
    lab = Gtk.Label(label=text)
    lab.get_style_context().add_class(cls)
    lab.set_xalign(0)
    if wrap:
        lab.set_line_wrap(True)
        lab.set_max_width_chars(60)
    return lab


def _dot(cls):
    d = Gtk.Box()
    d.get_style_context().add_class(cls)
    d.set_valign(Gtk.Align.CENTER)
    return d


def _tint(pixbuf, colour):
    """Recolour a line icon to the theme text colour, keeping the alpha mask."""
    r = int(colour[0] * 255)
    g = int(colour[1] * 255)
    b = int(colour[2] * 255)
    src = pixbuf.get_pixels()
    channels = pixbuf.get_n_channels()
    rowstride = pixbuf.get_rowstride()
    out = bytearray(src)
    for y in range(pixbuf.get_height()):
        base = y * rowstride
        for x in range(pixbuf.get_width()):
            off = base + x * channels
            if channels >= 4 and out[off + 3] == 0:
                continue
            out[off] = r
            out[off + 1] = g
            out[off + 2] = b
    return GdkPixbuf.Pixbuf.new_from_data(
        bytes(out), pixbuf.get_colorspace(), pixbuf.get_has_alpha(), 8,
        pixbuf.get_width(), pixbuf.get_height(), rowstride)


def _line_icon(pal, name, px=24):
    """A shipped line icon tinted with the theme's text colour (no theme lookup)."""
    path = "%s/icons/%s.svg" % (ICON_DIR, name)
    try:
        pb = GdkPixbuf.Pixbuf.new_from_file_at_size(path, px, px)
        pb = _tint(pb, pal.text)
        return Gtk.Image.new_from_pixbuf(pb)
    except Exception:
        img = Gtk.Image.new_from_icon_name("image-x-generic-symbolic",
                                           Gtk.IconSize.BUTTON)
        return img


def _logo_image(px=40):
    try:
        pb = GdkPixbuf.Pixbuf.new_from_file_at_size("%s/planet.svg" % ICON_DIR,
                                                    px, px)
        return Gtk.Image.new_from_pixbuf(pb)
    except Exception:
        return Gtk.Image.new_from_file("%s/planet.svg" % ICON_DIR)


def _art_image():
    return Gtk.Image.new_from_file("%s/band-art.svg" % ICON_DIR)


class Meter(Gtk.DrawingArea):
    """Segmented level meter; em dash on no data, never a fake bar."""

    def __init__(self, pal, levels, peak_db=None, width=150, height=14, db_scale=False):
        super().__init__()
        self.db_scale = db_scale
        self.pal, self.levels, self.peak_db = pal, levels, peak_db
        self.set_size_request(width, height)
        self.connect("draw", self._draw)

    def set_levels(self, levels):
        self.levels = levels
        self.queue_draw()

    def _draw(self, _w, cr):
        alloc = self.get_allocation()
        w, h = alloc.width, alloc.height
        # A 60 dB span with 2 dB segments, changing colour at -18 and -6.
        segs, gap = (30 if self.db_scale else 14), 2
        yellow, red = (0.70, 0.90) if self.db_scale else (0.62, 0.86)
        sw = (w - gap * (segs - 1)) / segs
        levels = self.levels or ()
        top = max(levels) if levels else 0.0
        for i in range(segs):
            frac = (i + 1) / segs
            lit = i / segs < top if self.db_scale else frac <= top
            if lit:
                if frac > red:
                    cr.set_source_rgba(*self.pal.level_peak)
                elif frac > yellow:
                    cr.set_source_rgba(*self.pal.level_mid)
                else:
                    cr.set_source_rgba(*self.pal.level_start)
            else:
                cr.set_source_rgba(*self.pal.meter_track, 0.55)
            cr.rectangle(i * (sw + gap), 0, sw, h)
            cr.fill()
        if self.peak_db is not None and (self.db_scale or top > 0):
            marker = 1 + self.peak_db / 60 if self.db_scale else top
            x = min(w - 2, max(0, marker * w))
            cr.set_source_rgba(*self.pal.text)
            cr.rectangle(x, 0, 1.5, h)
            cr.fill()
        return False


def _scale(value, above100=False):
    scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0,
                                     150 if above100 else 100, 1)
    scale.set_value(value)
    scale.set_draw_value(False)
    scale.set_hexpand(True)
    return scale


def _status_pill(text, kind):
    box = Gtk.Box()
    box.get_style_context().add_class("pill")
    box.get_style_context().add_class(kind)
    box.pack_start(_lbl(text, "detail"), False, False, 0)
    return box


def _value_pill(text):
    """A small neutral pill for a value such as the volume percentage (S6)."""
    box = Gtk.Box()
    box.get_style_context().add_class("pill")
    box.get_style_context().add_class("value")
    box.pack_start(_lbl(text, "detail"), False, False, 0)
    return box


# ------------------------------------------------------------------ the app
class SoundManager:
    def __init__(self, backend: Backend, pal: Palette, preview=False,
                 launcher=None, which=None, sound_settings=None):
        self.backend = backend
        self.pal = pal
        self.preview = preview
        self.sound_settings = sound_settings  # None: the Effects page cannot change anything
        # Injectable so the tests can capture the argv without spawning (#467).
        self._spawn = launcher or _detached_spawn
        self._which = which or shutil.which
        self.current_page = "output"
        self._listening_raw = None
        self._mic_timer = None
        self._clipped_sources = set()
        self._calibration = None
        self._mic_undo = {}
        self._visible = True
        # Issue #492: the app must track volume changed outside it. The
        # event subscription below drives a debounced page refresh; the
        # drag flags keep that refresh from rebuilding the page under the
        # pointer while a slider is being dragged.
        self._event_stream = None
        self._event_watch = None
        self._event_carry = ""
        self._dragging = False
        self._refresh_pending = False
        self._refresh_id = None
        self._volume_pills = {}
        self._server_was_down = False
        self.win = Gtk.Window(title="Spaced Sound Manager")
        # Issue #480: the launcher and window carry the app's own icon.
        self.win.set_icon_name("spaced-sound-manager")
        self.win.set_default_size(900, 680)
        self.win.set_size_request(720, 540)
        self.win.connect("destroy", self._stop_microphone)
        self.win.connect("hide", self._stop_microphone)
        self.win.connect("destroy", Gtk.main_quit)
        self.win.connect("destroy", self._stop_event_tracking)
        self.win.connect("window-state-event", self._on_state)

        self._build()

    def _build(self):
        """(Re)build the whole window in the present colours."""
        if self.win.get_child() is not None:
            self._stop_microphone()
            self.win.remove(self.win.get_child())
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.win.add(outer)
        outer.pack_start(self._header_band(), False, False, 0)
        outer.pack_start(self._tab_bar(), False, False, 0)
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        body.set_margin_start(16)
        body.set_margin_end(16)
        body.set_margin_top(14)
        body.set_margin_bottom(6)
        outer.pack_start(body, True, True, 0)
        self.stack = Gtk.Stack()
        self.stack.set_transition_type(Gtk.StackTransitionType.NONE)
        footer = self._footer()  # first: a page can fail and report in it
        self._add_pages()
        # The more outputs, the taller the page: it scrolls, or the window would
        # run off a 1366x768 screen (found by scripts/screen-fit-gate.sh).
        scroller = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        scroller.set_overlay_scrolling(False)
        scroller.add(self.stack)
        body.pack_start(scroller, True, True, 0)
        outer.pack_start(footer, False, False, 0)
        if self.preview:
            self._insensitive(outer)

    def set_palette(self, pal):
        """The desktop theme changed between dark and light (issue #537)."""
        self.pal = pal
        self._volume_pills = {}
        self._build()
        self.win.get_child().show_all()
        self.stack.set_visible_child_name(self.current_page)
        self._set_active_tab(self.current_page)

    def _add_pages(self):
        # Without a sound server every page is the one that can start it (#538).
        reason = None
        for name in PAGES:
            page = None
            if reason is None or name == "effects":
                try:
                    page = self._page(name)
                except spaced_sound.BackendUnavailable as error:
                    reason = reason or str(error)
            self.stack.add_titled(page or self._page_server_down(reason), name, TAB_LABEL[name])
        if reason is not None:
            self._set_status("The sound server is not running", "warn")
        elif self._server_was_down:
            self._set_status("Sound is working")
            self._start_event_tracking()
        self._server_was_down = reason is not None

    def _page_server_down(self, reason):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        box.pack_start(self._page_heading("No sound", "The sound server is not running"),
                       False, False, 0)
        card = self._card(primary=True)
        card.pack_start(_lbl("Spaced can start it again. Programs that are open may need a "
                             "restart before they play sound.", "detail", wrap=True), False, False, 0)
        fix = Gtk.Button(label="Fix it for me")
        fix.get_style_context().add_class("primary")
        fix.set_halign(Gtk.Align.START)
        fix.connect("clicked", self._start_server)
        card.pack_start(fix, False, False, 0)
        card.pack_start(_lbl(reason, "raw", wrap=True), False, False, 0)
        box.pack_start(card, False, False, 0)
        return box

    def _start_server(self, _btn=None):
        self._set_status("Starting the sound server…")
        self._stop_event_tracking()
        try:
            self._spawn(["pulseaudio", "--start"])
        except OSError as error:
            self._set_status("The sound server cannot be started: %s" % error, "warn")
            return
        GLib.timeout_add(1500, self._reload)

    # ----- header band -----------------------------------------------------
    def _header_band(self):
        band = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        band.get_style_context().add_class("band")
        band.set_margin_start(16)
        band.set_margin_end(16)
        band.set_margin_top(12)
        band.set_margin_bottom(8)

        logo = _logo_image(40)
        band.pack_start(logo, False, False, 0)

        div = Gtk.Box()
        div.get_style_context().add_class("logo-divider")
        div.set_size_request(1, 40)
        band.pack_start(div, False, False, 0)

        col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        col.pack_start(_lbl("Spaced Sound Manager", "band-title"), False,
                       False, 0)
        col.pack_start(_lbl("Your sound, beautifully connected.", "band-tagline"),
                       False, False, 0)
        band.pack_start(col, False, False, 0)

        # The faint space art is drawn by the band's own navy colour
        # (FAMILY-LOOK §1: "a pure gradient if simpler"). A shipped SVG here
        # rendered as a broken white image in the middle of the header (issue
        # #429 review, S2), so the band keeps just the navy fill.
        spacer = Gtk.Box()
        spacer.set_hexpand(True)
        band.pack_start(spacer, True, True, 0)

        info = _line_icon(self.pal, "info", 18)
        info_btn = Gtk.Button()
        info_btn.add(info)
        info_btn.get_style_context().add_class("icon-btn")
        info_btn.set_tooltip_text("About Spaced Sound Manager")
        info_btn.connect("clicked", self._show_about)
        band.pack_start(info_btn, False, False, 0)
        refresh = _line_icon(self.pal, "refresh", 18)
        refresh_btn = Gtk.Button()
        refresh_btn.add(refresh)
        refresh_btn.get_style_context().add_class("icon-btn")
        refresh_btn.set_tooltip_text("Look for changes now")
        refresh_btn.connect("clicked", self._reload)
        band.pack_start(refresh_btn, False, False, 0)
        return band

    # ----- tab bar ---------------------------------------------------------
    def _tab_bar(self):
        bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        bar.get_style_context().add_class("tabbar")
        bar.set_margin_start(16)
        bar.set_margin_end(16)
        bar.set_halign(Gtk.Align.CENTER)
        self._tab_buttons = {}
        for name in PAGES:
            btn = Gtk.Button()
            inner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            inner.pack_start(_line_icon(self.pal, name, 16), False, False, 0)
            inner.pack_start(_lbl(TAB_LABEL[name], "detail"), False, False, 0)
            btn.add(inner)
            btn.get_style_context().add_class("tab")
            btn.connect("clicked", self._switch_page, name)
            bar.pack_start(btn, False, False, 0)
            self._tab_buttons[name] = btn
        self._set_active_tab("output")
        return bar

    def _set_active_tab(self, name):
        for n, btn in self._tab_buttons.items():
            ctx = btn.get_style_context()
            if n == name:
                ctx.add_class("active")
            else:
                ctx.remove_class("active")

    def _switch_page(self, _btn, name):
        if name != "input":
            self._stop_microphone()
        self.current_page = name
        self.stack.set_visible_child_name(name)
        self._set_active_tab(name)

    # ----- page heading ----------------------------------------------------
    def _page_heading(self, title, subtitle):
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        bar = Gtk.Box()
        bar.get_style_context().add_class("accent-bar")
        bar.set_size_request(4, 40)
        bar.set_valign(Gtk.Align.CENTER)
        row.pack_start(bar, False, False, 0)
        col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        col.set_valign(Gtk.Align.CENTER)
        col.pack_start(_lbl(title, "page-title"), False, False, 0)
        sub = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        sub.pack_start(_dot("dot-ok"), False, False, 0)
        sub.pack_start(_lbl(subtitle, "page-sub"), False, False, 0)
        col.pack_start(sub, False, False, 0)
        row.pack_start(col, True, True, 0)
        return row

    # ----- footer ----------------------------------------------------------
    def _footer(self):
        foot = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        foot.get_style_context().add_class("footer")
        foot.set_margin_start(16)
        foot.set_margin_end(16)
        foot.set_margin_top(8)
        foot.set_margin_bottom(10)
        # One status line that always says what is going on (issue #467
        # step 4): a failed switch paints its error here, never silently.
        self._status_dot = _dot("dot-ok")
        self._status_label = _lbl("Sound is working", "page-sub")
        foot.pack_start(self._status_dot, False, False, 0)
        foot.pack_start(self._status_label, False, False, 0)
        link = Gtk.Button(label="Manage app volumes")
        link.get_style_context().add_class("link")
        link.connect("clicked", self._switch_page, "applications")
        foot.pack_end(link, False, False, 0)
        return foot

    def _set_status(self, text, kind="ok"):
        self._status_label.set_text(text)
        ctx = self._status_dot.get_style_context()
        for cls in ("dot-ok", "dot-warn"):
            ctx.remove_class(cls)
        ctx.add_class("dot-warn" if kind == "warn" else "dot-ok")

    # ----- pages -----------------------------------------------------------
    def _page(self, name):
        return getattr(self, "_page_" + name)()

    def _devices(self):
        return self.backend.devices()

    def _outputs(self):
        return [d for d in self._devices() if not d.is_input]

    def _inputs(self):
        return [d for d in self._devices() if d.is_input]

    def _page_output(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        outputs = self._outputs()
        default = next((d for d in outputs if d.is_default),
                       outputs[0] if outputs else None)
        n_out, n_in = len(outputs), len(self._inputs())
        box.pack_start(self._page_heading(
            "Sound output",
            "%d outputs · %d microphones · Audio is working" % (n_out, n_in)),
            False, False, 0)
        if default:
            box.pack_start(self._big_card(default), False, False, 0)
        if len(outputs) > 1:
            box.pack_start(_lbl("Other outputs", "small-label"), False,
                           False, 0)
            for d in outputs:
                if d is not default:
                    box.pack_start(self._compact_row(d, is_input=False),
                                   False, False, 0)
        box.pack_start(_lbl(
            "Sound goes to the %s. To listen on the speakers instead, pick "
            "them above." % (default.friendly if default else "monitor"),
            "detail"), False, False, 0)
        return box

    def _page_input(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        inputs = self._inputs()
        default = next((d for d in inputs if d.is_default),
                       inputs[0] if inputs else None)
        if self._listening_raw and (
                not default or default.raw != self._listening_raw
                or default.muted or not default.available):
            self._stop_microphone()
        box.pack_start(self._page_heading(
            "Sound input",
            "%d microphones" % len(inputs)), False, False, 0)
        if default:
            box.pack_start(self._big_card(default), False, False, 0)
        for d in inputs:
            if d is not default:
                box.pack_start(self._compact_row(d, is_input=True), False,
                               False, 0)
        box.pack_start(_lbl(
            "Your microphone is the %s. If an app records silence, check the "
            "app's own microphone setting." % (default.friendly if default else
                                               "default"),
            "detail"), False, False, 0)
        return box

    def _page_applications(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        box.pack_start(self._page_heading("Applications",
                                          "Per-app volume, kept apart from "
                                          "your other sounds"), False, False, 0)
        streams = self.backend.streams()
        for group in ("playing", "recording"):
            items = [s for s in streams if s["kind"] == group]
            card = self._card()
            card.pack_start(_lbl("Playing" if group == "playing" else
                                 "Recording", "dev-name-sm"), False, False, 0)
            if not items:
                card.pack_start(_lbl(
                    "Nothing is playing or recording sound right now.",
                    "detail"), False, False, 0)
            for s in items:
                card.pack_start(self._app_row(s), False, False, 0)
            box.pack_start(card, False, False, 0)
        box.pack_start(_lbl("An app too quiet? Set its own slider here; it "
                            "never changes your other sounds.", "detail"),
                       False, False, 0)
        return box

    def _page_effects(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        box.pack_start(self._page_heading("Effects",
                                          "Event sounds your desktop plays"),
                       False, False, 0)
        card = self._card()
        card.pack_start(_lbl("Sounds when things happen", "dev-name-sm"),
                        False, False, 0)
        settings = self.sound_settings

        def check(text, key):
            button = Gtk.CheckButton(label=text)
            if settings is not None:
                settings.bind(key, button, "active", Gio.SettingsBindFlags.DEFAULT)
            else:
                button.set_sensitive(False)
            return button
        # Issue #536: these are MATE's own settings, so the desktop follows them.
        card.pack_start(check("Play sounds when things happen", "event-sounds"),
                        False, False, 0)
        card.pack_start(check("Play sounds for typing and clicks", "input-feedback-sounds"),
                        False, False, 0)
        box.pack_start(card, False, False, 0)
        card = self._card()
        card.pack_start(_lbl("Alert sound", "dev-name-sm"), False, False, 0)
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        row.pack_start(_lbl("Sound theme:", "detail"), False, False, 0)
        combo = Gtk.ComboBoxText()
        combo.append("__no_sounds", "No sounds")
        for theme, title in _sound_themes():
            combo.append(theme, title)
        if settings is not None:
            settings.bind("theme-name", combo, "active-id", Gio.SettingsBindFlags.DEFAULT)
        else:
            combo.set_active(0)
            combo.set_sensitive(False)
        row.pack_start(combo, False, False, 0)
        card.pack_start(row, False, False, 0)
        box.pack_start(card, False, False, 0)
        card = self._card()
        card.pack_start(_lbl("Loudness", "dev-name-sm"), False, False, 0)
        loud = check("Allow volume above 100 %", "volume-overamplifiable")
        loud.connect("toggled", lambda *_: GLib.idle_add(self._reload))
        card.pack_start(loud, False, False, 0)
        box.pack_start(card, False, False, 0)
        box.pack_start(_lbl("Event sounds are played by your desktop, not by "
                            "this app.", "detail"), False, False, 0)
        return box

    def _page_advanced(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        box.pack_start(self._page_heading("Advanced",
                                          "Raw sound-server names, shown once"),
                       False, False, 0)
        card = self._card()
        card.pack_start(_lbl("Cards and profiles", "dev-name-sm"), False,
                        False, 0)
        for d in self._devices():
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
            col.pack_start(_lbl(d.friendly, "dev-name-sm"), False, False, 0)
            # the ONLY screen where raw PulseAudio/ALSA strings appear (§10)
            col.pack_start(_lbl(d.raw, "raw"), False, False, 0)
            row.pack_start(col, True, True, 0)
            # The card's real profiles, or no list at all: made-up entries that do
            # nothing help nobody (issues #480 and #539).
            try:
                profiles = self.backend.profiles(d.raw)
            except Exception:
                profiles = []
            if profiles:
                combo = Gtk.ComboBoxText()
                for _name, desc, _active in profiles:
                    combo.append_text(desc or _name)
                combo.set_active(next((i for i, p in enumerate(profiles)
                                      if p[2]), 0))
                combo.connect("changed", self._set_profile, d.raw)
                row.pack_start(combo, False, False, 0)
            card.pack_start(row, False, False, 0)
        card.pack_start(_lbl("Changing this turns the sound off for a second "
                             "and moves sounds that are playing onto the new "
                             "setup.", "detail"), False, False, 0)
        box.pack_start(card, False, False, 0)
        card = self._card()
        card.pack_start(_lbl("Trouble", "dev-name-sm"), False, False, 0)
        old_btn = Gtk.Button(label="Open the old Sound Preferences")
        old_btn.connect("clicked", self._open_old_sound_preferences)
        card.pack_start(old_btn, False, False, 0)
        card.pack_start(_lbl("Spaced Linux does not install an equaliser "
                             "with the PulseAudio release.", "detail"), False,
                        False, 0)
        box.pack_start(card, False, False, 0)
        return box

    # ----- card building ---------------------------------------------------
    def _card(self, primary=False):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        box.get_style_context().add_class("card")
        if primary:
            box.get_style_context().add_class("primary")
        return box

    def _big_card(self, d: Device):
        card = self._card(primary=True)
        head = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        icon = _line_icon(self.pal, KIND_ICON.get(d.icon_kind, "generic"), 64)
        icon.set_valign(Gtk.Align.CENTER)
        head.pack_start(icon, False, False, 0)
        vdiv = Gtk.Box()
        vdiv.get_style_context().add_class("vdiv")
        vdiv.set_size_request(1, 56)
        head.pack_start(vdiv, False, False, 0)

        mid = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        name_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        # The big-card name is the short device name; the "(HDMI on RTX 4070
        # Ti SUPER)" tail lives on the detail line instead, so the name no
        # longer repeats the detail (issue #429 review, S4).
        short = d.friendly.split(" (")[0]
        name_row.pack_start(_lbl(short, "dev-name"), False, False, 0)
        pill = self._pill_for(d)
        if pill is not None:
            name_row.pack_start(pill, False, False, 0)
        mid.pack_start(name_row, False, False, 0)
        if d.icon_kind == "hdmi_output" and getattr(d, "gpu", ""):
            detail = "HDMI audio \u00b7 %s" % d.gpu
        else:
            detail = d.detail
        mid.pack_start(_lbl(detail, "detail"), False, False, 0)
        head.pack_start(mid, True, True, 0)

        if not d.is_input and d.levels:  # the server reports no level: no dead meter (#569)
            meter_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            meter_col.set_valign(Gtk.Align.CENTER)
            meter_col.pack_start(_lbl("Audio activity", "small-label"), False,
                                 False, 0)
            meter_col.pack_start(Meter(self.pal, d.levels, d.peak_db), False,
                                 False, 0)
            head.pack_start(meter_col, False, False, 0)
        card.pack_start(head, False, False, 0)

        # mute button + "Volume" label + slider + percent pill (issue #429
        # review, S6).
        vol_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        mute = Gtk.Button()
        mute.add(_line_icon(self.pal, "mute" if d.muted else "unmute", 16))
        mute.get_style_context().add_class("outline")
        mute.connect("clicked", self._toggle_mute, d.raw)
        vol_row.pack_start(_lbl("Volume", "small-label"), False, False, 0)
        vol_row.pack_start(mute, False, False, 0)
        # Issue #492: the slider had no handler at all, so dragging it never
        # reached the sound server. It writes the volume now. The button
        # handlers mark an active drag so the server events the write causes
        # do not rebuild the page under the pointer until the drag ends.
        slider = _scale(d.volume, above100=d.volume > 100 or (
            not d.is_input and self.sound_settings is not None
            and self.sound_settings.get_boolean("volume-overamplifiable")))
        slider.connect("value-changed", self._set_volume, d.raw)
        slider.connect("button-press-event", self._on_slider_press)
        slider.connect("button-release-event", self._on_slider_release)
        vol_row.pack_start(slider, True, True, 0)
        pill = _value_pill("%d%%" % d.volume)
        self._volume_pills[d.raw] = pill.get_children()[0]
        vol_row.pack_start(pill, False, False, 0)
        card.pack_start(vol_row, False, False, 0)

        if d.ports:
            conn = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            conn.pack_start(_lbl("Connector:", "detail"), False, False, 0)
            combo = Gtk.ComboBoxText()
            for port in d.ports:
                combo.append_text(port.name +
                                  (" (nothing plugged in)"
                                   if not port.available else ""))
            # Issue #480: the combo was dead and always showed the first
            # entry; it now shows the active port and switches on change.
            active = next((i for i, p in enumerate(d.ports)
                           if p.raw and p.raw == d.active_port), 0)
            combo.set_active(active)
            combo.connect("changed", self._set_port, d.raw)
            conn.pack_start(combo, False, False, 0)
            card.pack_start(conn, False, False, 0)

        if d.is_input:
            if d.input_warning:
                card.pack_start(_status_pill(d.input_warning, "warn"), False, False, 0)
            card.pack_start(self._mic_guard_row(d), False, False, 0)

        actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        if d.is_input:
            self._calibrate_button = Gtk.Button(label="Set level for me")
            self._calibrate_button.set_sensitive(self._calibration is None)
            self._calibrate_button.connect("clicked", self._start_calibration, d.raw)
            actions.pack_start(self._calibrate_button, False, False, 0)
            self._undo_button = Gtk.Button(label="Undo")
            self._undo_button.set_tooltip_text("Restore the gain before the last calibration")
            self._undo_button.connect("clicked", self._undo_calibration, d.raw)
            self._undo_button.set_sensitive(d.raw in self._mic_undo and not self._calibration)
            actions.pack_start(self._undo_button, False, False, 0)
        else:
            test = Gtk.Button(label="Test sound")
            test.get_style_context().add_class("outline")
            test.connect("clicked", self._test_sound, d.raw)
            actions.pack_start(test, False, False, 0)
        dev_btn = Gtk.Button(label="Device settings")
        dev_btn.get_style_context().add_class("outline")
        dev_btn.connect("clicked", self._device_settings, d.raw)
        actions.pack_start(dev_btn, False, False, 0)
        # The default card already IS the one apps use, so it does not offer to
        # make itself the default (issue #429 review, S5).
        if not d.is_default:
            make = Gtk.Button(
                label="Make this the one apps use" if not d.is_input
                else "Make this the one apps record from")
            make.get_style_context().add_class("primary")
            # Issue #480: the button was dead; it makes this device the default
            # (and moves the streams that are playing, issue #467).
            make.connect("clicked", self._use_device, d.raw, d.is_input)
            actions.pack_end(make, False, False, 0)
        card.pack_start(actions, False, False, 0)
        return card

    def _compact_row(self, d: Device, is_input):
        row = self._card()
        row.set_orientation(Gtk.Orientation.HORIZONTAL)
        icon = _line_icon(self.pal, KIND_ICON.get(d.icon_kind, "generic"), 28)
        icon.set_valign(Gtk.Align.CENTER)
        row.pack_start(icon, False, False, 0)
        col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        col.set_valign(Gtk.Align.CENTER)
        col.pack_start(_lbl(d.friendly, "dev-name-sm"), False, False, 0)
        col.pack_start(_lbl(d.detail, "detail"), False, False, 0)
        row.pack_start(col, True, True, 0)
        if d.muted:
            row.pack_start(_status_pill("Muted", "warn"), False, False, 0)
        elif not d.available:
            row.pack_start(_status_pill("Disconnected", "off"), False, False, 0)
        if d.levels:
            row.pack_start(Meter(self.pal, d.levels, d.peak_db, width=90), False,
                           False, 0)
        btn = Gtk.Button(label="Use input" if is_input else "Use output")
        if not d.available and not d.muted:
            btn.set_sensitive(False)
        btn.get_style_context().add_class("outline")
        btn.set_valign(Gtk.Align.CENTER)
        btn.connect("clicked", self._use_device, d.raw, is_input)
        row.pack_start(btn, False, False, 0)
        return row

    def _app_row(self, s):
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        row.pack_start(Gtk.Image.new_from_icon_name(
            s.get("icon", "application-x-executable-symbolic"),
            Gtk.IconSize.BUTTON), False, False, 0)
        col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        col.set_valign(Gtk.Align.CENTER)
        col.pack_start(_lbl(s["name"], "dev-name-sm"), False, False, 0)
        col.pack_start(_lbl("→ " + s["route"], "detail"), False, False, 0)
        row.pack_start(col, True, True, 0)
        if s["levels"]:
            row.pack_start(Meter(self.pal, s["levels"], None, width=90), False,
                           False, 0)
        # Issue #492: the per-app sliders did nothing. Each one now writes
        # its own stream's volume; the drag guard works as on the big card.
        slider = _scale(s["volume"])
        slider.connect("value-changed", self._set_stream_volume, s)
        slider.connect("button-press-event", self._on_slider_press)
        slider.connect("button-release-event", self._on_slider_release)
        row.pack_start(slider, False, True, 0)
        row.set_size_request(200, -1)
        move = Gtk.Button(label="Move to…")
        move.get_style_context().add_class("outline")
        move.set_valign(Gtk.Align.CENTER)
        # Issue #480: the button was dead; it moves the stream to another
        # device through a picker dialog.
        move.connect("clicked", self._move_stream, s)
        row.pack_start(move, False, False, 0)
        return row

    def _pill_for(self, d: Device):
        if d.is_input and d.input_warning:
            return None  # The full warning appears beside the gain control.
        if d.muted:
            return _status_pill("Muted", "warn")
        if d.is_default:
            return _status_pill("Default input" if d.is_input else "Default output", "ok")
        if not d.available:
            return _status_pill("Disconnected", "off")
        return None

    # ----- microphone-listening guard (DESIGN.md §7) -----------------------
    def _mic_guard_row(self, d: Device):
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self._mic_button = Gtk.Button(label="Stop" if self._listening_raw
                                      else "Show my microphone level")
        self._mic_button.get_style_context().add_class("outline")
        self._mic_button.connect("clicked", self._toggle_mic_level, d.raw)
        row.pack_start(self._mic_button, False, False, 0)
        self._mic_meter = Meter(self.pal, (), width=180, height=24, db_scale=True)
        row.pack_start(self._mic_meter, True, True, 0)
        self._mic_readout = _lbl("", "detail")
        row.pack_start(self._mic_readout, False, False, 0)
        self._clip_reset = Gtk.Button(label="Clipped · Reset")
        self._clip_reset.set_no_show_all(True)
        self._clip_reset.set_visible(d.raw in self._clipped_sources)
        self._clip_reset.connect("clicked", self._reset_clip, d.raw)
        row.pack_start(self._clip_reset, False, False, 0)
        return row

    def _reset_clip(self, button, raw):
        self._clipped_sources.discard(raw)
        button.hide()

    def _toggle_mic_level(self, _btn, raw):
        if self._listening_raw:
            self._stop_microphone()
            return
        if self.current_page != "input" or not self._visible or self.preview:
            return
        try:
            self._check_microphone(raw)
            if not self.backend.open_microphone_level(raw, on_input_page=True,
                                                      user_authorized=True):
                return
        except spaced_sound.BackendUnavailable as exc:
            self._set_status(str(exc), "warn")
            return
        self._peak_until = 0
        self._listening_raw = raw
        self._last_mic_sample = time.monotonic()
        self._mic_button.set_label("Stop")
        self._mic_timer = GLib.timeout_add(60, self._read_microphone)

    def _check_microphone(self, raw):
        inputs = self._inputs()
        selected = next((d for d in inputs if d.is_default), inputs[0] if inputs else None)
        if not selected or selected.raw != raw or not selected.available:
            raise spaced_sound.BackendUnavailable("Microphone changed. Please try again.")
        if selected.muted:
            raise spaced_sound.BackendUnavailable("Unmute the microphone to measure its level.")

    def _start_calibration(self, button, raw):
        if self.current_page != "input" or self.preview or not self._visible or self._calibration:
            return
        try:
            self._check_microphone(raw)
            levels = self.backend.source_levels(raw)
            if not max(levels):
                raise spaced_sound.BackendUnavailable("Raise the microphone gain above zero first.")
        except spaced_sound.BackendUnavailable as exc:
            self._set_status(str(exc), "warn")
            return
        # Start a fresh stream so the five seconds exclude buffered meter audio.
        self._stop_microphone()
        self._toggle_mic_level(button, raw)
        if self._listening_raw != raw:
            return
        self._calibration = spaced_sound.MicCalibration(raw, levels)
        self._calibration_deadline = time.monotonic() + 8
        button.set_sensitive(False)
        self._undo_button.set_sensitive(False)
        self._set_status("Talk normally for 5 seconds. Press Stop to cancel.")

    def _finish_calibration(self, measurement):
        if measurement is not self._calibration:
            return
        raw = measurement.raw
        self._calibration = None
        self._stop_microphone()
        try:
            levels, summary = measurement.result()
            self._check_microphone(raw)
            if self.backend.source_levels(raw) != measurement.original:
                raise spaced_sound.BackendUnavailable("Gain changed during measurement. Try again.")
            if levels == measurement.original:
                self._set_status(summary + " · Gain unchanged.")
                return
            self.backend.set_source_levels(raw, levels)
            self._mic_undo[raw] = (measurement.original, levels)
            percent = round(100 * max(levels) / spaced_sound.NORMAL_VOLUME)
            self._set_status(f"{summary} · Gain set to {percent}%.")
            self._reload()
        except spaced_sound.BackendUnavailable as exc:
            self._set_status(str(exc), "warn")

    def _undo_calibration(self, _button, raw):
        if self._calibration or raw not in self._mic_undo:
            return
        try:
            original, applied = self._mic_undo[raw]
            if self.backend.source_levels(raw) != applied:
                del self._mic_undo[raw]
                _button.set_sensitive(False)
                self._set_status("Gain changed since calibration. Current gain kept.", "warn")
                return
            self.backend.set_source_levels(raw, original)
            del self._mic_undo[raw]
            self._set_status("Previous microphone gain restored.")
            self._reload()
        except spaced_sound.BackendUnavailable as exc:
            self._set_status(str(exc), "warn")

    def _read_microphone(self):
        try:
            measurement = self._calibration
            if measurement and time.monotonic() >= self._calibration_deadline:
                raise spaced_sound.BackendUnavailable("Microphone timed out. Try again.")
            peak = (self.backend.microphone_peak(measurement) if measurement
                    else self.backend.microphone_peak())
            # Calibration has its own deadline. Zero-amplitude samples are
            # silence, while None means the stream supplied no samples.
            now = time.monotonic()
            if peak is not None:
                self._last_mic_sample = now
            elif not measurement and now - self._last_mic_sample >= 5:
                raise spaced_sound.BackendUnavailable(
                    "No microphone data for 5 seconds. Check the device and restart the meter.")
        except (OSError, spaced_sound.BackendUnavailable) as exc:
            self._mic_timer = None
            self._stop_microphone()
            self._set_status(str(exc), "warn")
            return False
        if peak is not None:
            level, text = spaced_sound.microphone_reading(peak)
            if peak >= 1:
                self._clipped_sources.add(self._listening_raw)
                self._clip_reset.show()
            db = (level - 1) * 60
            held = self._mic_meter.peak_db
            if now >= self._peak_until or held is None or db >= held:
                self._mic_meter.peak_db = db if level else None
                self._peak_until = now + 1
            self._mic_meter.set_levels((level,))
            self._mic_readout.set_text(text)
            if measurement:
                if not measurement.remaining:
                    self._mic_timer = None
                    self._finish_calibration(measurement)
                    return False
                seconds = (measurement.remaining - 1) // spaced_sound.MIC_RATE + 1
                self._set_status(f"Talk normally · {seconds} s left · Press Stop to cancel.")
        return True

    def _stop_microphone(self, *_args):
        if not self._listening_raw:
            return
        self._undo_button.set_sensitive(self._listening_raw in self._mic_undo)
        self._listening_raw = None
        if self._calibration:
            self._calibration = None
            self._set_status("Calibration cancelled. Gain unchanged.")
        self._calibrate_button.set_sensitive(True)
        if self._mic_timer is not None:
            GLib.source_remove(self._mic_timer)
            self._mic_timer = None
        self.backend.close_microphone()
        self._mic_button.set_label("Show my microphone level")
        self._mic_meter.peak_db = None
        self._mic_meter.set_levels(())
        self._mic_readout.set_text("")

    # ----- actions ---------------------------------------------------------
    def _use_device(self, _btn, raw, is_input):
        # Issue #467: the switch must report its result in the window.
        name = raw
        try:
            for d in self._devices():
                if d.raw == raw:
                    name = d.friendly
                    break
        except Exception:
            pass
        try:
            if is_input:
                self.backend.set_default_input(raw)
            else:
                self.backend.set_default_output(raw)
        except Exception as exc:
            self._set_status("Could not switch to %s: %s" % (name, exc),
                             "warn")
            return
        text = "Now recording from the %s." if is_input else "Sound now goes to the %s."
        self._set_status(text % name, "ok")
        self._reload()

    # ----- issue #480: the dead controls of the big card and Advanced ------
    @_reports_failure
    def _set_port(self, _combo, raw):
        # The connector combo switches the plugged connector (set-sink-port).
        d = next((x for x in self._devices() if x.raw == raw), None)
        if d is None or not d.ports:
            return  # the device vanished between build and click (#480)
        idx = _combo.get_active()
        if idx is None or idx < 0 or idx >= len(d.ports):
            return
        port = d.ports[idx]
        if port.raw and port.raw == d.active_port:
            return
        try:
            self.backend.set_port(raw, port.raw)
        except Exception as exc:
            self._set_status("Could not switch to %s: %s" % (port.name, exc),
                             "warn")
            return
        self._set_status("Sound now goes through %s." % port.name, "ok")
        # Deferred so GTK never touches the combo after the rebuild removes it.
        GLib.idle_add(self._reload)

    def _set_profile(self, _combo, raw):
        # The Advanced combo switches the sound card's profile.
        try:
            profiles = self.backend.profiles(raw)
        except Exception as exc:
            self._set_status("Could not read the card profiles: %s" % exc,
                             "warn")
            return
        idx = _combo.get_active()
        if not profiles or idx is None or idx < 0 or idx >= len(profiles):
            return
        name, desc, active = profiles[idx]
        if active:
            return
        try:
            self.backend.set_profile(raw, name)
        except Exception as exc:
            self._set_status("Could not switch profile: %s" % exc, "warn")
            return
        self._set_status("Profile switched to %s." % (desc or name), "ok")
        GLib.idle_add(self._reload)

    @_reports_failure
    def _device_settings(self, _btn, raw):
        # The "Device settings" button was dead (issue #480); it opens the
        # device's real settings: its connector and its card profiles.
        d = next((x for x in self._devices() if x.raw == raw), None)
        if d is None:
            self._set_status("That device is no longer connected.", "warn")
            return
        dlg = Gtk.Dialog(title="Device settings", transient_for=self.win,
                         modal=True)
        dlg.add_button("Close", Gtk.ResponseType.CLOSE)
        dlg.set_default_response(Gtk.ResponseType.CLOSE)
        box = dlg.get_content_area()
        box.set_spacing(8)
        box.set_margin_start(12)
        box.set_margin_end(12)
        box.set_margin_top(12)
        box.set_margin_bottom(12)
        box.pack_start(_lbl(d.friendly, "dev-name-sm"), False, False, 0)
        if d.detail:
            box.pack_start(_lbl(d.detail, "detail"), False, False, 0)
        port_combo = None
        if d.ports:
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            row.pack_start(_lbl("Connector:", "detail"), False, False, 0)
            port_combo = Gtk.ComboBoxText()
            for port in d.ports:
                port_combo.append_text(
                    port.name + (" (nothing plugged in)"
                                 if not port.available else ""))
            port_combo.set_active(next(
                (i for i, p in enumerate(d.ports)
                 if p.raw and p.raw == d.active_port), 0))
            row.pack_start(port_combo, True, True, 0)
            box.pack_start(row, False, False, 0)
        profile_combo = None
        try:
            profiles = self.backend.profiles(raw)
        except Exception:
            profiles = []
        if profiles:
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            row.pack_start(_lbl("Profile:", "detail"), False, False, 0)
            profile_combo = Gtk.ComboBoxText()
            for _name, desc, _active in profiles:
                profile_combo.append_text(desc or _name)
            profile_combo.set_active(next(
                (i for i, p in enumerate(profiles) if p[2]), 0))
            row.pack_start(profile_combo, True, True, 0)
            box.pack_start(row, False, False, 0)
        apply_btn = Gtk.Button(label="Apply")
        apply_btn.get_style_context().add_class("primary")
        apply_btn.connect("clicked", self._device_settings_apply,
                          raw, d, port_combo, profile_combo)
        box.pack_start(apply_btn, False, False, 0)
        dlg.show_all()
        dlg.run()
        dlg.destroy()

    def _device_settings_apply(self, _btn, raw, d, port_combo, profile_combo):
        # Split from the dialog so the tests can drive it without a display.
        changed = False
        if port_combo is not None:
            idx = port_combo.get_active()
            if idx is not None and 0 <= idx < len(d.ports):
                port = d.ports[idx]
                if not (port.raw and port.raw == d.active_port):
                    try:
                        self.backend.set_port(raw, port.raw)
                        changed = True
                    except Exception as exc:
                        self._set_status(
                            "Could not switch connector: %s" % exc, "warn")
                        return
        profiles = []
        if profile_combo is not None:
            try:
                profiles = self.backend.profiles(raw)
            except Exception as exc:
                self._set_status("Could not read the card profiles: %s" % exc,
                                 "warn")
                return
            idx = profile_combo.get_active()
            if profiles and idx is not None and 0 <= idx < len(profiles):
                name, _desc, active = profiles[idx]
                if not active:
                    try:
                        self.backend.set_profile(raw, name)
                        changed = True
                    except Exception as exc:
                        self._set_status(
                            "Could not switch profile: %s" % exc, "warn")
                        return
        if changed:
            self._set_status("Device settings updated.", "ok")
            self._reload()

    @_reports_failure
    def _move_stream(self, _btn, stream):
        # The "Move to…" button was dead (issue #480); it picks another
        # device and moves the stream there.
        targets = (self._inputs() if stream.get("kind") == "recording"
                   else self._outputs())
        # Not the device it already plays on (issue #572).
        targets = [d for d in targets if stream.get("route") not in (d.friendly, d.raw)]
        if not targets:
            self._set_status("There is no other device to move the sound "
                             "to.", "warn")
            return
        dlg = Gtk.Dialog(title="Move to…", transient_for=self.win,
                         modal=True)
        dlg.add_button("Cancel", Gtk.ResponseType.CANCEL)
        dlg.set_default_response(Gtk.ResponseType.CANCEL)
        box = dlg.get_content_area()
        box.set_spacing(8)
        box.set_margin_start(12)
        box.set_margin_end(12)
        box.set_margin_top(12)
        box.set_margin_bottom(12)
        box.pack_start(_lbl("Move “%s” to:" % stream.get("name", "this sound"),
                            "dev-name-sm"), False, False, 0)
        combo = Gtk.ComboBoxText()
        for d in targets:
            combo.append_text(d.friendly)
        combo.set_active(0)
        box.pack_start(combo, False, False, 0)
        move_btn = Gtk.Button(label="Move")
        move_btn.get_style_context().add_class("primary")
        move_btn.connect("clicked", self._move_stream_apply, stream,
                         combo, targets)
        box.pack_start(move_btn, False, False, 0)
        dlg.show_all()
        dlg.run()
        dlg.destroy()

    def _move_stream_apply(self, _btn, stream, combo, targets):
        # Split from the dialog so the tests can drive it without a display.
        idx = combo.get_active()
        if idx is None or idx < 0 or idx >= len(targets):
            return
        target = targets[idx]
        stream_id = stream.get("id") or stream.get("index")
        if not stream_id:
            self._set_status("This sound cannot be moved: the server gave "
                             "it no stream id.", "warn")
            return
        kind = stream.get("kind", "playing")
        try:
            self.backend.move_stream(kind, stream_id, target.raw)
        except Exception as exc:
            self._set_status("Could not move the sound: %s" % exc, "warn")
            return
        self._set_status("Moved %s to %s." % (stream.get("name", "the sound"),
                                              target.friendly), "ok")
        self._reload()

    # ----- the two buttons issue #467 reported dead -------------------------
    def _show_about(self, _btn=None):
        dlg = self._build_about_dialog(parent=self.win)
        dlg.run()
        dlg.destroy()

    def _build_about_dialog(self, parent=None):
        info = _about_details()
        dlg = Gtk.AboutDialog(transient_for=parent)
        dlg.set_program_name(info["name"])
        dlg.set_version(info["version"])
        dlg.set_license(info["license"])
        dlg.set_website(info["website"])
        # Issue #480: the dialog showed no logo; it carries the app icon.
        dlg.set_logo_icon_name("spaced-sound-manager")
        dlg.set_comments("Choose your speakers and microphones, set levels, "
                         "and fix sound that stopped working.")
        return dlg

    def _open_old_sound_preferences(self, _btn=None):
        for exe in OLD_SOUND_APPS:
            path = self._which(exe)
            if path:
                self._spawn([path])
                self._set_status("Opened the old Sound Preferences", "ok")
                return
        self._set_status("The old Sound Preferences app is not installed "
                         "on this system.", "warn")

    def _toggle_mute(self, _btn, raw):
        try:
            d = next((x for x in self._devices() if x.raw == raw), None)
            if d is None:
                self._set_status("Sound device is no longer available.", "warn")
                return
            self.backend.set_mute(raw, not d.muted)
        except spaced_sound.BackendUnavailable as exc:
            self._set_status("Could not change mute: %s" % exc, "warn")
            return
        self._reload()

    def _set_volume(self, scale, raw):
        # Issue #492: the slider was dead, so the keyboard volume keys —
        # which act on the current default sink — were the only way to
        # change the volume. The slider writes the sink volume now, and
        # resolves its target when the slider moves so it follows a
        # default-sink switch made while this window was open (that never
        # rebuilt the page), exactly like the keyboard keys do.
        percent = int(round(scale.get_value()))
        target = raw
        try:
            devices = self._devices()
            is_input = raw.startswith("alsa_input.")
            for d in devices:
                if d.raw == raw:
                    is_input = d.is_input
                    break
            for d in devices:
                if d.is_default and d.is_input == is_input:
                    target = d.raw
                    break
        except Exception:
            pass  # no device list: the card's own device is the target
        try:
            self.backend.set_volume(target, percent)
        except Exception as exc:
            self._set_status("Could not set the volume: %s" % exc, "warn")
            return
        # Keep the percent pill honest while the slider is being dragged
        # (issue #492): the debounced event refresh would only catch up
        # after the drag ends.
        pill = getattr(self, "_volume_pills", {}).get(raw)
        if pill is not None:
            pill.set_text("%d%%" % percent)

    def _set_stream_volume(self, scale, stream):
        # Issue #492: the per-app (sink-input/source-output) sliders were
        # dead. Each one writes its own stream's volume through the backend.
        percent = int(round(scale.get_value()))
        stream_id = stream.get("id") or stream.get("index")
        if not stream_id:
            self._set_status("This sound has no stream id; only the app "
                             "itself can set its volume.", "warn")
            return
        try:
            self.backend.set_stream_volume(stream.get("kind", "playing"),
                                           stream_id, percent)
        except Exception as exc:
            self._set_status("Could not set the volume: %s" % exc, "warn")

    # ----- issue #492: tracking volume changed outside the app -------------
    def _on_slider_press(self, _w, _e):
        # Mark an active drag: the server events the slider's own writes
        # cause must not rebuild the page under the pointer.
        self._dragging = True
        return False

    def _on_slider_release(self, _w, _e):
        self._dragging = False
        if self._refresh_pending:
            self._refresh_pending = False
            self._schedule_refresh()
        return False

    def _start_event_tracking(self):
        # Issue #492: volume changed outside the app (keyboard volume keys,
        # the panel applet, pactl, another mixer) never moved the app's
        # slider or meter. Watch the sound server's events and refresh the
        # pages from them, so the app tracks the real volume — including
        # default-sink switches between the speakers and a USB DAC.
        try:
            stream = self.backend.subscribe_events()
        except Exception:
            stream = None
        if stream is None:
            return
        self._event_stream = stream
        self._event_watch = GLib.io_add_watch(
            stream, GLib.PRIORITY_DEFAULT,
            GLib.IO_IN | GLib.IO_ERR | GLib.IO_HUP, self._on_server_event)

    def _on_server_event(self, stream, cond):
        if cond & (GLib.IO_ERR | GLib.IO_HUP):
            self._stop_event_tracking()
            return False
        try:
            data = os.read(stream.fileno(), 4096)
        except OSError:
            self._stop_event_tracking()
            return False
        if not data:
            self._stop_event_tracking()
            return False
        if self._events_mean_sound_changed(data):
            self._schedule_refresh()
        return True

    def _events_mean_sound_changed(self, data):
        # "pactl subscribe" reports every server object, and the app's own
        # pactl queries raise "client" events too. Reacting to those would
        # make every reload chase its own tail, so only sink, source,
        # sink-input, source-output and server events count: they are the
        # sound state the app paints that changed (issue #492).
        text = data.decode("utf-8", "replace")
        if self._event_carry:
            text = self._event_carry + text
        lines = text.split("\n")
        self._event_carry = lines.pop()  # keep a split trailing line
        for line in lines:
            line = line.strip()
            if not line or " on client " in line:
                continue
            if line.startswith("Event "):
                return True
        return False

    def _schedule_refresh(self):
        # Coalesce the burst of events one change produces into one refresh.
        if self._dragging:
            self._refresh_pending = True
            return
        if self._refresh_id is None:
            self._refresh_id = GLib.timeout_add(120, self._event_refresh)

    def _event_refresh(self):
        self._refresh_id = None
        self._reload()
        return False

    def _stop_event_tracking(self):
        if self._event_watch is not None:
            GLib.source_remove(self._event_watch)
            self._event_watch = None
        self._event_stream = None
        self._event_carry = ""
        if self._refresh_id is not None:
            GLib.source_remove(self._refresh_id)
            self._refresh_id = None
        try:
            self.backend.close_events()
        except Exception:
            pass

    def _test_sound(self, _btn, raw):
        # DESIGN.md §5.1: only ever plays on a click, never in --fake/--preview.
        if isinstance(self.backend, spaced_sound.FakeBackend) or self.preview:
            return  # renders and tests never play sound
        self._play_test_sound(raw)

    @_reports_failure
    def _play_test_sound(self, raw):
        # Issue #480: play on the sink itself — a ".monitor" source is a
        # capture, so the old command played nowhere — never block the UI,
        # and report the result in the status line.
        d = next((x for x in self._devices() if x.raw == raw), None)
        name = d.friendly if d else raw
        paplay = self._which("paplay")
        if paplay is None:
            self._set_status("No sound player is installed; the test sound "
                             "cannot play.", "warn")
            return
        if not os.path.exists(TEST_SOUND):
            self._set_status("The test sound file is missing.", "warn")
            return
        try:
            self._spawn([paplay, "--device=%s" % raw, TEST_SOUND])
        except OSError as exc:
            self._set_status("Could not play the test sound: %s" % exc, "warn")
            return
        self._set_status("Playing the test sound on %s." % name, "ok")

    def _reload(self):
        # Rebuild the pages from the backend without leaking the old widgets.
        self._volume_pills = {}  # the rebuild repopulates it (issue #492)
        for name in list(PAGES):
            child = self.stack.get_child_by_name(name)
            if child is not None:
                self.stack.remove(child)
        self._add_pages()
        self.stack.show_all()
        self.stack.set_visible_child_name(self.current_page)
        self._set_active_tab(self.current_page)
        return False  # GLib.idle_add runs this once; True would repeat it forever (#508)

    # ----- the microphone meter stops while hidden ---------------------------
    def _on_state(self, _w, event):
        # Stop listening while the window is minimized or hidden.
        new = event.new_window_state
        hidden = bool(new & Gdk.WindowState.ICONIFIED) or bool(
            new & Gdk.WindowState.WITHDRAWN)
        self._visible = not hidden
        if hidden:
            self._stop_microphone()
        return False

    def _insensitive(self, w):
        if isinstance(w, (Gtk.Button, Gtk.Scale, Gtk.ComboBoxText,
                          Gtk.CheckButton)):
            w.set_sensitive(False)
        if isinstance(w, Gtk.Container):
            for c in w.get_children():
                self._insensitive(c)

    def run(self):
        self.win.show_all()
        self._start_event_tracking()  # issue #492: follow the real volume
        Gtk.main()


# ------------------------------------------------------------------ capture
def _capture(app, page, out):
    app.win.show_all()
    app.stack.set_visible_child_name(page)
    app._set_active_tab(page)
    GLib.timeout_add(300, Gtk.main_quit)
    Gtk.main()
    gdk_window = app.win.get_window()
    if gdk_window is None:
        print("FAIL: no gdk window", file=sys.stderr)
        return 1
    w, h = app.win.get_size()
    pixbuf = Gdk.pixbuf_get_from_window(gdk_window, 0, 0, w, h)
    if pixbuf is None:
        print("FAIL: no pixbuf", file=sys.stderr)
        return 1
    ok, data = pixbuf.save_to_bufferv("png", [])
    if not ok:
        print("FAIL: save failed", file=sys.stderr)
        return 1
    with open(out, "wb") as fh:
        fh.write(data)
    print("wrote %s (%dx%d)" % (out, w, h))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--fake", action="store_true",
                    help="use the deterministic bigboy data (never real)")
    ap.add_argument("--preview", action="store_true",
                    help="read-only: every control is insensitive")
    ap.add_argument("--palette", choices=["dark", "light"],
                    help="default: follow the desktop theme")
    ap.add_argument("--capture", choices=PAGES)
    ap.add_argument("--out")
    ap.add_argument("--first-paint", action="store_true",
                    help="print milliseconds to first map and exit (test)")
    ap.add_argument("--page", choices=PAGES, default="output")
    args = ap.parse_args(argv)

    pal = resolve_palette(args.palette)
    provider = Gtk.CssProvider()
    provider.load_from_data(css(pal).encode())
    Gtk.StyleContext.add_provider_for_screen(
        Gdk.Screen.get_default(), provider, Gtk.STYLE_PROVIDER_PRIORITY_USER)

    if args.fake:
        backend = spaced_sound.make_backend(fake=True)
    else:
        # A missing pactl must not keep the window shut: the pages say so (#538).
        backend = spaced_sound.PactlBackend(runner=spaced_sound.PactlBackend._pactl)
    settings = None if args.fake or args.preview or args.capture else _sound_settings()
    app = SoundManager(backend, pal, preview=args.preview, sound_settings=settings)

    if args.palette is None:
        def follow_theme(*_):
            new = resolve_palette(None)
            if new != app.pal:
                provider.load_from_data(css(new).encode())
                app.set_palette(new)
            return False
        Gtk.Settings.get_default().connect(
            "notify::gtk-theme-name", lambda *_: GLib.idle_add(follow_theme))

    if args.first_paint:
        t0 = time.monotonic()

        def _on_map(_w, _e):
            ms = (time.monotonic() - t0) * 1000.0
            print("FIRST_PAINT_MS=%.1f page=%s" % (ms, args.page))
            app.stack.set_visible_child_name(args.page)
            app._set_active_tab(args.page)
            GLib.idle_add(Gtk.main_quit)
            return False

        app.win.connect("map-event", _on_map)
        app.win.show_all()
        GLib.timeout_add(4000, Gtk.main_quit)  # safety
        Gtk.main()
        return 0

    if args.capture:
        return _capture(app, args.capture, args.out)

    app.run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
