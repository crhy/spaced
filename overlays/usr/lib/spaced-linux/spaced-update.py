#!/usr/bin/python3
import json
import os
import re
import shutil
import subprocess
import threading
import time
import urllib.request

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GLib, Gio, GObject, Gtk, Pango


GITHUB_API = "https://api.github.com/repos/crhy/spaced/releases/latest"
# Spaced Update's own release, published from this repository's APT package.
# It is independent of the distribution version kept in the VERSION file.
APP_VERSION = "0.2.3"
HELPER = "/usr/lib/spaced-linux/spaced-update-helper"
REFRESH_HELPER = "/usr/lib/spaced-linux/spaced-update-refresh"
ELOGIND_REBOOT_NOTICE = (
    "Restart required after elogind updates: If an update includes elogind "
    "(the login/session service), save your work and restart the computer after "
    "the update finishes to activate the new service. If apps lose network or "
    "audio, or session controls stop working after an update, restart the computer. "
    "If the desktop Restart button does not work, reboot from a terminal. "
    "Always wait until package installation has stopped before restarting."
)
# The login/session service is published as one coordinated set (issue #419),
# so an update carrying any member replaces it and drops the running session.
APT_RE = re.compile(
    r"^(\S+?)/\S+\s+(\S+)\s+(\S+)\s+\[upgradable from:\s+(.+)\]$"
)

APP_CSS = b"""
.spaced-page {
    padding: 18px;
}

.spaced-card {
    background-color: alpha(@theme_fg_color, 0.045);
    border: 1px solid alpha(@theme_fg_color, 0.14);
    border-radius: 10px;
    padding: 16px;
}

.spaced-status-icon {
    background-color: alpha(@theme_selected_bg_color, 0.16);
    border-radius: 24px;
    padding: 10px;
}

.spaced-title {
    font-size: 18px;
    font-weight: bold;
}

/* These labels sit on the window background, so @theme_fg_color is the
   colour they need; dim with opacity instead of an alpha colour so the
   dimming stays correct on the card and log surfaces they also land on. */
.spaced-subtitle,
.spaced-muted {
    color: @theme_fg_color;
    opacity: 0.75;
}

.spaced-count {
    background-color: alpha(@theme_selected_bg_color, 0.16);
    border-radius: 12px;
    padding: 3px 10px;
    font-weight: bold;
}

.spaced-update-list {
    background-color: @theme_base_color;
}

.spaced-update-list row {
    border-bottom: 1px solid alpha(@theme_fg_color, 0.10);
    padding: 8px 10px;
}

.spaced-update-list row:last-child {
    border-bottom-width: 0;
}

.spaced-kind {
    color: @theme_selected_bg_color;
    font-size: 10px;
    font-weight: bold;
}

.spaced-primary-action {
    background-color: @theme_selected_bg_color;
    color: @theme_selected_fg_color;
    border-color: shade(@theme_selected_bg_color, 0.82);
    font-weight: bold;
}

.spaced-primary-action:hover {
    background-color: shade(@theme_selected_bg_color, 1.10);
}

.spaced-primary-action:disabled {
    background-color: alpha(@theme_fg_color, 0.08);
    color: alpha(@theme_fg_color, 0.52);
    border-color: alpha(@theme_fg_color, 0.18);
}

.spaced-action {
    min-height: 30px;
    padding: 3px 12px;
    border-radius: 4px;
}

/* Buttons should follow the flattened Spaced appearance instead of the stock
   square toolbar boxes, on every host theme (issue #11). */
.spaced-page button {
    border-radius: 4px;
    border: 1px solid alpha(@theme_fg_color, 0.55);
}

.spaced-page button:hover {
    border-color: alpha(@theme_fg_color, 0.85);
}

.spaced-page button:disabled {
    border-color: alpha(@theme_fg_color, 0.18);
}

/* The header bar paints its own surface, so its labels have to follow the
   bar's text colour. The theme's window-chrome rule (.titlebar) hands the
   bar @theme_bg_color - its own background colour - which turns the subtitle
   set through set_subtitle() into invisible text; pin the bar's foreground
   to the colour the theme declares for the bar and dim the subtitle with
   opacity rather than an explicit alpha colour. */
headerbar {
    color: @theme_fg_color;
}

headerbar .subtitle {
    opacity: 0.75;
}

headerbar button {
    background-image: none;
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: 6px;
    box-shadow: none;
}

headerbar button:hover,
headerbar button:focus {
    background-color: alpha(@theme_fg_color, 0.08);
    border-color: alpha(@theme_fg_color, 0.20);
}

.spaced-progress {
    min-height: 12px;
}

.spaced-progress trough,
.spaced-progress progress {
    min-height: 12px;
    border-radius: 6px;
}

.spaced-step-done {
    color: @theme_selected_bg_color;
}

.spaced-step-active {
    font-weight: bold;
}

.spaced-log {
    background-color: shade(@theme_base_color, 0.86);
    color: @theme_text_color;
    font-family: monospace;
    padding: 10px;
}

expander > title {
    padding: 8px 0;
}
"""


INSTALL_STEP_TITLES = (
    "Prepare and verify",
    "Update system packages",
    "Update Flatpak applications",
    "Finish and clean up",
)
# Where each step starts on the bar. The helper's own steps (download at 20 %) are
# mapped into 10 to 88, and the user's Flatpaks follow at 88.
INSTALL_STEP_STARTS = (0, 26, 88, 94)

# issue #449 item 2: the progress page reuses these titles when an update is
# undone, so the step list always matches what is actually running.
UNDO_STEP_TITLES = (
    "Checking the restore point",
    "Restoring the system",
    "Update undone",
)
UNDO_STEP_STARTS = (0, 27, 95)
# APT counts every phase from 0 to 100; it gets the part of the helper's bar
# from the current step to the next one.
APT_PHASE_END = {20: 35, 35: 50, 45: 50}


def version_key(version):
    # Release lines are named month.year: 9.26 is September 2026, and because
    # the month wraps the line after 12.26 is 1.27, not 13.26. The number
    # before the dot is therefore a calendar month and never a major version.
    # Ordering the numbers as written ranks 12.26 above every 2027 release, so
    # the check would call a year-old system current and stop offering the
    # upgrade. Compare in calendar order instead: year, then month, then the
    # patch and revision components.
    numbers = [int(number) for number in re.findall(r"\d+", version or "0")[:4]]
    if len(numbers) < 2:
        return (0, 0, *numbers)
    month, year, *patch = numbers
    return (year, month, *patch)


def compare_app_versions(first, second):
    """1, 0 or -1 for a Flatpak's own version numbers, read left to right
    (version_key above is for Spaced release names only); None when the numbers
    cannot decide, as for 2.0-rc and 2.0 or for a commit id (issue #505)."""
    if first == second:
        return 0
    if not all(re.match(r"v?\d", version, re.IGNORECASE) for version in (first, second)):
        return None
    keys = [[int(number) for number in re.findall(r"\d+", version)] for version in (first, second)]
    for key in keys:
        while key and key[-1] == 0:
            key.pop()
    if keys[0] != keys[1]:
        return 1 if keys[0] > keys[1] else -1
    return 0 if re.fullmatch(r"[v\d.]*", first + second, re.IGNORECASE) else None


def inline_markup(text):
    # Escape first so user text can never open Pango tags, then re-open
    # only the inline shapes the release notes use. Link addresses stay
    # plain text in brackets because a Label has no clickable links.
    escaped = GLib.markup_escape_text(text)
    escaped = re.sub(r"\[([^\]]+)\]\(([^)\s]*)\)", r"\1 [\2]", escaped)
    escaped = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", escaped)
    escaped = re.sub(r"`([^`]*)`", r"<tt>\1</tt>", escaped)
    return escaped


def render_notes_line(line):
    text = line.strip()
    if not text:
        return ""
    heading = re.match(r"(#{1,6})\s+(.*)", text)
    if heading:
        size = "x-large" if len(heading.group(1)) <= 2 else "large"
        return (
            f'<span size="{size}" weight="bold">'
            + inline_markup(heading.group(2))
            + "</span>"
        )
    if text.startswith("- "):
        # A real bullet followed by a fixed-width space: the text hangs
        # one space in from the bullet that sticks out beside it.
        return "\u2022\u2007" + inline_markup(text[2:])
    return inline_markup(text)


def notes_to_markup(markdown):
    # Release bodies are GitHub markdown and a Gtk.Label only speaks Pango.
    # Malformed markdown must never leave the dialog empty: a Label shows
    # nothing at all for markup Pango rejects (for example bold and code
    # spans that overlap), so check it and fall back to escaped plain text.
    try:
        markup = "\n".join(render_notes_line(line) for line in markdown.splitlines())
        Pango.parse_markup(markup, -1, "\0")
        return markup
    except Exception:
        return GLib.markup_escape_text(markdown)


def changelog_section(version):
    # Fallback notes source: the repository changelog sits next to the
    # program's own source when run from the repository, but an installed
    # copy under /usr/lib has none, and the caller then reports that no
    # notes were published.
    try:
        with open(
            os.path.join(
                os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                "CHANGELOG.md",
            ),
            encoding="utf-8",
        ) as source:
            text = source.read()
    except OSError:
        return None
    wanted = (version or "").lstrip("vV")
    if not wanted:
        return None
    section = []
    inside = False
    for line in text.splitlines():
        if line.startswith("## "):
            if inside:
                break
            inside = line[3:].split(" - ")[0].strip().lstrip("vV") == wanted
            continue
        if inside:
            section.append(line)
    return "\n".join(section).strip() or None


def read_installed_version():
    # Inside a Flatpak the sandbox sees the runtime's /etc/os-release, so read
    # the host release marker instead.
    if os.environ.get("FLATPAK_ID"):
        try:
            # run_capture() applies the Flatpak host bridge. Passing an already
            # bridged command here would nest flatpak-spawn and return Unknown.
            output = run_capture(["cat", "/etc/os-release"], timeout=15)
            for line in output.splitlines():
                if line.startswith("VERSION_ID="):
                    return line.split("=", 1)[1].strip().strip('"')
        except (OSError, RuntimeError, subprocess.TimeoutExpired):
            pass
        return None
    try:
        with open("/etc/os-release", encoding="utf-8") as source:
            for line in source:
                if line.startswith("VERSION_ID="):
                    return line.split("=", 1)[1].strip().strip('"')
    except OSError:
        pass
    return None


SPACED_APT_SOURCE_DIR = "/etc/apt/sources.list.d"
SPACED_APT_KEYRING = "/usr/share/keyrings/spaced-archive-keyring.gpg"


def _spaced_source_candidates(sources_dir):
    """One (active, keyring_path) entry per Spaced source found.

    Scans the package-owned spaced-apt.list (one deb line per entry) and a
    deb822 spaced-apt.sources. Mirrors the root helper's spaced_source_status
    so the GUI and the helper never disagree about the source state.
    """
    candidates = []
    list_path = os.path.join(sources_dir, "spaced-apt.list")
    if os.path.isfile(list_path):
        try:
            with open(list_path, encoding="utf-8", errors="replace") as source:
                for line in source:
                    line = line.strip()
                    if not line or line.startswith("#"):
                        continue
                    # The options are everything between [ and ], spaces included.
                    match = re.match(
                        r"deb(?:-src)?\s+(?:\[([^]]*)\]\s*)?\S+\s+(\S+)", line)
                    if not match or match.group(2) != "spaced":
                        continue
                    signed = re.search(r"(?:^|\s)signed-by=([^\s,]+)", match.group(1) or "")
                    candidates.append((True, signed.group(1) if signed else ""))
        except OSError:
            pass
    sources_path = os.path.join(sources_dir, "spaced-apt.sources")
    if os.path.isfile(sources_path):
        blocks = []
        stanza = {}
        try:
            with open(sources_path, encoding="utf-8", errors="replace") as source:
                for line in source:
                    if not line.strip():
                        if stanza:
                            blocks.append(stanza)
                        stanza = {}
                        continue
                    if not line[0].isspace() and ":" in line:
                        field, _, value = line.partition(":")
                        stanza[field] = value.strip()
        except OSError:
            pass
        if stanza:
            blocks.append(stanza)
        for stanza in blocks:
            if "deb" not in stanza.get("Types", ""):
                continue
            if "spaced" not in stanza.get("Suites", ""):
                continue
            active = stanza.get("Enabled", "yes").strip().lower() not in (
                "no", "false", "without", "off", "disable", "0")  # APT's own list
            candidates.append((active, stanza.get("Signed-By", "")))
    return candidates


def spaced_source_status(sources_dir=SPACED_APT_SOURCE_DIR,
                         keyring=SPACED_APT_KEYRING):
    """Spaced APT source state: healthy, no-keyring, disabled or missing.

    crhy/spaced#468: the package source is the only channel through which a
    running system learns about a newer release. When it is missing, disabled,
    or its signing keyring is absent, an update can never advance the release
    marker — and it used to report success anyway. Pure and unprivileged:
    /etc/apt/sources.list.d is world-readable, and callers pass fixture
    directories to test every state.
    """
    candidates = _spaced_source_candidates(sources_dir)
    seen_file = any(
        os.path.isfile(os.path.join(sources_dir, name))
        for name in ("spaced-apt.list", "spaced-apt.sources")
    )
    active = [keyring_path or keyring for is_active, keyring_path in candidates
              if is_active]
    if any(os.path.isfile(path) for path in active):
        return "healthy"
    if active:
        return "no-keyring"
    if seen_file:
        return "disabled"
    return "missing"


def host(command):
    # The Flatpak build runs inside a sandbox that cannot see the host's APT,
    # Flatpak installation, or pkexec helper. Spawn them on the host through
    # flatpak-spawn so the interface behaves identically to the system app.
    if os.environ.get("FLATPAK_ID") and command:
        return ["flatpak-spawn", "--host", "--env=LC_ALL=C"] + list(command)
    return command


AUTOCHECK_SETTING = "/etc/spaced-update-autocheck"


def autocheck_is_never(path=AUTOCHECK_SETTING):
    """Whether the daily update check and its login notice are off (#666)."""
    try:
        with open(path, encoding="utf-8") as handle:
            return handle.read().strip() == "never"
    except OSError:
        return False


def run_capture(command, timeout=60, input_text=None, cancel=None):
    # Without a cancel state the wait is exactly as f620 left it: no deadline
    # on a root helper, because a user-level timeout could only orphan it.
    if cancel is None:
        result = subprocess.run(
            host(command),
            input=input_text,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
            env={**os.environ, "LC_ALL": "C"},
        )
        if result.returncode:
            detail = result.stderr.strip() or result.stdout.strip()
            raise RuntimeError(detail or f"{' '.join(command)} exited with status {result.returncode}")
        return result.stdout
    # a01 row 3: the same call, made stoppable. run_tracked() owns the child,
    # so the only difference here is that its output is returned as text.
    result = run_tracked(command, cancel=cancel, input_text=input_text)
    if result.returncode:
        detail = (result.stderr or "").strip() or (result.stdout or "").strip()
        raise RuntimeError(detail or f"{' '.join(command)} exited with status {result.returncode}")
    return result.stdout


class UpdateCancelled(RuntimeError):
    pass


# a01 row 3: one stop state per window, shared by the Cancel button and the
# step that is running. A step tracks the single child it started, so a stop is
# always a signal to a process this GUI started and never to something found by
# name (f620). The state is reset whenever a run begins.
CANCELLED_OPERATION = "Operation stopped. Nothing further was changed."


class OperationStop:
    def __init__(self):
        self.requested = False
        self.process = None

    def is_set(self):
        return self.requested

    def track(self, process):
        self.process = process

    def release(self):
        self.process = None

    def reset(self):
        self.requested = False
        self.process = None

    def stop(self):
        """Ask the running child to stop, and report what became of it."""
        self.requested = True
        process = self.process
        if process is None:
            return "idle"
        try:
            process.terminate()
        except PermissionError:
            # pkexec has execv'd the root helper by now (f620), so the signal
            # is refused: the wait continues and the helper is neither killed
            # nor orphaned.
            return "running-as-root"
        except ProcessLookupError:
            return "idle"
        return "stopped"


def cancelled_operation_error():
    """The stop a user asked for, told apart from a cancelled authentication."""
    error = UpdateCancelled(CANCELLED_OPERATION)
    error.user_stopped = True
    return error


def run_tracked(command, cancel=None, input_text=None):
    """Run one command to completion and report its whole result.

    The cleanup, undo-plan and reboot helpers are awaited rather than captured
    because their callers read the exit status. A cancel state lets the Cancel
    button stop the wait (a01 row 3); with none, the wait is unbounded and the
    helper bounds itself, exactly as f620 requires.
    """
    process = subprocess.Popen(
        host(command),
        stdin=(subprocess.PIPE if input_text is not None else None),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env={**os.environ, "LC_ALL": "C"},
    )
    if cancel is not None:
        cancel.track(process)
    if input_text is not None:
        # The plan is small and the helper reads it all before producing any
        # output, so writing and closing it up front is safe (run_cmd() does
        # the same), and it leaves the wait below free to watch for a stop.
        process.stdin.write(input_text)
        process.stdin.close()
    try:
        if cancel is None:
            stdout, stderr = process.communicate()
        else:
            while True:
                try:
                    stdout, stderr = process.communicate(timeout=0.2)
                    break
                except subprocess.TimeoutExpired:
                    if not cancel.is_set():
                        continue
                    # The stop was requested: reap the child before reporting,
                    # so a stopped helper is never left behind.
                    stdout, stderr = process.communicate()
                    break
    finally:
        if cancel is not None:
            cancel.release()
    if cancel is not None and cancel.is_set() and process.returncode != 0:
        raise cancelled_operation_error()
    return subprocess.CompletedProcess(
        process.args, process.returncode, stdout, stderr
    )


def check_status(status):
    if status == 126:
        raise UpdateCancelled("Authentication was cancelled. The update did not complete.")
    if status:
        raise RuntimeError(f"Update command exited with status {status}")


# f620: the GUI never times out a root helper. pkexec execv()s the helper as
# root, so a user-level timeout could only orphan it (and subprocess.run then
# raises PermissionError trying to kill it); every helper run is awaited, and
# the helpers' own APT options (DPkg::Lock::Timeout, Acquire timeouts and
# retries) bound the wait. The status card always shows the current stage.
SLOW_STAGE_NOTICE = (
    "Still working: a slow download server can take a few minutes. "
    "Spaced Update stops on its own if a server does not answer."
)
# a01 row 3: the backstop for a stage that goes completely silent. Flatpak
# reports no download progress between its "Updating <ref>" lines, so a large
# download is legitimately quiet for a long time; the window is generous on
# purpose and only ever stops the one child the running step started.
IDLE_STOP_SECONDS = 1800


def format_elapsed(seconds):
    """Whole seconds as m:ss, so 75 reads "1:15"."""
    seconds = int(max(0, seconds))
    return f"{seconds // 60}:{seconds % 60:02d}"


def shorten(text, limit=160):
    """One line of at most `limit` characters for a status title or notice."""
    text = " ".join(str(text).split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def stage(app, title, detail, icon="content-loading-symbolic"):
    """Announce one background step; the status card is the one source of truth.

    Workers run on their own thread, so the visible update is marshalled onto
    the GTK main loop with GLib.idle_add. The bookkeeping is plain attributes,
    safe to write from any thread; an app without the status card (a test
    double) keeps the bookkeeping and skips the visible update.
    """
    app._stage_title = title
    app._stage_detail = detail
    app._stage_icon = icon
    app._stage_started = time.monotonic()
    app._stage_slow = False
    # a01 row 3: a new step is new work, so the idle watchdog starts over.
    app._last_activity = app._stage_started
    app._stage_idle_stopped = False
    if hasattr(app, "_render_stage"):
        GLib.idle_add(_render_stage, app)


def _render_stage(app):
    app._set_status(app._stage_icon, app._stage_title, app._stage_detail)
    return False


NOTIFY_APP_NAME = "Spaced Update"
# The icon name spaced-update.desktop uses
# (overlays/usr/share/applications/spaced-update.desktop).
NOTIFY_ICON = "org.spacedlinux.SpacedUpdate"

_notification_channel_lost = False


def _note_channel_lost(app):
    global _notification_channel_lost
    if _notification_channel_lost:
        return
    _notification_channel_lost = True
    logline = getattr(app, "logline", None)
    if logline is None:
        return
    try:
        logline("Desktop notification unavailable.")
    except Exception:
        pass


def notify_desktop(app, title, body):
    """Tell the desktop when an operation ended while its window is not active.

    The call goes straight to the session bus's org.freedesktop.Notifications
    (the MATE notification daemon): Spaced Update never creates a
    Gtk.Application, and Spaced ships no notification CLI tool, so neither of
    those channels could ever fire. The 2 s timeout keeps a missing or wedged
    daemon from stalling the UI, and any failure is logged once and dropped:
    with no notification channel the in-window status stays the only report.
    One notification per operation; the callers sit on mutually exclusive
    completion paths.
    """
    is_active = getattr(app, "is_active", None)
    if is_active is None:
        return  # a bare double (tests) has no window to compare against
    try:
        if is_active():
            return  # the user is already looking at Spaced Update
    except Exception:
        pass
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        bus.call_sync(
            "org.freedesktop.Notifications",
            "/org/freedesktop/Notifications",
            "org.freedesktop.Notifications",
            "Notify",
            GLib.Variant("(susssasa{sv}i)",
                         (NOTIFY_APP_NAME, 0, NOTIFY_ICON, title, body,
                          [], {}, -1)),
            None,
            Gio.DBusCallFlags.NONE,
            2000,
            None,
        )
    except Exception:
        _note_channel_lost(app)


# crhy/spacedupdate#19: one authentication per update run, done the only way a
# GUI can actually authenticate. Instead of a sudo "session" (which cannot work
# without a TTY or NOPASSWD sudo), the GUI collects the whole plan first - which
# allow-listed sub-steps to run, in order - and authenticates exactly once by
# running a single `pkexec spaced-update-helper run-plan`, feeding the plan on
# stdin. The root helper validates every step against its allow-list before
# running any, then runs them in order and streams the usual SPACED_STEP: lines.
# There is no sudo anywhere. The read-only refresh stays a separate,
# password-free pkexec so checking never prompts (issue #277).


def build_plan(steps):
    # steps: a list of argv lists WITHOUT the helper path, e.g.
    # [["apt-install", "curl"], ["flatpak-update", "--system", "app/x/y/z"]].
    # One allow-listed sub-step per line; every token is space-free, and the
    # helper re-validates each token before running anything.
    return "".join(
        " ".join(str(token) for token in step) + "\n"
        for step in steps
        if step
    )


def plan_command():
    return ["pkexec", HELPER, "run-plan"]


def run_plan(steps, invoker):
    # invoker(command, plan_text) runs the single pkexec once and returns its
    # exit status (or captured output). Every admin operation of a run shares
    # that one pkexec; check_status() turns a cancelled dialog (126) into
    # UpdateCancelled at the caller.
    return invoker(plan_command(), build_plan(steps))


# cleanup-apply exit code meaning "package cache cleaned; autoremove
# refused for safety". Must match CLEANUP_CACHE_ONLY_STATUS in
# spaced-update-helper; it is unused by check_status() and every other
# helper/pkexec code (0, 1, 2, 75, 126).
CLEANUP_CACHE_ONLY_STATUS = 3

# The restore-point failure status of the root helper (issue #449 item 1).
# Must match RESTORE_POINT_STATUS in spaced-update-helper: when an upgrade
# could not take its restore point, the GUI offers "Update without a restore
# point" instead of reporting a plain failure. Nothing was installed in that
# case, so retrying is always safe.
RESTORE_POINT_STATUS = 4
# The helper's other stops before anything was changed: the update would remove
# packages (#518), or the disk is too full (#523).
REMOVALS_STATUS = 5
NO_SPACE_STATUS = 6
# Timeshift stopped in the middle of an undo (#519).
UNDO_PARTIAL_STATUS = 7

# issue #449 item 2: the root helper's undo-plan exit code meaning "there is
# no Spaced update snapshot to undo". Must match UNDO_NO_SNAPSHOT_STATUS in
# spaced-update-helper; it is not a failure, so the GUI says so instead of
# reporting an error.
UNDO_NO_SNAPSHOT_STATUS = 3


def parse_undo_plan(output):
    """Parse the helper's `undo-plan` output into a dict, or None.

    Recognised keys: UNDO_SNAPSHOT (name), UNDO_DATE (date and time),
    UNDO_PACKAGES (package count), UNDO_COMMENT (the snapshot comment).
    None means "nothing to undo"; unknown lines are ignored.
    """
    plan = {}
    for line in (output or "").splitlines():
        key, _, value = line.partition(" ")
        value = value.strip()
        if key == "UNDO_SNAPSHOT":
            plan["name"] = value
        elif key == "UNDO_DATE":
            parts = value.split()
            plan["date"] = parts[0] if parts else ""
            plan["time"] = " ".join(parts[1:]) if len(parts) > 1 else ""
        elif key == "UNDO_PACKAGES":
            try:
                plan["packages"] = int(value)
            except ValueError:
                pass
        elif key == "UNDO_COMMENT":
            plan["comment"] = value
        elif key == "UNDO_HOME":
            plan["home"] = value
    return plan or None


def undo_confirm_text(plan):
    """Plain-words confirmation text for the undo dialog, naming what will be
    undone (the update of <date>, <n> packages) and what is kept (home folders
    are never touched). No GTK needed, so tests can check the wording."""
    count = plan.get("packages")
    if count is None:
        package_text = "the packages of that update"
    elif count == 1:
        package_text = "1 package"
    else:
        package_text = f"{count} packages"
    date = plan.get("date") or "that date"
    text = (
        f"This restores the system to the restore point taken before the "
        f"update of {date}, undoing {package_text}."
    )
    # A restore point holds home folders only if the user told Timeshift so (#520).
    if plan.get("home") == "yes":
        kept = ("WARNING: Timeshift is set to include home folders, so your personal files "
                "go back to that date too. Newer files in them are deleted. Copy them to "
                "another disk first.")
    elif plan.get("home") == "no":
        kept = "Your home folders are not touched: this restore point does not contain them."
    else:
        kept = ("Your home folders are not touched, unless you chose in Timeshift to "
                "include them.")
    # Timeshift ends the restore of a running system with `reboot -f` (#506).
    restart = ("The computer restarts by itself when the undo is finished, without asking "
               "again. Save your work and close your programs first.")
    return text, f"{kept}\n\n{restart}"


def cleanup_apply_outcome(returncode):
    """Classify a cleanup-apply exit status without needing a display.

    Returns "done" for 0, "cache-only" for CLEANUP_CACHE_ONLY_STATUS, and
    "failed" for anything else. check_status() still owns 126
    (authentication cancelled).
    """
    if returncode == 0:
        return "done"
    if returncode == CLEANUP_CACHE_ONLY_STATUS:
        return "cache-only"
    return "failed"


def parse_apt_status(line):
    """Turn one APT Status-Fd line into (percent, human text) or None.

    dlstatus lines carry a progress id, a percent and a fetch message; pmstatus
    lines carry a package id, a percent and an action message whose trailing
    "(arch)" bracket is noise for readers. Anything else is not progress.
    """
    match = re.match(r"(dlstatus|pmstatus):([^:]*):([-+]?\d+(?:\.\d+)?):(.*)", line)
    if not match:
        return None
    kind, _, percent, message = match.groups()
    percent = max(0.0, min(100.0, float(percent)))
    if kind == "dlstatus":
        count = re.match(r"Retrieving (?:file|Package) (\d+) of (\d+)", message)
        if count:
            text = f"Downloading {count.group(1)} of {count.group(2)}"
        else:
            text = message
    else:
        text = re.sub(r"\s*\((?:[a-zA-Z0-9_.+-]+)\)\s*$", "", message).strip()
    return (percent, text)


def held_packages():
    try:
        return set(run_capture(["apt-mark", "showhold"]).split())
    except (OSError, RuntimeError, subprocess.TimeoutExpired):
        return set()


def enumerate_apt():
    output = run_capture(["apt", "list", "--upgradable"])
    held = held_packages() if output.strip() else set()
    items = []
    for line in output.splitlines():
        match = APT_RE.match(line.strip())
        if match:
            package = match.group(1)
            if match.group(3) != "all" and ":" not in package:
                package += ":" + match.group(3)
            items.append(
                {
                    "kind": "apt",
                    "name": match.group(1),
                    "package": package,
                    "cur": match.group(4),
                    "new": match.group(2),
                    "held": match.group(1) in held or package in held,
                }
            )
    return sorted(items, key=lambda item: item["name"].casefold())


def flatpak_available():
    if not shutil.which("flatpak"):
        if not os.environ.get("FLATPAK_ID"):
            return False
        probe = subprocess.run(
            host(["sh", "-c", "command -v flatpak"]),
            capture_output=True,
            text=True,
            timeout=15,
        )
        if probe.returncode:
            return False
    return True


def flatpak_scope(scope):
    if scope in ("user", "system"):
        return f"--{scope}"
    # Flatpak lists an installation from installations.d as "system (NAME)" (#522).
    extra = re.fullmatch(r"system \((.+)\)", scope)
    if extra:
        scope = extra.group(1)
    if not re.fullmatch(r"[a-zA-Z0-9._-]+", scope):
        raise ValueError(f"Invalid Flatpak installation: {scope}")
    return f"--installation={scope}"


def remote_versions(scope, remote):
    """Ask one remote which version it carries for each application.

    The remote is listed without Flatpak's own update filter on purpose: that
    filter compares an installed ref only against the remote recorded as its
    origin, so an application installed from a per-app remote is never reported
    by the shared remote that carries the newer build (crhy/spacedupdate#16).
    """
    output = run_capture(
        [
            "flatpak",
            "remote-ls",
            remote,
            flatpak_scope(scope),
            "--columns=application,branch,version",
        ],
        timeout=90,
    )
    versions = {}
    for line in output.splitlines():
        parts = line.split("\t")
        if len(parts) < 2:
            continue
        application, branch = parts[0].strip(), parts[1].strip()
        version = parts[2].strip() if len(parts) > 2 else ""
        if application and branch:
            versions[(application, branch)] = version
    return versions


def installed_versions(scope):
    """Read the version installed for each application and branch.

    One listing per installation rather than one per application. The display
    rows still come from enumerate_flatpak's single all-installations listing.
    """
    output = run_capture(
        [
            "flatpak",
            "list",
            "--all",
            flatpak_scope(scope),
            "--columns=application,branch,version",
        ]
    )
    versions = {}
    for line in output.splitlines():
        parts = line.split("\t")
        if len(parts) < 2:
            continue
        application, branch = parts[0].strip(), parts[1].strip()
        version = parts[2].strip() if len(parts) > 2 else ""
        if application and branch:
            versions[(application, branch)] = version
    return versions


def ref_branch(ref):
    # Installed refs read as app/<id>/<architecture>/<branch> (or runtime/...),
    # and some listings drop the leading type, so the branch is the last
    # component as long as the architecture is present.
    parts = ref.strip().split("/")
    return parts[-1] if len(parts) >= 3 else ""


def enumerate_flatpak(warnings=None, stats=None, cancel=None):
    """List Flatpak updates.

    Individual unreachable remotes are reported through ``warnings`` rather
    than aborting: a stale or offline remote must not hide the updates the
    other remotes did report. ``stats`` receives how many remotes were
    consulted and how many failed, so the caller can tell "nothing to update"
    apart from "nothing could be checked".
    """
    if stats is not None:
        stats.setdefault("remotes_total", 0)
        stats.setdefault("remotes_failed", 0)
    if not flatpak_available():
        return []
    listed = run_capture(
        ["flatpak", "list", "--all", "--columns=application,installation,ref,name,origin"]
    )
    installed = [line.split("\t", 4) for line in listed.splitlines()]
    scopes = {row[1] for row in installed if len(row) >= 3}

    def stop_if_cancelled():
        if cancel is not None and cancel.is_set():
            raise cancelled_operation_error()

    errors = []
    local_versions = {}
    newest = {}
    update_sources = {}
    for scope in scopes:
        try:
            local_versions[scope] = installed_versions(scope)
        except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as error:
            errors.append(f"{scope}: {error}")
            continue
        try:
            remote_rows = run_capture(
                ["flatpak", "remotes", flatpak_scope(scope), "--columns=name,options,url"]
            )
        except (OSError, RuntimeError, subprocess.TimeoutExpired) as error:
            errors.append(f"{scope}: {error}")
            continue
        remotes = []
        manual = set()
        optional = set()
        for line in remote_rows.splitlines():
            name, options, url = (line.split("\t", 2) + ["", ""])[:3]
            flags = {flag.strip() for flag in options.split(",")}
            if not name or "disabled" in flags:
                continue
            if url.startswith("file:"):
                manual.add(name)
                continue
            # Online no-enumerate origins can still update installed refs.
            if "no-enumerate" in flags:
                optional.add(name)
            remotes.append(name)

        responsive = []
        scope_newest = {}
        for remote in remotes:
            stop_if_cancelled()
            if stats is not None and remote not in optional:
                stats["remotes_total"] += 1
            # Installed systems otherwise keep the appstream data from when
            # the remote was added, so Spaced Update and SpacedBazaar show a
            # version older than the one being served (issues #237, #250).
            # A refresh failure must not hide the remote's updates.
            try:
                run_capture(
                    [
                        "flatpak",
                        "update",
                        "--appstream",
                        "--noninteractive",
                        flatpak_scope(scope),
                        remote,
                    ],
                    timeout=90,
                )
            except (OSError, RuntimeError, subprocess.TimeoutExpired):
                pass
            try:
                versions = remote_versions(scope, remote)
            except (OSError, RuntimeError, subprocess.TimeoutExpired) as error:
                if remote in optional:
                    continue
                errors.append(f"{scope}/{remote}: {error}")
                if stats is not None:
                    stats["remotes_failed"] += 1
                continue
            responsive.append(remote)
            for key, version in versions.items():
                best = scope_newest.get(key)
                if best is None or compare_app_versions(version, best) == 1:
                    scope_newest[key] = version
        if manual and stats is not None:
            for row in installed:
                if (len(row) == 5 and row[1] == scope and row[4] in manual
                        and not row[2].startswith("runtime/")):
                    stats.setdefault("manual_apps", []).append(row[3] or row[0])

        newest[scope] = scope_newest
        update_sources[scope] = (responsive, optional) if manual or optional else ([None], set())

    # Refs flatpak itself calls updatable. Flatpak carries no version for many
    # runtimes - Locale, Codecs and GL extension runtimes have none at all -
    # so the version comparison above can never decide them, and refusing to
    # offer what cannot be compared would leave security fixes uninstalled.
    # flatpak's own update query is commit-based, so it answers for those refs;
    # query only installations with undecided refs.
    update_refs = {}
    for scope, (sources, optional) in update_sources.items():
        undecided = any(
            compare_app_versions(
                newest.get(scope, {}).get((row[0], ref_branch(row[2])), ""),
                local_versions.get(scope, {}).get((row[0], ref_branch(row[2])), "") or "?",
            ) is None
            for row in installed
            if len(row) >= 3 and row[1] == scope and ref_branch(row[2])
        )
        if not undecided:
            continue
        # An installation-wide query would contact skipped bundle origins
        # again. Restrict it to enabled repositories in mixed installations.
        refs = set()
        for remote in sources:
            stop_if_cancelled()
            command = ["flatpak", "remote-ls", "--updates", "--all",
                       flatpak_scope(scope), "--columns=ref"]
            if remote:
                command.append(remote)
            try:
                updates = run_capture(command, timeout=90)
            except (OSError, RuntimeError, subprocess.TimeoutExpired) as error:
                if remote not in optional:
                    errors.append(f"{scope}: {error}")
                continue
            for line in updates.splitlines():
                ref = line.strip().split()[0] if line.strip() else ""
                ref = ref.removeprefix("app/").removeprefix("runtime/")
                if ref:
                    refs.add(ref)
        update_refs[scope] = refs

    if errors:
        if warnings is None:
            raise RuntimeError("; ".join(errors))
        warnings.extend(errors)

    items = []
    for parts in installed:
        if len(parts) < 3:
            continue
        app_id, scope, ref = parts[:3]
        branch = ref_branch(ref)
        if not branch:
            continue
        current = local_versions.get(scope, {}).get((app_id, branch), "")
        wanted = newest.get(scope, {}).get((app_id, branch), "")
        # Offer the update when a remote of that installation carries the same
        # application and branch with a strictly newer version; an equal or
        # older build is never an update (crhy/spacedupdate#16). A ref whose
        # version is unknown on either side, or not decided by its numbers, is
        # offered when flatpak itself lists the ref as updatable.
        newer = compare_app_versions(wanted, current or "?")
        if newer is not None:
            if newer != 1:
                continue
        elif ref.removeprefix("app/").removeprefix("runtime/") not in update_refs.get(scope, set()):
            continue
        items.append(
            {
                "kind": "flatpak",
                "name": app_id,
                "ref": ref,
                "scope": scope,
                "display": parts[3] if len(parts) > 3 and parts[3] else app_id,
            }
        )
    return sorted(items, key=lambda item: item["display"].casefold())


def add_style(widget, *classes):
    context = widget.get_style_context()
    for css_class in classes:
        context.add_class(css_class)
    return widget


def make_label(text="", css_class=None, wrap=False):
    label = Gtk.Label(label=text, xalign=0)
    label.set_line_wrap(wrap)
    label.set_selectable(False)
    if css_class:
        add_style(label, css_class)
    return label


def make_scroller(child, min_height=0):
    scroller = Gtk.ScrolledWindow()
    scroller.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
    scroller.set_overlay_scrolling(False)
    scroller.set_hexpand(True)
    scroller.set_vexpand(True)
    if min_height:
        scroller.set_min_content_height(min_height)
    scroller.add(child)
    return scroller


def set_cleanup_details(dialog, details):
    """Keep the action buttons reachable even for large removal plans (#596)."""
    width, height = workarea_size() or (800, 600)
    label = Gtk.Label(label=details, xalign=0, yalign=0)
    label.set_selectable(True)
    scroll = make_scroller(label)
    scroll.set_min_content_width(min(440, width // 2))
    scroll.set_min_content_height(min(240, height // 3))
    dialog.set_resizable(True)
    dialog.get_message_area().pack_start(scroll, True, True, 0)


def workarea_size():
    """The monitor workarea in the logical units widget sizes use.

    GTK3 reports the workarea and widget sizes in the same logical pixels,
    so this needs no scale arithmetic and stays correct at scale 1 and 2
    (issue #494). Returns None when no monitor geometry is available.
    """
    display = Gdk.Display.get_default()
    if display is None:
        return None
    monitor = display.get_primary_monitor() or display.get_monitor(0)
    if monitor is None:
        return None
    workarea = monitor.get_workarea()
    if workarea.width <= 0 or workarea.height <= 0:
        return None
    return workarea.width, workarea.height


def make_reboot_notice():
    # Separate from transient status and collapsed logs, including on failure.
    notice = make_label(ELOGIND_REBOOT_NOTICE, "spaced-card", wrap=True)
    notice.set_max_width_chars(80)
    notice.set_selectable(True)
    return notice


class UpdateRow(Gtk.ListBoxRow):
    def __init__(self, item, changed_callback):
        super().__init__()
        self.item = item
        self.check = Gtk.CheckButton()
        self.check.set_valign(Gtk.Align.CENTER)
        self.check.connect("toggled", changed_callback)

        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        if item["kind"] == "apt":
            title = item["name"]
            detail = f'{item["cur"]}  →  {item["new"]}'
            if item.get("held"):
                detail += "  ·  on hold"
            kind = "SYSTEM PACKAGE"
        else:
            title = item["display"]
            detail = f'{item["name"]} · {item["scope"]} installation'
            kind = "FLATPAK APP / RUNTIME"

        body.pack_start(make_label(kind, "spaced-kind"), False, False, 0)
        title_label = make_label(title)
        title_label.set_ellipsize(Pango.EllipsizeMode.END)
        body.pack_start(title_label, False, False, 0)
        detail_label = make_label(detail, "spaced-muted")
        detail_label.set_ellipsize(Pango.EllipsizeMode.END)
        body.pack_start(detail_label, False, False, 0)

        row = Gtk.Box(spacing=10)
        row.pack_start(self.check, False, False, 0)
        row.pack_start(body, True, True, 0)
        self.add(row)
        # A held package makes the whole selection fail (issue #514).
        self.held = bool(item.get("held"))
        if self.held:
            row.set_sensitive(False)
            self.set_tooltip_text(
                f"On hold. To release it: sudo apt-mark unhold {item['name']}")

    def get_active(self):
        return self.check.get_active()

    def set_active(self, active):
        self.check.set_active(active and not self.held)


class StepRow(Gtk.Box):
    def __init__(self, title):
        super().__init__(spacing=10)
        self.state = "pending"
        self.icon = Gtk.Image.new_from_icon_name(
            "radio-symbolic", Gtk.IconSize.BUTTON
        )
        self.title = make_label(title, "spaced-muted")
        self.pack_start(self.icon, False, False, 0)
        self.pack_start(self.title, True, True, 0)

    def set_state(self, state):
        self.state = state
        context = self.title.get_style_context()
        context.remove_class("spaced-step-done")
        context.remove_class("spaced-step-active")
        context.remove_class("error")
        if state == "done":
            self.icon.set_from_icon_name("emblem-ok-symbolic", Gtk.IconSize.BUTTON)
            context.add_class("spaced-step-done")
        elif state == "active":
            self.icon.set_from_icon_name("content-loading-symbolic", Gtk.IconSize.BUTTON)
            context.add_class("spaced-step-active")
        elif state == "error":
            self.icon.set_from_icon_name("dialog-error-symbolic", Gtk.IconSize.BUTTON)
            context.add_class("error")
        else:
            self.icon.set_from_icon_name("radio-symbolic", Gtk.IconSize.BUTTON)


class LogPanel(Gtk.Expander):
    def __init__(self):
        super().__init__(label="Technical details")
        self.set_expanded(False)
        self.view = add_style(Gtk.TextView(), "spaced-log")
        self.view.set_editable(False)
        self.view.set_cursor_visible(False)
        self.view.set_monospace(True)
        self.view.set_wrap_mode(Gtk.WrapMode.NONE)
        self.buffer = self.view.get_buffer()
        self.copy_button = Gtk.Button(label="Copy log")
        self.copy_button.set_halign(Gtk.Align.END)
        self.copy_button.set_sensitive(False)
        self.copy_button.set_tooltip_text(
            "Copy all technical details. Review for personal information before sharing.")
        self.copy_button.connect("clicked", self._copy_log)
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        content.pack_start(self.copy_button, False, False, 0)
        # The page around the log is its one scroll area (#682): a scroller of
        # its own here put a second bar beside the page's.
        content.pack_start(self.view, True, True, 0)
        self.add(content)

    def _copy_log(self, button):
        start, end = self.buffer.get_bounds()
        text = self.buffer.get_text(start, end, False)
        if text:
            Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text(text, -1)
            button.set_label("Copied")

    def clear(self):
        self.buffer.set_text("")
        self.copy_button.set_sensitive(False)
        self.copy_button.set_label("Copy log")

    def append(self, text):
        self.copy_button.set_sensitive(True)
        if self.copy_button.get_label() != "Copy log":
            self.copy_button.set_label("Copy log")
        end = self.buffer.get_end_iter()
        self.buffer.insert(end, f"{text}\n")
        self.view.scroll_to_iter(self.buffer.get_end_iter(), 0, False, 0, 0)


class App(Gtk.Window):
    def __init__(self):
        super().__init__(title="Spaced Update")
        # Issue #494: the window used to open taller than small workareas
        # (a 1920x1080 screen at scale 2 leaves ~540 logical pixels), which
        # pushed the action buttons below the panel. The default size is kept
        # only when it fits; otherwise the window is capped to the workarea
        # and the page content scrolls inside it.
        limit = workarea_size()
        width, height = 900, 680
        min_width, min_height = 720, 540
        if limit is not None:
            width = min(width, limit[0])
            height = min(height, limit[1])
            min_width = min(min_width, limit[0])
            min_height = min(min_height, limit[1])
        self.set_default_size(width, height)
        self.set_size_request(min_width, min_height)
        # The decorations (shadow plus header bar) come on top of the default size,
        # so the hint caps the whole window at the workarea (issue #494). It follows
        # the window to another monitor (issue #558).
        self._size_limit = None
        self._limit_size(limit)
        self.connect("configure-event", self._on_moved)
        self._apt_rows = []
        self._fp_rows = []
        self._busy = False
        # Set when the user chose "Update without a restore point" after a
        # failed restore point (issue #449 item 1); consumed by the next run.
        self._pending_no_restore_point = False
        self._pending_allow_removals = ()
        self._allowed_removals = ()
        self._notices = {}
        self._pulse_source = None
        self._step_starts = INSTALL_STEP_STARTS
        self._update_warnings = []
        self._autocheck_scheduled = False
        self._release_check_ran = False
        self._stage_title = ""
        self._stage_detail = ""
        self._stage_icon = "content-loading-symbolic"
        self._stage_started = None
        self._stage_slow = False
        self._elapsed_source = None
        # a01 row 3: the stop the Cancel button asks for, plus the bookkeeping
        # the idle watchdog reads. Both are plain attributes, safe to write from
        # a worker thread and read from the main loop.
        self._cancel = OperationStop()
        self._last_activity = None
        self._stage_idle_stopped = False

        provider = Gtk.CssProvider()
        provider.load_from_data(APP_CSS)
        Gtk.StyleContext.add_provider_for_screen(
            Gdk.Screen.get_default(),
            provider,
            Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
        )

        header = Gtk.HeaderBar()
        header.set_show_close_button(True)
        header.set_title("Spaced Update")
        header.set_subtitle("System and application updates \u00b7 " + APP_VERSION)
        about = Gtk.Button.new_from_icon_name(
            "help-about-symbolic", Gtk.IconSize.BUTTON
        )
        about.set_tooltip_text("About Spaced Update")
        about.connect("clicked", self._show_about)
        refresh = Gtk.Button.new_from_icon_name(
            "view-refresh-symbolic", Gtk.IconSize.BUTTON
        )
        refresh.set_tooltip_text("Check for updates")
        refresh.connect("clicked", self.do_check)
        sharing = Gtk.Button.new_from_icon_name("preferences-system-symbolic", Gtk.IconSize.BUTTON)
        sharing.set_tooltip_text("Daily update checks and update sharing")
        sharing.set_label("Settings")
        sharing.connect("clicked", self._sharing_dialog)
        # a01 row 3: the one way out of a wait the user did not ask for. It is
        # shown only while a run is busy and stops the child the run started.
        self.cancelbtn = Gtk.Button(label="Cancel")
        self.cancelbtn.set_tooltip_text("Stop the current operation")
        self.cancelbtn.set_no_show_all(True)
        self.cancelbtn.connect("clicked", self._cancel_operation)
        self.cancelbtn.hide()
        header.pack_start(self.cancelbtn)
        header.pack_end(sharing)
        header.pack_end(about)
        header.pack_end(refresh)
        self.header_refresh = refresh
        self.set_titlebar(header)

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.add(root)

        self.tabs = Gtk.Stack()
        self.tabs.set_transition_type(Gtk.StackTransitionType.SLIDE_LEFT_RIGHT)
        switcher = Gtk.StackSwitcher(stack=self.tabs)
        switcher.set_halign(Gtk.Align.CENTER)
        switcher.set_margin_top(10)
        switcher.set_margin_bottom(4)
        root.pack_start(switcher, False, False, 0)
        root.pack_start(self.tabs, True, True, 0)
        community = Gtk.Box(spacing=8)
        community.set_halign(Gtk.Align.CENTER)
        for label, uri in (
            ("Online Help", "https://spacedlinux.com/#help"),
            ("Discord", "https://discord.gg/BMW9Y6NB3y"),
            ("Telegram", "https://t.me/+pjmFzHo-i9A2ZWY5"),
        ):
            community.pack_start(Gtk.LinkButton.new_with_label(uri, label), False, False, 0)
        root.pack_end(community, False, False, 4)

        self.tabs.add_titled(self._build_updates_page(), "updates", "Updates")
        self.os_tab = OsUpdateTab(self)
        self.tabs.add_titled(self.os_tab, "os", "OS Release")
        self.tabs.set_visible_child_name("os")

        self.connect("destroy", self._on_destroy)
        self.connect("delete-event", self._on_close)

    def _build_updates_page(self):
        page = add_style(
            Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14), "spaced-page"
        )
        # Only the package list scrolls, never the page around it (#682). The
        # list gives up its height first, so the buttons stay on small screens
        # (#494).
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)

        self.status_icon = add_style(
            Gtk.Image.new_from_icon_name(
                "software-update-available-symbolic", Gtk.IconSize.DIALOG
            ),
            "spaced-status-icon",
        )
        status_text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        self.status_title = make_label("Ready when you are", "spaced-title")
        self.status = make_label(
            "Check for updates to review system packages and Flatpak apps.",
            "spaced-subtitle",
            wrap=True,
        )
        status_text.pack_start(self.status_title, False, False, 0)
        status_text.pack_start(self.status, False, False, 0)
        self.elapsed_label = make_label("", "spaced-muted")
        self.elapsed_label.set_no_show_all(True)
        status_text.pack_start(self.elapsed_label, False, False, 0)
        status_card = add_style(Gtk.Box(spacing=14), "spaced-card")
        status_card.pack_start(self.status_icon, False, False, 0)
        status_card.pack_start(status_text, True, True, 0)
        body.pack_start(status_card, False, False, 0)
        body.pack_start(make_reboot_notice(), False, False, 0)
        notice = body.get_children()[-1]
        area = workarea_size()
        if area is not None and area[1] < 640:
            # A 1080p screen at double scale has 540 px: room for the list
            # comes from the icon and the long notice, which stays readable
            # in its tooltip (#682).
            self.status_icon.set_no_show_all(True)
            self.status_icon.hide()
            notice.set_line_wrap(False)
            notice.set_ellipsize(Pango.EllipsizeMode.END)
            notice.set_tooltip_text(notice.get_text())

        controls = Gtk.Box(spacing=10)
        self._syncing_selection = False
        self.selectall = Gtk.CheckButton(label="Select all")
        self.selectall.set_sensitive(False)
        self.selectall.connect("toggled", self.on_select_all)
        controls.pack_start(self.selectall, False, False, 0)
        self.selection_count = add_style(make_label("0 selected"), "spaced-count")
        controls.pack_start(self.selection_count, False, False, 0)
        controls.pack_end(make_label("Choose exactly what to install", "spaced-muted"), False, False, 0)
        body.pack_start(controls, False, False, 0)

        self.content_stack = Gtk.Stack()
        self.content_stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self.content_stack.set_hexpand(True)
        self.content_stack.set_vexpand(True)
        # The taller progress page must not set the height of the list.
        self.content_stack.set_vhomogeneous(False)

        empty = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        empty.set_halign(Gtk.Align.CENTER)
        empty.set_valign(Gtk.Align.CENTER)
        self.empty_spinner = Gtk.Spinner()
        self.empty_spinner.set_no_show_all(True)
        self.empty_spinner.hide()
        self.empty_icon = Gtk.Image.new_from_icon_name(
            "software-update-available-symbolic", Gtk.IconSize.DIALOG
        )
        self.empty_title = make_label("No update check yet", "spaced-title")
        self.empty_detail = make_label(
            "Use Check for Updates to load the latest package information.",
            "spaced-muted",
            wrap=True,
        )
        self.empty_title.set_xalign(0.5)
        self.empty_detail.set_xalign(0.5)
        empty.pack_start(self.empty_spinner, False, False, 0)
        empty.pack_start(self.empty_icon, False, False, 0)
        empty.pack_start(self.empty_title, False, False, 0)
        empty.pack_start(self.empty_detail, False, False, 0)
        self.content_stack.add_named(empty, "empty")

        self.listbox = add_style(Gtk.ListBox(), "spaced-update-list")
        self.listbox.set_selection_mode(Gtk.SelectionMode.NONE)
        list_scroll = make_scroller(self.listbox)
        add_style(list_scroll, "spaced-card")
        self.content_stack.add_named(list_scroll, "list")

        self.progress_page = self._build_progress_page()
        self.content_stack.add_named(make_scroller(self.progress_page), "progress")
        self.content_stack.set_visible_child_name("empty")
        body.pack_start(self.content_stack, True, True, 0)
        self.manual_details = Gtk.Expander(label="Apps installed from local files")
        self.manual_details.set_no_show_all(True)
        self.manual_list = make_label("", "spaced-muted", wrap=True)
        manual_scroll = make_scroller(self.manual_list)
        manual_scroll.set_vexpand(False)
        manual_scroll.set_propagate_natural_height(True)
        manual_scroll.set_max_content_height(120)
        self.manual_details.add(manual_scroll)
        manual_scroll.show_all()
        body.pack_start(self.manual_details, False, False, 0)
        page.pack_start(body, True, True, 0)

        actions = Gtk.Box(spacing=8)
        self.checkbtn = add_style(Gtk.Button(label="Check for Updates"), "spaced-action")
        self.checkbtn.connect("clicked", self.do_check)
        self.cleanupbtn = add_style(Gtk.Button(label="Clean Up…"), "spaced-action")
        self.cleanupbtn.set_tooltip_text(
            "Remove unused packages and clean the package cache"
        )
        self.cleanupbtn.connect("clicked", self.do_cleanup)
        # issue #449 item 2: undo the last update from its restore point. The
        # button is always offered; clicking it asks the helper (one pkexec,
        # like every admin action) whether a Spaced update snapshot exists, so
        # launching the window never prompts for a password (#277/#19 keep the
        # read-only paths password-free).
        self.undobtn = add_style(Gtk.Button(label="Undo Last Update…"), "spaced-action")
        self.undobtn.set_tooltip_text(
            "Restore the system to the restore point taken before the last update"
        )
        self.undobtn.connect("clicked", self.do_undo)
        self.runbtn = add_style(
            Gtk.Button(label="Install Selected"),
            "spaced-action",
            "spaced-primary-action",
        )
        self.runbtn.set_sensitive(False)
        self.runbtn.connect("clicked", self.do_install)
        actions.pack_end(self.runbtn, False, False, 0)
        actions.pack_end(self.checkbtn, False, False, 0)
        actions.pack_end(self.cleanupbtn, False, False, 0)
        actions.pack_end(self.undobtn, False, False, 0)
        page.pack_start(actions, False, False, 0)
        return page

    def _build_progress_page(self):
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        self.progress_heading = make_label("Installing updates", "spaced-title")
        self.pstatus = make_label("Preparing…", "spaced-subtitle", wrap=True)
        page.pack_start(self.progress_heading, False, False, 0)
        page.pack_start(self.pstatus, False, False, 0)

        self.pbar = add_style(Gtk.ProgressBar(), "spaced-progress")
        self.pbar.set_show_text(True)
        page.pack_start(self.pbar, False, False, 0)

        steps_box = add_style(
            Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10), "spaced-card"
        )
        self.steps_box = steps_box
        self.steps = [StepRow(title) for title in INSTALL_STEP_TITLES]
        for step in self.steps:
            steps_box.pack_start(step, False, False, 0)
        page.pack_start(steps_box, False, False, 0)

        self.details = LogPanel()
        page.pack_start(self.details, True, True, 0)

        self.back_button = add_style(
            Gtk.Button(label="Check for Remaining Updates"), "spaced-action"
        )
        self.back_button.set_no_show_all(True)
        self.back_button.connect(
            "clicked", self.do_check
        )
        page.pack_end(self.back_button, False, False, 0)
        return page

    def _set_status(self, icon_name, title, detail):
        self.status_icon.set_from_icon_name(icon_name, Gtk.IconSize.DIALOG)
        self.status_title.set_text(title)
        self.status.set_text(detail)

    def logline(self, text):
        self.details.append(text)

    def setpulse(self, message):
        # Flatpak reports no machine-readable progress, only which app it is
        # touching, so the bar moves back and forth until the next real step.
        self.pstatus.set_text(message)
        self.pbar.set_text("")
        if self._pulse_source is None:
            self._pulse_source = GLib.timeout_add(100, self._pulse)

    def _pulse(self):
        self.pbar.pulse()
        return True

    def _stop_pulse(self):
        if self._pulse_source is not None:
            GLib.source_remove(self._pulse_source)
            self._pulse_source = None

    def _set_progress_labels(self, heading, titles, starts):
        """Point the progress page at one operation: its heading and step list.

        The install and undo flows share the page, so each run rebuilds the
        step list to match what is actually running (issue #449 item 2).
        """
        self.progress_heading.set_text(heading)
        self._step_starts = starts
        for child in self.steps_box.get_children():
            self.steps_box.remove(child)
        self.steps = [StepRow(title) for title in titles]
        for step in self.steps:
            self.steps_box.pack_start(step, False, False, 0)
            step.set_state("pending")
        self.steps_box.show_all()

    def setstep(self, percent, message):
        self._stop_pulse()
        percent = max(0, min(100, percent))
        self.pstatus.set_text(message)
        self.pbar.set_fraction(percent / 100)
        self.pbar.set_text(f"{percent}%")

        count = len(self.steps)
        if percent >= 100:
            states = ("done",) * count
        else:
            # Each step starts at its own percentage (issue #563).
            active = max(
                (index for index, start in enumerate(self._step_starts) if percent >= start),
                default=0)
            states = tuple(
                "done" if index < active else "active" if index == active else "pending"
                for index in range(count)
            )
        for step, state in zip(self.steps, states):
            step.set_state(state)

    def show_error(self, message):
        self._stop_pulse()
        self.pstatus.set_text(message)
        for step in self.steps:
            if step.state == "active":
                step.set_state("error")
                break
        self.details.set_expanded(True)

    def _sharing_dialog(self, *_):
        try:
            value = int(run_capture(["/usr/bin/python3", "-I",
                                     "/usr/lib/spaced-linux/spaced_peers.py", "get"], timeout=5))
        except (RuntimeError, ValueError, OSError, subprocess.TimeoutExpired):
            return self._sharing_error("Could not read the computer’s upload limit.")
        if not 0 <= value <= 1000:
            return self._sharing_error("Invalid upload limit.")
        dialog = Gtk.Dialog(title="Update settings", transient_for=self, modal=True)
        dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        dialog.add_button("Save", Gtk.ResponseType.OK)
        box = dialog.get_content_area()
        box.set_border_width(18)
        box.set_spacing(12)
        # #666: the daily check and its login notice. Off means off: no
        # check, no notice (/etc/cron.daily/spaced-update-check).
        was_daily = not autocheck_is_never()
        daily = Gtk.CheckButton(
            label="Check for updates every day and tell me when they are ready")
        daily.set_active(was_daily)
        box.pack_start(daily, False, False, 0)
        box.pack_start(Gtk.Separator(), False, False, 0)
        enabled = Gtk.CheckButton(label="Share Spaced updates with other computers")
        enabled.set_active(1 <= value <= 1000)
        box.pack_start(enabled, False, False, 0)
        row = Gtk.Box(spacing=12)
        row.pack_start(Gtk.Label(label="Total upload limit (MB/s)"), True, True, 0)
        rate = Gtk.SpinButton.new_with_range(1, 1000, 1)
        rate.set_value(value if enabled.get_active() else 2)
        enabled.bind_property("active", rate, "sensitive", GObject.BindingFlags.SYNC_CREATE)
        row.pack_end(rate, False, False, 0)
        box.pack_start(row, False, False, 0)
        metered = Gtk.CheckButton(label="Also share on metered connections, such as a phone hotspot")
        metered.set_active(os.path.exists("/etc/spaced-update-metered"))
        enabled.bind_property("active", metered, "sensitive", GObject.BindingFlags.SYNC_CREATE)
        box.pack_start(metered, False, False, 0)
        info = Gtk.Label(xalign=0, wrap=True, max_width_chars=52)
        info.set_text(
            "This setting also appears in Spaced Bazaar. BitTorrent shares only "
            "signed Spaced system packages for up to 7 days, even when "
            "this window is closed. Peers can see your IP address and package "
            "identifiers.\n\n"
            "The default is 2 MB/s for the whole computer. Turn sharing off to "
            "stop peer downloads and uploads. Regular APT updates still work.")
        box.pack_start(info, False, False, 0)
        dialog.show_all()
        response = dialog.run()
        new_limit = rate.get_value_as_int() if enabled.get_active() else 0
        new_metered = "metered" if metered.get_active() else "unmetered"
        new_daily = daily.get_active()
        dialog.destroy()
        if response != Gtk.ResponseType.OK:
            return
        sharing_changed = (new_limit != value or
                           new_metered != ("metered" if os.path.exists("/etc/spaced-update-metered")
                                           else "unmetered"))

        def apply():
            try:
                if new_daily != was_daily:
                    run_capture(["pkexec", "/usr/lib/spaced-linux/spaced-update-autocheck",
                                 "daily" if new_daily else "never"], timeout=None)
                if sharing_changed:
                    run_capture(["pkexec", "/usr/lib/spaced-linux/spaced-peer-limit",
                                 str(new_limit), new_metered], timeout=None)
            except (RuntimeError, OSError) as exc:
                GLib.idle_add(self._sharing_error, str(exc))

        threading.Thread(target=apply, daemon=True).start()

    def _sharing_error(self, detail):
        dialog = Gtk.MessageDialog(transient_for=self, modal=True,
                                   message_type=Gtk.MessageType.ERROR,
                                   buttons=Gtk.ButtonsType.CLOSE,
                                   text="Update sharing settings unavailable")
        dialog.format_secondary_text(detail)
        dialog.run()
        dialog.destroy()
        return False

    def _show_about(self, *_):
        about = Gtk.AboutDialog(transient_for=self)
        about.set_program_name("Spaced Update")
        about.set_version(APP_VERSION)
        about.set_comments("Update APT and Flatpak applications together")
        about.set_website("https://spacedlinux.com")
        about.set_logo_icon_name("org.spacedlinux.SpacedUpdate")
        about.set_license_type(Gtk.License.MIT_X11)
        about.connect("response", lambda d, _r: d.destroy())
        about.show_all()

    def _set_busy(self, busy):
        self._busy = busy
        self.checkbtn.set_sensitive(not busy)
        self.cleanupbtn.set_sensitive(not busy)
        self.undobtn.set_sensitive(not busy)
        self.header_refresh.set_sensitive(not busy)
        self.os_tab.checkbtn.set_sensitive(not busy)
        self.os_tab.updatebtn.set_sensitive(not busy)
        self.selectall.set_sensitive(
            not busy and any(not row.held for row in self._apt_rows + self._fp_rows))
        self.runbtn.set_sensitive(not busy and bool(self.selected_items()))
        for row in self._apt_rows + self._fp_rows:
            row.check.set_sensitive(not busy)
        if busy:
            self._stage_title = ""
            self._stage_started = time.monotonic()
            self._stage_slow = False
            # a01 row 3: a new run gets a fresh stop state, and the Cancel
            # button appears for as long as the run lasts.
            self._cancel.reset()
            self._last_activity = self._stage_started
            self._stage_idle_stopped = False
            self.cancelbtn.show()
            self.elapsed_label.set_text(format_elapsed(0))
            self.elapsed_label.show()
            self._start_elapsed_timer()
        else:
            self._stop_elapsed_timer()
            self.cancelbtn.hide()

    def _limit_size(self, limit):
        if limit is None or limit == self._size_limit:
            return
        self._size_limit = limit
        geo = Gdk.Geometry()
        geo.max_width, geo.max_height = limit
        self.set_geometry_hints(None, geo, Gdk.WindowHints.MAX_SIZE)

    def _on_moved(self, *_):
        window = self.get_window()
        monitor = window and window.get_display().get_monitor_at_window(window)
        if monitor:
            area = monitor.get_workarea()
            if area.width > 0 and area.height > 0:
                self._limit_size((area.width, area.height))
        return False

    def _start_elapsed_timer(self):
        if self._elapsed_source is None:
            self._elapsed_source = GLib.timeout_add_seconds(1, self._tick_elapsed)

    def _stop_elapsed_timer(self):
        if self._elapsed_source is not None:
            GLib.source_remove(self._elapsed_source)
            self._elapsed_source = None
        self.elapsed_label.hide()

    def _tick_elapsed(self):
        if not self._busy:
            self._stop_elapsed_timer()
            return False
        if self._stage_started is not None:
            elapsed = time.monotonic() - self._stage_started
            self.elapsed_label.set_text(format_elapsed(elapsed))
            if elapsed >= 60 and not self._stage_slow and self._stage_title:
                self._stage_slow = True
                self._set_status(
                    self._stage_icon,
                    self._stage_title,
                    f"{self._stage_detail}\n{SLOW_STAGE_NOTICE}",
                )
        # a01 row 3: the backstop. A stage that has produced nothing at all for
        # IDLE_STOP_SECONDS is stopped once, by the same path the Cancel button
        # uses, so a wedged step can never leave the window with every button
        # disabled. Activity from the running step resets the window.
        if (
            not self._stage_idle_stopped
            and not self._cancel.is_set()
            and self._last_activity is not None
            and time.monotonic() - self._last_activity >= IDLE_STOP_SECONDS
        ):
            self._stage_idle_stopped = True
            stopped = self._cancel.stop()
            self._cancel_note(
                f"No progress for {format_elapsed(IDLE_STOP_SECONDS)}, so this "
                "step was stopped. "
                + (
                    "A root helper that had already started keeps running; "
                    "Spaced Update waits for it to finish."
                    if stopped == "running-as-root"
                    else "You can start it again."
                )
            )
        return True

    def _cancel_operation(self, *_):
        """The Cancel button: stop the child the current run started."""
        if not self._busy:
            return
        stopped = self._cancel.stop()
        if stopped == "running-as-root":
            # f620: pkexec has execv'd the root helper, so the signal is
            # refused and the wait continues rather than orphaning it.
            self._cancel_note(
                "A root helper is already running and does not accept the stop. "
                "Spaced Update waits for it to finish."
            )
        elif stopped == "idle":
            self._cancel_note(
                "There is no command left to stop; Spaced Update stops at its "
                "next step."
            )
        else:
            self._cancel_note("Stopping this step…")

    def _cancel_note(self, text):
        """Report a stop on whichever surface the user is looking at."""
        if self.tabs.get_visible_child_name() == "os":
            self.os_tab.set_message(
                "dialog-information-symbolic", "Operation stopped", text
            )
        else:
            self._set_status(
                "dialog-information-symbolic", "Operation stopped", text
            )
        self.logline(text)

    def _on_close(self, *_):
        if self._busy:
            self._set_status(
                "dialog-information-symbolic", "Update operation in progress",
                "Wait for this operation to finish, or press Cancel to stop it, "
                "before closing Spaced Update.",
            )
            self.os_tab.message.set_text(
                "Wait for the update operation to finish, or press Cancel to "
                "stop it, before closing Spaced Update."
            )
        else:
            # There is no cached-credential session to tear down: a run is one
            # pkexec of the root helper, which ends with its own process.
            pass
        return self._busy

    def _on_destroy(self, *_):
        Gtk.main_quit()

    def schedule_autocheck(self):
        if os.environ.get("SPACED_UPDATE_NO_AUTOCHECK") == "1":
            return
        if self._autocheck_scheduled or self._release_check_ran:
            return
        self._autocheck_scheduled = True
        GLib.timeout_add(1500, self._autocheck_now)

    def _autocheck_now(self):
        if self._release_check_ran or self._busy:
            return False
        self._release_check_ran = True
        self.os_tab.check()
        return False

    def do_check(self, *_):
        if self._busy:
            return
        self._set_busy(True)
        self.checkbtn.set_sensitive(False)
        self.header_refresh.set_sensitive(False)
        self.selectall.set_inconsistent(False)
        self.selectall.set_active(False)
        self.selectall.set_sensitive(False)
        self.runbtn.set_sensitive(False)
        self._clear_list()
        self.manual_details.hide()
        self.manual_details.set_expanded(False)
        self._set_status(
            "content-loading-symbolic",
            "Checking for updates",
            "Reading APT and Flathub metadata…",
        )
        self.empty_icon.hide()
        self.empty_spinner.show()
        self.empty_spinner.start()
        self.empty_title.set_text("Checking repositories")
        self.empty_detail.set_text("This usually takes only a moment.")
        self.content_stack.set_visible_child_name("empty")
        threading.Thread(target=self._check_worker, daemon=True).start()

    def _clear_list(self):
        for row in self.listbox.get_children():
            self.listbox.remove(row)
        self._apt_rows = []
        self._fp_rows = []
        self.selection_count.set_text("0 selected")

    def _check_worker(self):
        apt, flatpak, errors = [], [], []
        stats = {"remotes_total": 0, "remotes_failed": 0}
        apt_checked = False
        flatpak_checked = False
        try:
            stage(self, "Refreshing package lists",
                  "Fetching the latest package information…")
            # A successful check must use freshly fetched indexes; an offline
            # APT update must not fall back to stale lists and claim success.
            # No GUI timeout: the refresh helper bounds its own APT wait, and
            # a timeout here could only orphan the root helper (f620).
            run_capture(["pkexec", REFRESH_HELPER], timeout=None, cancel=self._cancel)
            apt = enumerate_apt()
            apt_checked = True
        except Exception as error:
            errors.append(f"System packages: {error}")
        if self._cancel.is_set():
            GLib.idle_add(self._check_stopped)
            return
        try:
            stage(self, "Checking Flatpak apps",
                  "Comparing installed apps with Flathub…")
            flatpak = enumerate_flatpak(errors, stats, self._cancel)
            # A remote that never answered has told us nothing. Only count the
            # Flatpak side as checked when at least one remote responded, so an
            # entirely offline machine is never told it is up to date.
            flatpak_checked = (
                stats["remotes_total"] == 0
                or stats["remotes_failed"] < stats["remotes_total"]
            )
        except Exception as error:
            errors.append(f"Flatpak: {error}")
        if self._cancel.is_set():
            GLib.idle_add(self._check_stopped)
            return
        GLib.idle_add(
            self._check_done, apt, flatpak, "; ".join(errors) or None,
            apt_checked or flatpak_checked, stats.get("manual_apps", []),
        )

    def _check_stopped(self):
        """The user pressed Cancel: no half-finished result list (issue #561)."""
        self._set_busy(False)
        self.empty_spinner.stop()
        self.empty_spinner.hide()
        self.empty_icon.set_from_icon_name("dialog-information-symbolic", Gtk.IconSize.DIALOG)
        self.empty_icon.show()
        self.empty_title.set_text("Check stopped")
        self.empty_detail.set_text("Check again whenever you like.")
        self._set_status("dialog-information-symbolic", "Check stopped",
                         "You can start the check again.")
        self.content_stack.set_visible_child_name("empty")

    def _check_done(self, apt, flatpak, error, checked=True, manual_apps=()):
        if manual_apps:
            self.manual_list.set_text(
                "Get updates from the same place you got the original file.\n"
                + "\n".join(sorted(set(manual_apps), key=str.casefold))
            )
            self.manual_details.show()
        self._set_busy(False)
        if error and not checked:
            notify_desktop(self, "Update check failed", shorten(error, 200))
        else:
            found = len(apt) + len(flatpak)
            notify_desktop(
                self, "Update check finished",
                f"{found} update{'s' if found != 1 else ''} available."
                if found else "No updates to install.",
            )
        self.empty_spinner.stop()
        self.empty_spinner.hide()
        self.empty_icon.show()
        if error and not checked and not (apt or flatpak):
            self._set_status(
                "dialog-warning-symbolic",
                "Could not check for updates",
                "Check your connection and try again. No complete result is available.",
            )
            self.empty_icon.set_from_icon_name("dialog-warning-symbolic", Gtk.IconSize.DIALOG)
            self.empty_title.set_text("Update check failed")
            self.empty_detail.set_text(str(error))
            self.content_stack.set_visible_child_name("empty")
            return

        for item in apt:
            row = UpdateRow(item, self.on_selection_changed)
            self._apt_rows.append(row)
            self.listbox.add(row)
        for item in flatpak:
            row = UpdateRow(item, self.on_selection_changed)
            self._fp_rows.append(row)
            self.listbox.add(row)

        total = len(apt) + len(flatpak)
        if not total:
            if error:
                # The sources that answered had nothing to offer. Say so, and
                # name the ones that did not, rather than reporting the whole
                # check as a failure on an otherwise healthy system.
                self._set_status(
                    "dialog-warning-symbolic",
                    "No updates found; some sources could not be checked",
                    str(error),
                )
                self.empty_icon.set_from_icon_name(
                    "dialog-warning-symbolic", Gtk.IconSize.DIALOG)
                self.empty_title.set_text("No updates found")
                self.empty_detail.set_text(
                    "Everything the reachable sources offer is already installed. "
                    f"These could not be checked: {error}")
            else:
                self._set_status(
                    "emblem-ok-symbolic",
                    "You’re up to date",
                    "No system package or Flatpak application updates are available.",
                )
                self.empty_icon.set_from_icon_name("emblem-ok-symbolic", Gtk.IconSize.DIALOG)
                self.empty_title.set_text("Everything is current")
                self.empty_detail.set_text("Check again whenever you like.")
            self.content_stack.set_visible_child_name("empty")
            return

        self.listbox.show_all()
        self._set_status(
            "software-update-available-symbolic",
            f"{total} update{'s' if total != 1 else ''} available",
            f"{len(apt)} system package{'s' if len(apt) != 1 else ''} and "
            f"{len(flatpak)} Flatpak app/runtime update{'s' if len(flatpak) != 1 else ''}.",
        )
        if error:
            self._set_status(
                "dialog-warning-symbolic", f"{total} updates found; check incomplete", str(error)
            )
        self.selectall.set_sensitive(
            any(not row.held for row in self._apt_rows + self._fp_rows))
        self.content_stack.set_visible_child_name("list")

    def on_select_all(self, *_):
        if self._syncing_selection:
            return
        active = self.selectall.get_active()
        # Row toggles emit synchronously. Recount once after the batch.
        self._syncing_selection = True
        try:
            for row in self._apt_rows + self._fp_rows:
                row.set_active(active)
        finally:
            self._syncing_selection = False
        self.on_selection_changed()

    def on_selection_changed(self, *_):
        if self._syncing_selection:
            return
        count = len(self.selected_items())
        total = sum(not row.held for row in self._apt_rows + self._fp_rows)
        self._syncing_selection = True
        try:
            self.selectall.set_inconsistent(0 < count < total)
            self.selectall.set_active(count > 0 and count == total)
        finally:
            self._syncing_selection = False
        self.selection_count.set_text(f"{count} selected")
        self.runbtn.set_sensitive(count > 0 and not self._busy)

    def selected_items(self):
        return [
            row.item
            for row in self._apt_rows + self._fp_rows
            if row.get_active()
        ]

    def do_install(self, *_):
        if self._busy:
            return
        items = self.selected_items()
        if not items:
            return
        self._set_busy(True)
        self.runbtn.set_sensitive(False)
        self.selectall.set_sensitive(False)
        self.checkbtn.set_sensitive(False)
        self.header_refresh.set_sensitive(False)
        self.details.clear()
        self.details.set_expanded(False)
        self.back_button.hide()
        self._set_progress_labels("Installing updates", INSTALL_STEP_TITLES, INSTALL_STEP_STARTS)
        self.setstep(0, "Preparing selected updates…")
        self.content_stack.set_visible_child_name("progress")
        no_restore_point = getattr(self, "_pending_no_restore_point", False)
        self._pending_no_restore_point = False
        self._allowed_removals = self._pending_allow_removals
        self._pending_allow_removals = ()
        threading.Thread(
            target=self._install_worker, args=(items, no_restore_point),
            daemon=True
        ).start()

    def _install_worker(self, items, no_restore_point=False):
        self._update_warnings = []
        apt = [item.get("package", item["name"]) for item in items if item["kind"] == "apt"]
        flatpaks = {}
        for item in items:
            if item["kind"] == "flatpak":
                flatpaks.setdefault(item["scope"], []).append(item["ref"])
        # crhy/spacedupdate#19: the privileged steps of this run (system
        # packages plus every non-user Flatpak installation) share ONE
        # authentication. Collect them into a single plan that one pkexec of the
        # root helper runs in order; per-user Flatpaks are updated by this
        # process, never as root.
        steps = []
        if apt:
            step = ["apt-install"] + apt
            if no_restore_point:
                # issue #449 item 1: the user chose to update without one.
                step.append("--no-restore-point")
            steps.append(step)
        for scope, refs in flatpaks.items():
            if scope != "user":
                steps.append(["flatpak-update", flatpak_scope(scope)] + refs)

        try:
            stage(self, "Installing updates",
                  "Your selected updates are being installed…")
            GLib.idle_add(self.setstep, 5, "Preparing selected updates…")
            if steps:
                if apt:
                    GLib.idle_add(
                        self.logline,
                        f"Installing {len(apt)} selected system package(s)",
                    )
                status = self.run_cmd(
                    plan_command(),
                    self.logline,
                    self.setstep,
                    (10, 88),
                    stdin=build_plan(steps),
                )
                if self._handle_stop(status, "install"):
                    return
                check_status(status)
            if flatpaks.get("user"):
                GLib.idle_add(
                    self.setstep, 88, "Updating your Flatpak applications…"
                )
                status = self.run_flatpak_update("--user", flatpaks["user"])
                # A failed user Flatpak update must never read as success: it
                # goes through the same failure handling as the system steps.
                check_status(status)
                GLib.idle_add(self.setstep, 94, "Flatpak applications updated")

            GLib.idle_add(self.setstep, 94, "Finishing and refreshing menus…")
            GLib.idle_add(self.setstep, 100, "Updates installed successfully")
            GLib.idle_add(self.logline, "Finished successfully.")
            if self._update_warnings:
                for warning in self._update_warnings:
                    GLib.idle_add(self.logline, warning)
                GLib.idle_add(
                    self._set_status,
                    "dialog-warning-symbolic",
                    "Update finished with warnings",
                    " ".join(self._update_warnings),
                )
                GLib.idle_add(
                    notify_desktop, self, "Update finished with warnings",
                    shorten(" ".join(self._update_warnings), 200),
                )
            else:
                stage(self, "Done", "Your selected updates completed successfully.",
                      "emblem-ok-symbolic")
                GLib.idle_add(
                    notify_desktop, self, "Done",
                    "Your selected updates completed successfully.",
                )
        except UpdateCancelled as error:
            # a01 row 3: a stop the user asked for is reported as such; only a
            # refused polkit authentication is "cancelled".
            stopped = getattr(error, "user_stopped", False)
            title = "Operation stopped" if stopped else "Authentication cancelled"
            detail = ("You can start the update again." if stopped
                      else "Completed updates are preserved. You can retry.")
            GLib.idle_add(self.logline, str(error))
            GLib.idle_add(self.show_error, str(error))
            GLib.idle_add(self._set_status, "dialog-information-symbolic",
                          title, detail)
            GLib.idle_add(notify_desktop, self, title, detail)
        except Exception as error:
            GLib.idle_add(self.logline, f"ERROR: {error}")
            GLib.idle_add(self.show_error, "The update needs attention")
            stage(self, f"Failed: {shorten(error, 120)}",
                  "Expand Technical details for the command output.",
                  "dialog-error-symbolic")
            GLib.idle_add(
                notify_desktop, self, f"Failed: {shorten(error, 120)}",
                "Expand Technical details for the command output.",
            )
        finally:
            GLib.idle_add(self.back_button.show)
            GLib.idle_add(self._set_busy, False)

    def _elogind_notice(self):
        """The accepted plan replaces the login service: warn before it starts (#559)."""
        title = "Restart required after this update"
        if self.tabs.get_visible_child_name() == "os":
            self.os_tab.set_message("dialog-information-symbolic", title, ELOGIND_REBOOT_NOTICE)
        else:
            self._set_status("dialog-information-symbolic", title, ELOGIND_REBOOT_NOTICE)

    def _handle_stop(self, status, kind):
        """Turn the helper's stops before any change into a question; True when it was one."""
        if status == RESTORE_POINT_STATUS:
            GLib.idle_add(self._restore_point_offer, kind)
        elif status == REMOVALS_STATUS and self._notices.get("removals"):
            GLib.idle_add(self._removals_offer, kind, self._notices["removals"].split())
        elif status == NO_SPACE_STATUS:
            GLib.idle_add(self._space_offer, self._notices.get("space", "The disk is too full."))
        else:
            return False
        return True

    def _run_again(self, kind):
        if kind == "system":
            self.do_os_update()
        else:
            self.do_install()

    def _removals_offer(self, kind, packages):
        """Name what the update would remove and ask first (issue #518)."""
        listing = "\n".join(packages[:25])
        if len(packages) > 25:
            listing += f"\n… and {len(packages) - 25} more"
        dialog = Gtk.MessageDialog(
            transient_for=self, flags=Gtk.DialogFlags.MODAL,
            message_type=Gtk.MessageType.WARNING, buttons=Gtk.ButtonsType.NONE,
            text="This update removes packages",
        )
        dialog.format_secondary_text(
            f"Nothing was changed yet. To install the update, these are removed:\n{listing}")
        dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        dialog.add_button("Remove them and update", Gtk.ResponseType.OK)
        dialog.set_default_response(Gtk.ResponseType.CANCEL)

        def respond(response_dialog, response):
            response_dialog.destroy()
            if response == Gtk.ResponseType.OK:
                self._pending_allow_removals = tuple(packages)
                self._run_again(kind)

        dialog.connect("response", respond)
        dialog.show_all()

    def _space_offer(self, detail):
        """Too little free disk space: say how much is missing, offer Clean Up (#523)."""
        dialog = Gtk.MessageDialog(
            transient_for=self, flags=Gtk.DialogFlags.MODAL,
            message_type=Gtk.MessageType.WARNING, buttons=Gtk.ButtonsType.NONE,
            text="Not enough free disk space",
        )
        dialog.format_secondary_text(f"{detail} Nothing was changed.")
        dialog.add_button("Close", Gtk.ResponseType.CANCEL)
        dialog.add_button("Clean Up", Gtk.ResponseType.OK)

        def respond(response_dialog, response):
            response_dialog.destroy()
            if response == Gtk.ResponseType.OK:
                self.do_cleanup()

        dialog.connect("response", respond)
        dialog.show_all()

    def _restore_point_offer(self, kind):
        """Offer the user's choice after a failed restore point (#449 item 1).

        The update stopped before anything was installed, so retrying is
        always safe. "Update without a restore point" re-runs the same plan
        with the helper's --no-restore-point option.
        """
        dialog = Gtk.MessageDialog(
            transient_for=self,
            flags=Gtk.DialogFlags.MODAL,
            message_type=Gtk.MessageType.WARNING,
            buttons=Gtk.ButtonsType.NONE,
            text="Spaced Update could not take a restore point",
        )
        dialog.format_secondary_text(
            "Nothing was installed. You can try the update again, or update "
            "without a restore point."
        )
        dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        dialog.add_button("Update without a restore point", Gtk.ResponseType.OK)
        dialog.set_default_response(Gtk.ResponseType.CANCEL)

        def respond(response_dialog, response):
            response_dialog.destroy()
            if response != Gtk.ResponseType.OK:
                return
            self._pending_no_restore_point = True
            # Removals agreed to a moment ago stay agreed for the same update.
            self._pending_allow_removals = self._allowed_removals
            self._run_again(kind)

        dialog.connect("response", respond)
        dialog.show_all()

    def run_flatpak_update(self, scope, refs):
        process = subprocess.Popen(
            host(["flatpak", "update", "--noninteractive", "-y", scope] + refs),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
            env={**os.environ, "LC_ALL": "C"},
        )
        # a01 row 3: flatpak reports no progress of its own, so a hung remote is
        # the one thing that can hold this step forever. The child is tracked by
        # the PID started here, which is all the Cancel button needs.
        self._cancel.track(process)
        self._last_activity = time.monotonic()
        if self._cancel.is_set():
            process.terminate()
        for line in process.stdout:
            self._last_activity = time.monotonic()
            line = line.rstrip()
            GLib.idle_add(self.logline, line)
            match = re.match(r"Updating (?:app|runtime)/([^/\s]+)/", line)
            if match:
                GLib.idle_add(self.setpulse, f"Updating {match.group(1).split('.')[-1]}")
        status = process.wait()
        if self._cancel.is_set() and status != 0:
            raise cancelled_operation_error()
        return status

    def run_cmd(self, command, log_callback, step_callback, progress_range=(0, 100), stdin=None):
        process = subprocess.Popen(
            host(command),
            stdin=(subprocess.PIPE if stdin is not None else None),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
            env={**os.environ, "LC_ALL": "C"},
        )
        # a01 row 3: tracked so the Cancel button can stop this step, and its
        # output counts as activity for the idle watchdog. A stop requested
        # between steps ends this one before it gets going.
        self._cancel.track(process)
        self._last_activity = time.monotonic()
        if stdin is not None:
            # The plan is small and the helper reads it all before producing any
            # output, so writing and closing it up front cannot deadlock.
            process.stdin.write(stdin)
            process.stdin.close()
        # A stop requested between steps ends this one before it gets going.
        if self._cancel.is_set():
            process.terminate()
        start, end = progress_range
        phase = shown = 0
        self._notices = {}

        def report(percent, message):
            # Never backwards: a later phase starts where the last one ended.
            nonlocal shown
            shown = max(shown, percent)
            GLib.idle_add(step_callback, start + round((end - start) * shown / 100), message)

        for line in process.stdout:
            self._last_activity = time.monotonic()
            line = line.rstrip()
            match = re.match(r"SPACED_STEP:(\d+):(.*)", line)
            if match:
                phase = int(match.group(1))
                report(phase, match.group(2))
            elif line.startswith("STATUS "):
                status = parse_apt_status(line[len("STATUS "):])
                if status:
                    percent, message = status
                    span = APT_PHASE_END.get(phase, phase) - phase
                    report(phase + span * percent / 100, message)
            elif line.startswith("SPACED_NOTICE:"):
                kind, _, detail = line.split(":", 1)[1].partition(":")
                self._notices[kind] = detail
                if kind == "elogind":
                    GLib.idle_add(self._elogind_notice)
            else:
                if line.startswith("SPACED_WARNING:"):
                    self._update_warnings.append(line.split(":", 1)[1])
                GLib.idle_add(log_callback, line)
        status = process.wait()
        if self._cancel.is_set() and status != 0:
            raise cancelled_operation_error()
        return status

    @staticmethod
    def _parse_cleanup_plan(output):
        removes, blocked, cache_bytes = [], [], 0
        for line in (output or "").splitlines():
            parts = line.split(None, 2)
            if len(parts) == 3 and parts[0] == "REMOVE":
                removes.append((parts[1], parts[2]))
            elif len(parts) == 3 and parts[0] == "BLOCKED":
                blocked.append((parts[1], parts[2]))
            elif len(parts) == 2 and parts[0] == "AUTOCLEAN_BYTES":
                try:
                    cache_bytes = int(parts[1])
                except ValueError:
                    cache_bytes = 0
        return removes, blocked, cache_bytes

    @staticmethod
    def _format_cleanup_bytes(count):
        size = float(max(0, count))
        for unit in ("B", "KB", "MB", "GB", "TB"):
            if size < 1024 or unit == "TB":
                if unit == "B":
                    return f"{size:.0f} {unit}"
                return f"{size:.1f} {unit}"
            size /= 1024

    def do_cleanup(self, *_):
        # Optional, explicitly confirmed cleanup (issue #217). Never runs
        # automatically or as part of Install Selected / Update System.
        if self._busy:
            return
        self._set_busy(True)
        threading.Thread(target=self._cleanup_plan_worker, daemon=True).start()

    def _cleanup_plan_worker(self):
        try:
            stage(self, "Working out what can be cleaned up",
                  "Waiting for your password, then planning what can be cleaned.")
            # No GUI timeout: the plan helper bounds its own APT wait, and a
            # timeout here could only orphan the root helper (f620). Cleanup is
            # its own single-step action, so its own pkexec is that action's one
            # authentication (crhy/spacedupdate#19); the helper allow-lists
            # cleanup-plan directly, so no plan and no sudo are involved.
            output = run_capture(["pkexec", HELPER, "cleanup-plan"], timeout=None, cancel=self._cancel)
        except Exception as error:
            GLib.idle_add(self._cleanup_plan_failed, str(error))
            return
        removes, blocked, cache_bytes = self._parse_cleanup_plan(output)
        GLib.idle_add(self._show_cleanup_dialog, removes, blocked, cache_bytes)

    def _cleanup_plan_failed(self, detail):
        self._set_busy(False)
        notify_desktop(self, "Cleanup check failed", shorten(detail or "The cleanup check did not complete.", 200))
        dialog = Gtk.MessageDialog(
            transient_for=self,
            flags=Gtk.DialogFlags.MODAL,
            message_type=Gtk.MessageType.WARNING,
            buttons=Gtk.ButtonsType.CLOSE,
            text="Could not check for cleanup",
        )
        dialog.format_secondary_text(
            detail or "The cleanup check did not complete."
        )
        dialog.connect("response", lambda response_dialog, _r: response_dialog.destroy())
        dialog.show_all()

    def _show_cleanup_dialog(self, removes, blocked, cache_bytes):
        if not removes and not blocked and cache_bytes <= 0:
            self._set_busy(False)
            dialog = Gtk.MessageDialog(
                transient_for=self,
                flags=Gtk.DialogFlags.MODAL,
                message_type=Gtk.MessageType.INFO,
                buttons=Gtk.ButtonsType.CLOSE,
                text="Nothing to clean up",
            )
            dialog.format_secondary_text(
                "No unused packages or cached downloads were found."
            )
            dialog.connect(
                "response", lambda response_dialog, _r: response_dialog.destroy()
            )
            dialog.show_all()
            return
        if not removes and not blocked:
            dialog = Gtk.MessageDialog(
                transient_for=self, flags=Gtk.DialogFlags.MODAL,
                message_type=Gtk.MessageType.QUESTION, buttons=Gtk.ButtonsType.NONE,
                text="Clean the package cache?",
            )
            dialog.format_secondary_text(
                "No unused packages can be removed safely.\n\n"
                f"Package cache to free: {self._format_cleanup_bytes(cache_bytes)}."
            )
            dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
            dialog.add_button("Clean Package Cache", Gtk.ResponseType.APPLY)
            dialog.set_default_response(Gtk.ResponseType.CANCEL)
        elif not removes:
            listing = "\n".join(
                f"{name} \u2014 {reason}" for name, reason in blocked
            )
            dialog = Gtk.MessageDialog(
                transient_for=self,
                flags=Gtk.DialogFlags.MODAL,
                message_type=Gtk.MessageType.WARNING,
                buttons=Gtk.ButtonsType.NONE,
                text="Automatic removal is disabled for safety",
            )
            set_cleanup_details(
                dialog,
                "These packages cannot be removed automatically:\n"
                f"{listing}\n\nOnly the package cache "
                f"({self._format_cleanup_bytes(cache_bytes)}) can be cleaned."
            )
            dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
            dialog.add_button("Clean Package Cache", Gtk.ResponseType.APPLY)
            dialog.set_default_response(Gtk.ResponseType.CANCEL)
        else:
            listing = "\n".join(
                f"{name} ({version})" for name, version in removes
            )
            dialog = Gtk.MessageDialog(
                transient_for=self,
                flags=Gtk.DialogFlags.MODAL,
                message_type=Gtk.MessageType.QUESTION,
                buttons=Gtk.ButtonsType.NONE,
                text="Clean up unused packages?",
            )
            set_cleanup_details(
                dialog,
                "These unused packages will be removed:\n"
                f"{listing}\n\nPackage cache to free: "
                f"{self._format_cleanup_bytes(cache_bytes)}."
                + ("\n\nKept for safety: "
                   + "\n".join(f"{name} — {reason}" for name, reason in blocked) if blocked else "")
            )
            dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
            dialog.add_button("Clean Up", Gtk.ResponseType.OK)
            dialog.set_default_response(Gtk.ResponseType.CANCEL)
        dialog.connect("response", self._on_cleanup_response)
        dialog.show_all()

    def _on_cleanup_response(self, dialog, response):
        dialog.destroy()
        if response == Gtk.ResponseType.OK:
            cache_only = False
        elif response == Gtk.ResponseType.APPLY:
            cache_only = True
        else:
            self._set_busy(False)
            return
        # The helper re-plans internally; nothing selected here is trusted.
        if cache_only:
            detail = "Cleaning the package cache…"
        else:
            detail = "Removing unused packages and cleaning the package cache…"
        stage(self, "Cleaning up", detail)
        threading.Thread(target=self._cleanup_apply_worker, daemon=True).start()

    def _cleanup_apply_worker(self):
        try:
            # a01 row 3: awaited through run_tracked() so the Cancel button can
            # stop it; the helper bounds its own APT wait, never a GUI timeout.
            result = run_tracked(
                plan_command(),
                cancel=self._cancel,
                input_text=build_plan([["cleanup-apply"]]),
            )
        except UpdateCancelled as error:
            GLib.idle_add(self._cleanup_apply_done, False, "failed", str(error))
            return
        except (OSError, subprocess.TimeoutExpired) as error:
            GLib.idle_add(self._cleanup_apply_done, False, "failed", str(error))
            return
        output = ((result.stdout or "") + (result.stderr or "")).strip()
        outcome = cleanup_apply_outcome(result.returncode)
        if outcome != "failed":
            if not output:
                output = (
                    "Cleanup complete."
                    if outcome == "done"
                    else "Package cache cleaned."
                )
            GLib.idle_add(self._cleanup_apply_done, True, outcome, output)
            return
        try:
            check_status(result.returncode)
        except UpdateCancelled as error:
            GLib.idle_add(self._cleanup_apply_done, False, "failed", str(error))
        except RuntimeError as error:
            GLib.idle_add(self._cleanup_apply_done, False, "failed", output or str(error))

    @staticmethod
    def _parse_blocked_packages(output):
        blocked = []
        for line in (output or "").splitlines():
            if line.startswith("Blocked package: "):
                rest = line[len("Blocked package: "):]
                blocked.append(rest.split(" (", 1)[0])
        return blocked

    def _cleanup_apply_done(self, succeeded, kind, message):
        self._set_busy(False)
        notify_desktop(
            self, "Cleanup complete" if succeeded else "Cleanup did not complete",
            shorten(message, 200),
        )
        if len(message) > 3000:
            message = message[:3000] + "…"
        if succeeded and kind == "cache-only":
            blocked = self._parse_blocked_packages(message)
            if blocked:
                listing = "\n".join(blocked[:25])
                if len(blocked) > 25:
                    listing += f"\n\u2026 and {len(blocked) - 25} more"
                detail = (
                    "The package cache was cleaned. "
                    "These packages were left installed for safety:\n"
                    f"{listing}"
                )
            else:
                detail = (
                    "The package cache was cleaned. "
                    "Unused packages were left installed for safety."
                )
            self._set_status(
                "emblem-ok-symbolic",
                "Package cache cleaned",
                "Unused packages were left installed for safety.",
            )
            dialog = Gtk.MessageDialog(
                transient_for=self,
                flags=Gtk.DialogFlags.MODAL,
                message_type=Gtk.MessageType.INFO,
                buttons=Gtk.ButtonsType.CLOSE,
                text="Package cache cleaned",
            )
            dialog.format_secondary_text(detail)
        elif succeeded:
            self._set_status(
                "emblem-ok-symbolic",
                "Cleanup complete",
                "Unused packages and cached downloads were removed.",
            )
            dialog = Gtk.MessageDialog(
                transient_for=self,
                flags=Gtk.DialogFlags.MODAL,
                message_type=Gtk.MessageType.INFO,
                buttons=Gtk.ButtonsType.CLOSE,
                text="Cleanup complete",
            )
            dialog.format_secondary_text(message)
        else:
            self._set_status(
                "dialog-warning-symbolic",
                "Cleanup needs attention",
                "Review the cleanup message for details.",
            )
            dialog = Gtk.MessageDialog(
                transient_for=self,
                flags=Gtk.DialogFlags.MODAL,
                message_type=Gtk.MessageType.WARNING,
                buttons=Gtk.ButtonsType.CLOSE,
                text="Cleanup did not complete",
            )
            dialog.format_secondary_text(message)
        dialog.connect("response", lambda response_dialog, _r: response_dialog.destroy())
        dialog.show_all()

    def do_restore_source(self, *_):
        # crhy/spaced#468: one click re-installs the package-owned Spaced APT
        # source and its keyring through the root helper, then re-checks.
        if self._busy:
            return
        self._set_busy(True)
        self.os_tab.restorebtn.set_sensitive(False)
        threading.Thread(target=self._restore_source_worker, daemon=True).start()

    def _restore_source_worker(self):
        tab = self.os_tab
        try:
            stage(self, "Restoring the Spaced package source",
                  "Re-installing the package-owned APT source and signing key…")
            # No GUI timeout: pkexec execv()s the root helper (f620), so a
            # user-level timeout could only orphan it.
            output = run_capture(["pkexec", HELPER, "restore-source"], timeout=None, cancel=self._cancel)
            for line in output.splitlines():
                if line.strip():
                    GLib.idle_add(tab.logline, line)
            GLib.idle_add(self._restore_source_done, spaced_source_status())
        except Exception as error:
            GLib.idle_add(self._restore_source_failed, error)
        finally:
            GLib.idle_add(self._set_busy, False)

    def _restore_source_done(self, state):
        tab = self.os_tab
        tab.restorebtn.set_sensitive(True)
        if state == "healthy":
            tab.restorebtn.hide()
            tab.set_message(
                "emblem-ok-symbolic",
                "Spaced package source restored",
                "System updates can now deliver a newer Spaced release. Use "
                "Check Release, then Update System.",
            )
            tab.logline("Spaced APT source: healthy")
            notify_desktop(self, "Source restored",
                           "The Spaced package source is in place.")
        else:
            tab.set_message(
                "dialog-warning-symbolic",
                "The Spaced package source is still not usable",
                "Review Technical details, then try again or reinstall "
                "Spaced Update.",
            )
            tab.details.set_expanded(True)

    def _restore_source_failed(self, error):
        tab = self.os_tab
        tab.restorebtn.set_sensitive(True)
        tab.details.set_expanded(True)
        tab.set_message(
            "dialog-error-symbolic",
            f"Restore failed: {shorten(error, 120)}",
            "Review Technical details, then try again.",
        )
        tab.logline(f"ERROR: {error}")
    # issue #449 item 2: "Undo last update". The plan is read-only but goes
    # through pkexec like every admin action (one authentication per action,
    # crhy/spacedupdate#19), so the button is always offered and the click
    # asks the helper whether a Spaced update snapshot exists; a launch never
    # prompts. The apply re-checks the snapshot inside the helper and refuses
    # anything without the "Spaced update:" marker.
    def do_undo(self, *_):
        if self._busy:
            return
        self._set_busy(True)
        threading.Thread(target=self._undo_plan_worker, daemon=True).start()

    def _undo_plan_worker(self):
        try:
            stage(self, "Looking for the last update's restore point",
                  "Waiting for your password, then checking the restore points…")
            # run_capture() raises on a non-zero status, so the "nothing to
            # undo" status (3) is inspected here. run_tracked() keeps the wait
            # cancellable (a01 row 3) without giving the GUI a deadline.
            result = run_tracked(["pkexec", HELPER, "undo-plan"], cancel=self._cancel)
        except Exception as error:
            GLib.idle_add(self._undo_plan_failed, str(error))
            return
        if result.returncode == UNDO_NO_SNAPSHOT_STATUS:
            GLib.idle_add(self._undo_none)
            return
        if result.returncode:
            detail = ((result.stdout or "") + (result.stderr or "")).strip()
            GLib.idle_add(self._undo_plan_failed,
                          detail or f"undo-plan exited with status {result.returncode}")
            return
        GLib.idle_add(self._show_undo_dialog, parse_undo_plan(result.stdout))

    def _undo_plan_failed(self, detail):
        self._set_busy(False)
        notify_desktop(self, "Undo check failed",
                       shorten(detail or "The undo check did not complete.", 200))
        dialog = Gtk.MessageDialog(
            transient_for=self,
            flags=Gtk.DialogFlags.MODAL,
            message_type=Gtk.MessageType.WARNING,
            buttons=Gtk.ButtonsType.CLOSE,
            text="Could not check for an update to undo",
        )
        dialog.format_secondary_text(
            detail or "The undo check did not complete."
        )
        dialog.connect("response", lambda response_dialog, _r: response_dialog.destroy())
        dialog.show_all()

    def _undo_none(self):
        self._set_busy(False)
        dialog = Gtk.MessageDialog(
            transient_for=self,
            flags=Gtk.DialogFlags.MODAL,
            message_type=Gtk.MessageType.INFO,
            buttons=Gtk.ButtonsType.CLOSE,
            text="No update to undo",
        )
        dialog.format_secondary_text(
            "No Spaced update restore point is available. Updates taken "
            "without a restore point, or snapshots deleted by retention, "
            "cannot be undone here."
        )
        dialog.connect("response", lambda response_dialog, _r: response_dialog.destroy())
        dialog.show_all()

    def _show_undo_dialog(self, plan):
        if not plan or not plan.get("name"):
            # undo-plan exited 0 without a snapshot: treat it as nothing.
            self._undo_none()
            return
        text, kept = undo_confirm_text(plan)
        dialog = Gtk.MessageDialog(
            transient_for=self,
            flags=Gtk.DialogFlags.MODAL,
            message_type=Gtk.MessageType.QUESTION,
            buttons=Gtk.ButtonsType.NONE,
            text="Undo the last update?",
        )
        dialog.format_secondary_text(f"{text}\n\n{kept}")
        dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        dialog.add_button("Undo and restart", Gtk.ResponseType.OK)
        dialog.set_default_response(Gtk.ResponseType.CANCEL)
        dialog.connect("response", self._on_undo_response, plan)
        dialog.show_all()

    def _on_undo_response(self, dialog, response, plan):
        dialog.destroy()
        if response != Gtk.ResponseType.OK:
            self._set_busy(False)
            return
        stage(self, "Undoing the last update",
              f"Restoring the system to {plan.get('date') or 'the last update'}… "
              "The computer restarts by itself when this is finished.")
        self.details.clear()
        self.back_button.hide()
        # The step list is rebuilt on the main thread, like every other run
        # (workers only ever marshal their visible updates with idle_add).
        self._set_progress_labels("Undoing the last update", UNDO_STEP_TITLES, UNDO_STEP_STARTS)
        self.content_stack.set_visible_child_name("progress")
        threading.Thread(
            target=self._undo_apply_worker, args=(plan["name"],), daemon=True
        ).start()

    def _undo_apply_worker(self, name):
        # One pkexec for the whole restore: the plan carries exactly one
        # allow-listed step, and the helper re-verifies the snapshot's marker.
        try:
            status = self.run_cmd(
                plan_command(),
                self.logline,
                self.setstep,
                (10, 95),
                stdin=build_plan([["undo-apply", name]]),
            )
        except UpdateCancelled:
            # a01 row 3: a stop in the middle of a restore leaves the system
            # part-way restored, so the report must not claim otherwise.
            GLib.idle_add(self._undo_done, False,
                          "The undo was stopped. Review the technical details; "
                          "the system may be part-way restored.")
            return
        if status == 126:
            GLib.idle_add(self._undo_done, False,
                          "Authentication was cancelled. Nothing was restored.")
            return
        if status == UNDO_PARTIAL_STATUS:
            GLib.idle_add(self._undo_done, False,
                          "The undo stopped before it was finished. The system may be "
                          "part-way restored. Do not restart yet: try the undo again, or "
                          "restore the snapshot in Timeshift.", True)
            return
        if status:
            GLib.idle_add(self._undo_done, False,
                          "The update could not be undone. Review the technical "
                          "details; the system was left as it is.")
            return
        GLib.idle_add(self._undo_done, True,
                      "The update was undone. Restart the computer to use the "
                      "restored system.")

    def _undo_done(self, succeeded, message, retry=False):
        self._set_busy(False)
        self.back_button.show()
        notify_desktop(self, "Update undone" if succeeded else "Undo did not complete",
                       shorten(message, 200))
        if succeeded:
            # Only reached when Timeshift did not restart the computer itself.
            self._set_status("emblem-ok-symbolic", "Update undone",
                            "Restart the computer to use the restored system.")
            self.setstep(100, "Update undone")
            dialog = Gtk.MessageDialog(
                transient_for=self,
                flags=Gtk.DialogFlags.MODAL,
                message_type=Gtk.MessageType.QUESTION,
                buttons=Gtk.ButtonsType.NONE,
                text="The update was undone",
            )
            dialog.format_secondary_text(
                "Restart the computer now to use the restored system, or later."
            )
            dialog.add_button("Later", Gtk.ResponseType.CANCEL)
            dialog.add_button("Restart now", Gtk.ResponseType.OK)
            dialog.set_default_response(Gtk.ResponseType.CANCEL)
            dialog.connect("response", self._on_undo_restart_response)
            dialog.show_all()
        else:
            self._set_status("dialog-warning-symbolic", "Undo did not complete",
                            "Review the undo message for details.")
            dialog = Gtk.MessageDialog(
                transient_for=self,
                flags=Gtk.DialogFlags.MODAL,
                message_type=Gtk.MessageType.WARNING,
                buttons=Gtk.ButtonsType.CLOSE,
                text="The update was not undone",
            )
            dialog.format_secondary_text(message)
            if retry:
                dialog.add_button("Try again", Gtk.ResponseType.OK)

            def respond(response_dialog, response):
                response_dialog.destroy()
                if response == Gtk.ResponseType.OK:
                    self.do_undo()

            dialog.connect("response", respond)
            dialog.show_all()

    def _on_undo_restart_response(self, dialog, response):
        dialog.destroy()
        if response != Gtk.ResponseType.OK:
            return
        self._set_busy(True)
        threading.Thread(target=self._undo_restart_worker, daemon=True).start()

    def _undo_restart_worker(self):
        try:
            # The same polkit action covers the helper's exec path, so the
            # reboot needs no new rule (see the helper's reboot mode).
            result = run_tracked(["pkexec", HELPER, "reboot"], cancel=self._cancel)
        except Exception as error:
            GLib.idle_add(self._set_busy, False)
            GLib.idle_add(self._set_status, "dialog-warning-symbolic",
                          "Restart did not start", str(error))
            return
        if result.returncode:
            detail = ((result.stdout or "") + (result.stderr or "")).strip()
            GLib.idle_add(self._set_busy, False)
            GLib.idle_add(self._set_status, "dialog-warning-symbolic",
                          "Restart did not start",
                          detail or f"reboot exited with status {result.returncode}")

    def do_os_update(self, *_):
        if self._busy:
            return
        self._set_busy(True)
        tab = self.os_tab
        tab.updatebtn.set_sensitive(False)
        tab.details.clear()
        tab.details.set_expanded(False)
        tab.setstep(2, "Preparing the full system update…")
        no_restore_point = getattr(self, "_pending_no_restore_point", False)
        self._pending_no_restore_point = False
        self._allowed_removals = self._pending_allow_removals
        self._pending_allow_removals = ()
        threading.Thread(
            target=self._os_update_worker, args=(no_restore_point,),
            daemon=True).start()

    def _os_update_worker(self, no_restore_point=False):
        tab = self.os_tab
        try:
            self._update_warnings = []
            stage(self, "Waiting for your password",
                  "Approve the update, then the system packages install.")
            # One pkexec of the root helper runs the whole system-update plan
            # (the allow-listed "all" step: APT + system Flatpaks + GRUB repair),
            # authenticating once. crhy/spacedupdate#19.
            step = ["all"]
            if no_restore_point:
                # issue #449 item 1: the user chose to update without one.
                step.append("--no-restore-point")
            if self._allowed_removals:
                step.append("--allow-removals=" + ",".join(self._allowed_removals))
            status = self.run_cmd(
                plan_command(),
                tab.logline,
                tab.setstep,
                (0, 85),
                stdin=build_plan([step]),
            )
            if self._handle_stop(status, "system"):
                return
            check_status(status)
            if flatpak_available():
                stage(self, "Installing updates",
                      "Updating your Flatpak apps and runtimes…")
                GLib.idle_add(tab.setstep, 87, "Updating your Flatpak apps and runtimes…")
                status = self.run_cmd(
                    ["flatpak", "update", "--noninteractive", "-y", "--user"],
                    tab.logline, tab.setstep, (85, 98),
                )
                # The system is already updated; one Flatpak that cannot
                # update (for example a locally built app whose source is
                # older) must not report the system update as failed.
                if status:
                    self._update_warnings.append(
                        "The system is updated, but some of your Flatpak apps could not "
                        "be updated. Technical details names them and the reason."
                    )
            remaining = enumerate_apt()
            if remaining:
                self._update_warnings.append(
                    f"{len(remaining)} system package updates remain held or deferred. "
                    "Review the package list and APT output."
                )
            installed_after_update = read_installed_version()
            GLib.idle_add(tab.finish_update, installed_after_update, self._update_warnings)
            GLib.idle_add(tab.logline, "Finished successfully.")
            if self._update_warnings:
                GLib.idle_add(
                    notify_desktop, self, "Update finished with warnings",
                    shorten(" ".join(self._update_warnings), 200),
                )
            else:
                GLib.idle_add(notify_desktop, self, "Done",
                              "The system update finished.")
        except UpdateCancelled as error:
            # a01 row 3: a stop the user asked for is reported as such.
            stopped = getattr(error, "user_stopped", False)
            title = "Operation stopped" if stopped else "Authentication cancelled"
            detail = ("You can start the system update again." if stopped
                      else "You can retry the system update.")
            GLib.idle_add(tab.logline, str(error))
            GLib.idle_add(tab.set_message, "dialog-information-symbolic",
                          title, detail)
            GLib.idle_add(notify_desktop, self, title, detail)
        except Exception as error:
            GLib.idle_add(tab.logline, f"ERROR: {error}")
            GLib.idle_add(tab.details.set_expanded, True)
            GLib.idle_add(
                tab.set_message,
                "dialog-error-symbolic",
                f"Failed: {shorten(error, 120)}",
                "Review Technical details, then try again when the problem is resolved.",
            )
            GLib.idle_add(
                notify_desktop, self, f"Failed: {shorten(error, 120)}",
                "Review Technical details, then try again when the problem is resolved.",
            )
        finally:
            GLib.idle_add(self._set_busy, False)


class OsUpdateTab(Gtk.Box):
    def __init__(self, app):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        add_style(self, "spaced-page")
        self.app = app
        self.installed = read_installed_version()
        self.latest_release = None
        # Issue #494: same as the updates page — the status, version and log
        # content scrolls while the action row below stays visible.
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        self.release_notes = None

        hero = add_style(Gtk.Box(spacing=14), "spaced-card")
        self.message_icon = add_style(
            Gtk.Image.new_from_icon_name(
                "computer-symbolic", Gtk.IconSize.DIALOG
            ),
            "spaced-status-icon",
        )
        message_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        self.message_title = make_label("Spaced Linux release status", "spaced-title")
        self.message = make_label(
            "Check the published release and update through your configured repositories.",
            "spaced-subtitle",
            wrap=True,
        )
        message_box.pack_start(self.message_title, False, False, 0)
        message_box.pack_start(self.message, False, False, 0)
        hero.pack_start(self.message_icon, False, False, 0)
        hero.pack_start(message_box, True, True, 0)
        body.pack_start(hero, False, False, 0)
        body.pack_start(make_reboot_notice(), False, False, 0)

        versions = add_style(Gtk.Box(spacing=24), "spaced-card")
        installed_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        installed_box.pack_start(make_label("INSTALLED", "spaced-kind"), False, False, 0)
        self.inst = make_label(self.installed or "Unknown", "spaced-title")
        installed_box.pack_start(self.inst, False, False, 0)
        latest_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        latest_box.pack_start(make_label("LATEST RELEASE", "spaced-kind"), False, False, 0)
        self.latest = make_label("Not checked", "spaced-title")
        latest_box.pack_start(self.latest, False, False, 0)
        versions.pack_start(installed_box, True, True, 0)
        versions.pack_start(Gtk.Separator(orientation=Gtk.Orientation.VERTICAL), False, False, 0)
        versions.pack_start(latest_box, True, True, 0)
        body.pack_start(versions, False, False, 0)

        self.progress = add_style(Gtk.ProgressBar(), "spaced-progress")
        self.progress.set_show_text(True)
        self.progress.hide()
        self.progress.set_no_show_all(True)
        body.pack_start(self.progress, False, False, 0)

        self.details = LogPanel()
        body.pack_start(self.details, True, True, 0)
        self.pack_start(make_scroller(body), True, True, 0)

        actions = Gtk.Box(spacing=8)
        self.checkbtn = add_style(Gtk.Button(label="Check Release"), "spaced-action")
        self.checkbtn.connect("clicked", self.check)
        self.updatebtn = add_style(
            Gtk.Button(label="Update System"),
            "spaced-action",
            "spaced-primary-action",
        )
        self.updatebtn.set_sensitive(True)
        self.updatebtn.connect("clicked", self.app.do_os_update)
        self.notesbtn = add_style(Gtk.Button(label="What's new"), "spaced-action")
        self.notesbtn.hide()
        self.notesbtn.set_no_show_all(True)
        self.notesbtn.connect("clicked", self.show_release_notes)
        # crhy/spaced#468: shown only when the Spaced APT source is broken, so
        # the user can restore the package-owned files with one click.
        self.restorebtn = add_style(Gtk.Button(label="Restore it"), "spaced-action")
        self.restorebtn.hide()
        self.restorebtn.set_no_show_all(True)
        self.restorebtn.connect("clicked", self.app.do_restore_source)
        actions.pack_end(self.updatebtn, False, False, 0)
        actions.pack_end(self.checkbtn, False, False, 0)
        actions.pack_end(self.notesbtn, False, False, 0)
        actions.pack_end(self.restorebtn, False, False, 0)
        self.pack_end(actions, False, False, 0)
        self.check_spaced_source()

    def check_spaced_source(self):
        # crhy/spaced#468: surface a missing/disabled/keyring-less Spaced APT
        # source here, because an update can never advance the release marker
        # until it is restored. Pure filesystem read; the helper restores it.
        state = spaced_source_status()
        if state == "healthy":
            self.restorebtn.hide()
            return
        self.restorebtn.show()
        titles = {
            "missing": "The Spaced package source is missing",
            "disabled": "The Spaced package source is disabled",
            "no-keyring": "The Spaced package source signing key is missing",
        }
        self.set_message(
            "dialog-warning-symbolic",
            titles[state],
            "System updates cannot deliver a newer Spaced release until it is "
            "restored. Use Restore it, then Check Release and Update System.",
        )
        self.logline(f"Spaced APT source: {state}")

    def set_message(self, icon, title, detail):
        self.message_icon.set_from_icon_name(icon, Gtk.IconSize.DIALOG)
        self.message_title.set_text(title)
        self.message.set_text(detail)

    def finish_update(self, installed, warnings=None):
        previous = self.installed
        self.installed = installed
        self.inst.set_text(installed or "Unknown")
        self.setstep(100, "System update complete")

        if warnings:
            self.set_message(
                "dialog-warning-symbolic", "Update finished with warnings",
                " ".join(warnings),
            )
            self.details.set_expanded(True)
            for warning in warnings:
                self.logline(warning)
        elif installed and installed != previous:
            self.set_message(
                "emblem-ok-symbolic",
                f"Updated to Spaced Linux {installed}",
                "The installed release marker advanced successfully. "
                "A reboot is recommended.",
            )
        elif installed and self.latest_release and version_key(
            self.latest_release
        ) > version_key(installed):
            self.set_message(
                "dialog-warning-symbolic",
                "Packages updated; release marker unchanged",
                f"The system still reports {installed}. The configured repository "
                f"has not delivered the {self.latest_release} release marker yet.",
            )
            self.details.set_expanded(True)
            self.logline(
                f"Installed release remains {installed}; latest published release "
                f"is {self.latest_release}."
            )
        else:
            self.set_message(
                "emblem-ok-symbolic",
                "Your system packages are current",
                "No newer installed release marker was reported. A reboot is "
                "recommended if a kernel or core library changed.",
            )

    def logline(self, text):
        self.details.append(text)

    def setstep(self, percent, message):
        self.progress.show()
        self.progress.set_fraction(max(0, min(100, percent)) / 100)
        self.progress.set_text(f"{percent}% — {message}")

    def check(self, *_):
        if self.app._busy:
            return
        self.app._release_check_ran = True
        self.checkbtn.set_sensitive(False)
        self.set_message(
            "content-loading-symbolic",
            "Checking the release feed",
            "Comparing the installed system with the latest published release…",
        )
        threading.Thread(target=self._check_worker, daemon=True).start()

    def _check_worker(self):
        installed = None
        try:
            installed = read_installed_version()
            request = urllib.request.Request(
                GITHUB_API,
                headers={
                    "User-Agent": "spaced-update",
                    "Accept": "application/vnd.github+json",
                },
            )
            with urllib.request.urlopen(request, timeout=30) as response:
                release = json.load(response)
            if release.get("draft") or not release.get("tag_name"):
                raise RuntimeError("No published release was returned.")
            GLib.idle_add(
                self._check_done, release["tag_name"], None, installed,
                release.get("body") or None,
            )
        except Exception as error:
            GLib.idle_add(self._check_done, None, error, installed)

    def _check_done(self, latest, error, installed=None, notes=None):
        if installed:
            self.installed = installed
            self.inst.set_text(installed)
        self.checkbtn.set_sensitive(not self.app._busy)
        # A release-feed request may finish after the user starts an upgrade.
        # Keep its informational result without replacing live update status.
        if self.app._busy:
            if latest:
                self.latest.set_text(latest)
                self.latest_release = latest
                self.release_notes = notes
                self.offer_notes_button(latest)
            elif error:
                self.logline(f"Release feed: {error}")
            return
        if error:
            self.set_message(
                "dialog-warning-symbolic",
                "Could not reach the release feed",
                "Check your connection and try again.",
            )
            self.logline(f"ERROR: {error}")
            self.details.set_expanded(True)
            return

        self.latest.set_text(latest)
        self.latest_release = latest
        self.release_notes = notes
        self.offer_notes_button(latest)
        if self.installed and version_key(latest) > version_key(self.installed):
            self.set_message(
                "software-update-available-symbolic",
                "A newer release is available",
                "Spaced Linux is rolling; the update comes from your package repositories, not an ISO download.",
            )
            self.updatebtn.set_sensitive(not self.app._busy)
            self.logline(f"Newer version available: {latest}")
        elif self.installed:
            self.set_message(
                "emblem-ok-symbolic",
                "Your release is current",
                "Your configured repositories already track the latest Spaced Linux release.",
            )
            self.updatebtn.set_sensitive(not self.app._busy)
        else:
            self.set_message(
                "dialog-information-symbolic",
                "Installed version is unknown",
                "You can still safely update from the configured repositories.",
            )
            self.updatebtn.set_sensitive(not self.app._busy)
        # crhy/spaced#468: a broken Spaced APT source outranks the release
        # message, because no release can be delivered until it is restored.
        self.check_spaced_source()

    def offer_notes_button(self, version):
        self.notesbtn.set_label(f"What's new in {version}")
        self.notesbtn.show()

    def show_release_notes(self, *_):
        # show_all: the dialog is built after the main window was shown, so
        # show() alone maps an empty window (issue #295).
        if self.latest_release:
            self.build_notes_dialog().show_all()

    def build_notes_dialog(self):
        # The notes come from the release body the check already downloaded;
        # an empty body falls back to the repository changelog section, and
        # a changelog the program cannot read leaves the caller with nothing
        # to show but the honest notice.
        version = self.latest_release
        notes = (
            self.release_notes
            or changelog_section(version)
            or "No notes were published for this release."
        )
        dialog = Gtk.Window(transient_for=self.app)
        dialog.set_title(f"What's new in {version}")
        dialog.set_default_size(640, 520)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        dialog.add(box)
        box.pack_start(
            make_label(f"What's new in {version}", "spaced-title"), False, False, 0
        )
        label = make_label("", wrap=True)
        label.set_selectable(True)
        label.set_markup(notes_to_markup(notes))
        box.pack_start(make_scroller(label), True, True, 0)
        close = Gtk.Button(label="Close")
        close.connect("clicked", lambda *_: dialog.destroy())
        box.pack_start(close, False, False, 0)
        # GTK3 selects the whole text of a selectable GtkLabel once it receives
        # the window's initial focus, so "What's new" opened fully highlighted
        # (crhy/spacedupdate#20). Start on the Close button instead; the notes
        # stay selectable so they remain copyable.
        dialog.set_focus(close)
        return dialog


if __name__ == "__main__":
    application = App()
    application.show_all()
    application.os_tab.progress.hide()
    # pack_end() makes the optional release-notes button the first focusable
    # action in GTK's traversal order. Put initial keyboard focus on the
    # useful release check instead of painting "What's new" as selected.
    application.os_tab.checkbtn.grab_focus()
    application.schedule_autocheck()
    Gtk.main()
