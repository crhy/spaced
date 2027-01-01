"""Issues #493 and #478: the window frame scale must follow a live desktop
scale change.

spaced-window-frame-scale used to run only when the decorator started and on
a theme switch, so switching the resolution or the HiDPI scale during a
session left the old frame variants under ~/.themes in place - huge 2x
buttons on a 1080p desktop, tiny 1x ones on 4K - until the next login. The
watcher under test follows both event sources (gsettings monitor, and
xprop -root -spy, which sees mate-settings-daemon republish Xft.dpi into the
root window whenever the effective scale changes), acts once per settled
burst, and never writes a setting, so the user's explicit scale choice is
never fought.

The watcher is copied into the test directory with its two hardcoded install
paths replaced: the frame-scale tool by a wrapper that points it at the
checkout's themes and assets, and the decorator by a stub that records the
restart. Every external command the watcher uses (gsettings, xrdb, xprop,
logger) is stubbed on PATH, so the tests need no X display, no D-Bus
and no real decorator.
"""
import os
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OVERLAY = ROOT / "overlays"
THEME_ROOT = OVERLAY / "usr/share/themes"
ASSETS = OVERLAY / "usr/share/spaced-themes/hidpi-2x"
FRAME_TOOL = OVERLAY / "usr/lib/spaced-linux/spaced-window-frame-scale"
WATCHER_SRC = OVERLAY / "usr/local/bin/spaced-frame-scale-watch"
AUTOSTART = OVERLAY / "etc/xdg/autostart/spaced-frame-scale-watch.desktop"


class FrameScaleWatchTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="frame-watch-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.home = self.tmp / "home"
        self.home.mkdir()
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        self.runtime = self.tmp / "run"
        self.runtime.mkdir()
        self.log = self.tmp / "calls.log"
        self.gs_calls = self.tmp / "gs-calls"
        self.xrdb_calls = self.tmp / "xrdb-calls"
        self.xprop_lines = self.tmp / "xprop-lines"
        self.proc = None
        self._write_tools()
        self._write_watcher()

    # -- harness ------------------------------------------------------------

    def _tool(self, name, body):
        path = self.bin / name
        path.write_text("#!/bin/bash\n" + body + "\n", encoding="utf-8")
        path.chmod(0o755)

    def _write_tools(self):
        # The frame-scale tool, wrapped so it runs against the checkout's
        # themes and records every invocation the watcher makes.
        wrapper = self.bin / "spaced-window-frame-scale"
        wrapper.write_text(
            "#!/bin/bash\n"
            f'echo "frame-scale $*" >> "$TEST_LOG"\n'
            f'exec {FRAME_TOOL} --themes {THEME_ROOT} --assets {ASSETS} "$@"\n',
            encoding="utf-8")
        wrapper.chmod(0o755)
        # The decorator supervisor: a restart is all the test can observe.
        decorator = self.bin / "spaced-window-decorator"
        decorator.write_text(
            '#!/bin/bash\n'
            'echo "decorator-restart $*" >> "$TEST_LOG"\n'
            "exit 0\n", encoding="utf-8")
        decorator.chmod(0o755)
        # gsettings: a scripted scale. The first `get` (the watcher's startup
        # baseline) answers TEST_SCALE_BEFORE, later ones TEST_SCALE_AFTER,
        # so no test has to race the watcher's startup. Any `set` is recorded
        # as a failure: the watcher must never write the user's scale.
        self._tool("gsettings", '''
case "$1" in
  get)
    n=$(cat "$TEST_GS_CALLS" 2>/dev/null || echo 0)
    n=$((n + 1))
    echo "$n" > "$TEST_GS_CALLS"
    if [ "$n" -le 1 ]; then
      echo "${TEST_SCALE_BEFORE:-1}"
    else
      echo "${TEST_SCALE_AFTER:-${TEST_SCALE_BEFORE:-1}}"
    fi
    ;;
  monitor)
    i=0
    while [ "$i" -lt "${TEST_MONITOR_LINES:-1}" ]; do
      echo "window-scaling-factor: changed"
      i=$((i + 1))
    done
    ;;
  set)
    echo "FORBIDDEN gsettings set $2 $3 $4 $5" >> "$TEST_LOG"
    ;;
esac
exit 0
''')
        # xrdb: the Xft.dpi fallback for the auto scale, also scripted.
        self._tool("xrdb", '''
n=$(cat "$TEST_XRDB_CALLS" 2>/dev/null || echo 0)
n=$((n + 1))
echo "$n" > "$TEST_XRDB_CALLS"
if [ "$n" -le 1 ]; then
  printf 'Xft.dpi:\\t%s\\n' "${TEST_DPI_FIRST:-96}"
else
  printf 'Xft.dpi:\\t%s\\n' "${TEST_DPI_LAST:-96}"
fi
''')
        # xprop: replays a canned list of root-window property events.
        self._tool("xprop", '''
if [ "$*" = "-root -spy -len 1 RESOURCE_MANAGER" ]; then
  grep '^RESOURCE_MANAGER' "$TEST_XPROP_LINES"
fi
exit 0
''')
        self._tool("logger", "exit 0")

    def _write_watcher(self):
        text = WATCHER_SRC.read_text(encoding="utf-8")
        text = text.replace("/usr/lib/spaced-linux/spaced-window-frame-scale",
                            str(self.bin / "spaced-window-frame-scale"))
        text = text.replace("/usr/local/bin/spaced-window-decorator",
                            str(self.bin / "spaced-window-decorator"))
        self.watcher = self.tmp / "spaced-frame-scale-watch"
        self.watcher.write_text(text, encoding="utf-8")
        self.watcher.chmod(0o755)

    def start_watcher(self, *, before="1", after=None, monitor_lines=1,
                      xprop_lines=(), dpi_first="96", dpi_last="96"):
        env = dict(os.environ,
                   PATH=f"{self.bin}:{os.environ['PATH']}",
                   HOME=str(self.home),
                   # The watcher expands ${XDG_DATA_HOME:-$HOME/.local/share}
                   # for the Flatpak export; pin it inside the fake home so a
                   # XDG_DATA_HOME in the ambient environment leaks nowhere.
                   XDG_DATA_HOME=str(self.home / ".local/share"),
                   XDG_RUNTIME_DIR=str(self.runtime),
                   DISPLAY=":99",
                   TEST_LOG=str(self.log),
                   TEST_GS_CALLS=str(self.gs_calls),
                   TEST_XRDB_CALLS=str(self.xrdb_calls),
                   TEST_XPROP_LINES=str(self.xprop_lines),
                   TEST_SCALE_BEFORE=before,
                   TEST_SCALE_AFTER=after if after is not None else before,
                   TEST_MONITOR_LINES=str(monitor_lines),
                   TEST_DPI_FIRST=dpi_first,
                   TEST_DPI_LAST=dpi_last,
                   SPACED_FRAME_SCALE_SETTLE_SECONDS="0.3")
        self.xprop_lines.write_text("".join(line + "\n" for line in xprop_lines),
                                    encoding="utf-8")
        self.proc = subprocess.Popen([str(self.watcher)], env=env,
                                     stdout=subprocess.DEVNULL,
                                     stderr=subprocess.PIPE)
        self.addCleanup(self._stop_watcher)
        # The fifo appears once the watcher has taken its lock and read the
        # baseline scale, so events sent from here on are never lost.
        fifo = self.runtime / "spaced-frame-scale-watch-_99.fifo"
        deadline = time.time() + 10
        while not fifo.exists() and time.time() < deadline:
            if self.proc.poll() is not None:
                self.fail(f"watcher exited early: {self.proc.stderr.read().decode()}")
            time.sleep(0.02)
        self.assertTrue(fifo.exists(), "watcher never started")

    def _stop_watcher(self):
        if self.proc is None:
            return
        if self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait(timeout=5)
        if self.proc.stderr is not None:
            self.proc.stderr.close()

    def log_text(self):
        return self.log.read_text(encoding="utf-8") if self.log.exists() else ""

    def wait_for_restart(self, timeout=10):
        deadline = time.time() + timeout
        while time.time() < deadline:
            if "decorator-restart" in self.log_text():
                return True
            time.sleep(0.05)
        return False

    def run_tool_at_scale(self, scale):
        export = self.home / ".local/share/themes"
        export.mkdir(parents=True, exist_ok=True)
        subprocess.run([str(FRAME_TOOL), "--home", str(self.home),
                        "--themes", str(THEME_ROOT), "--assets", str(ASSETS),
                        "--export-root", str(export), "--scale", str(scale)],
                       check=True)

    # -- the two directions the issue is about ------------------------------

    def test_scale_dropping_to_one_refreshes_the_frames(self):
        # Issue #493: a 2x session that drops to standard definition must not
        # keep the enlarged frames. The watcher re-runs the frame-scale tool
        # and restarts the decorator so Marco picks the cleared variants up.
        self.run_tool_at_scale(2)
        self.assertTrue((self.home / ".themes/Spaced-Hyprland/metacity-1"
                         / ".spaced-frame-scale").is_file())
        self.start_watcher(before="2", after="1")
        self.assertTrue(self.wait_for_restart(), self.log_text())
        self.assertFalse(list((self.home / ".themes").glob("Spaced-*")))
        # The Flatpak export (issue #478) is restored to the installed
        # unscaled frames, not left scaled.
        export = self.home / ".local/share/themes/Spaced-Hyprland/metacity-1"
        installed = (THEME_ROOT / "Spaced-Hyprland/metacity-1"
                     / "metacity-theme-3.xml").read_text(encoding="utf-8")
        self.assertEqual(installed,
                         (export / "metacity-theme-3.xml").read_text(encoding="utf-8"))
        self.assertFalse((export / "close_focused_normal.png").is_symlink())
        # Only the display supervisor is asked to refresh.
        self.assertIn("decorator-restart --refresh", self.log_text())
        self.assertIn("--export-root", self.log_text())
        self.assertNotIn("FORBIDDEN", self.log_text())

    def test_scale_rising_to_two_writes_the_frames(self):
        # Issue #478: a standard-definition session that switches to 2x must
        # grow the variants, in ~/.themes and in the Flatpak export.
        # The export tree exists on a real system (spaced-switch-theme owns
        # it); the tool only scales into it when it is there.
        (self.home / ".local/share/themes").mkdir(parents=True)
        self.start_watcher(before="1", after="2")
        self.assertTrue(self.wait_for_restart(), self.log_text())
        variant = self.home / ".themes/Spaced-Hyprland/metacity-1"
        text = (variant / "metacity-theme-3.xml").read_text(encoding="utf-8")
        self.assertIn('<distance name="button_width" value="72"/>', text)
        self.assertTrue((variant / ".spaced-frame-scale").is_file())
        glyph = variant / "close_focused_normal.png"
        self.assertTrue(glyph.is_symlink())
        self.assertEqual(glyph.resolve(),
                         (ASSETS / "Spaced-Hyprland/close_focused_normal.png").resolve())
        export = self.home / ".local/share/themes/Spaced-Hyprland/metacity-1"
        self.assertIn('<distance name="button_width" value="72"/>',
                      (export / "metacity-theme-3.xml").read_text(encoding="utf-8"))
        # The default Spaced Clear must be visible at the same scale from
        # both of Marco's theme lookup locations.
        for root in (self.home / ".themes", self.home / ".local/share/themes"):
            frame = root / "Spaced-Clear/metacity-1"
            self.assertIn('<distance name="button_width" value="72"/>',
                          (frame / "metacity-theme-3.xml").read_text())
            for action in ("close", "maximize", "minimize"):
                self.assertTrue((frame / f"{action}_focused_normal.png").is_file())
        self.assertIn("decorator-restart --refresh", self.log_text())
        self.assertNotIn("FORBIDDEN", self.log_text())

    # -- the event handling the watcher promises ----------------------------

    def test_xprop_is_a_direct_child_and_stops_on_logout(self):
        self._tool("xprop", """
echo "$PPID $$" > "$HOME/monitor-pids"
exec sleep 60
""")
        self.assert_direct_monitor()

    def test_scale_monitor_runs_without_a_resident_relay_shell(self):
        self._tool("gsettings", """
if [ "$1" = get ]; then echo 1; exit 0; fi
echo "$PPID $$" > "$HOME/monitor-pids"
exec sleep 60
""")
        self.assert_direct_monitor()

    def assert_direct_monitor(self):
        self.start_watcher()
        pids = self.home / "monitor-pids"
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and not (pids.exists() and pids.stat().st_size):
            time.sleep(0.02)
        parent, monitor = map(int, pids.read_text().split())
        self.assertEqual(parent, self.proc.pid)
        self._stop_watcher()
        self.assertFalse(Path(f"/proc/{monitor}").exists())

    def test_a_burst_of_events_is_acted_on_once(self):
        # Clicking through scales in Preferences fires several events a
        # second; the watcher must settle and apply the final scale once.
        self.start_watcher(
            before="1", after="2", monitor_lines=0,
            xprop_lines=('RESOURCE_MANAGER(STRING) = "*Xft.dpi:\\t192\\n"',) * 4
            + ('_NET_WM_NAME(UTF8_STRING) = "x"',))
        self.assertTrue(self.wait_for_restart(), self.log_text())
        time.sleep(0.6)  # would-be second actions land here, not later
        self.assertEqual(1, self.log_text().count("frame-scale "))
        self.assertEqual(1, self.log_text().count("decorator-restart"))
        self.assertNotIn("FORBIDDEN", self.log_text())

    def test_an_unchanged_scale_does_nothing(self):
        # The watcher follows the effective scale, not every X event: a
        # RESOURCE_MANAGER change that leaves the scale alone is ignored.
        self.run_tool_at_scale(2)
        self.start_watcher(before="2", after="2")
        time.sleep(1.0)
        self.assertEqual("", self.log_text())
        self.assertTrue((self.home / ".themes/Spaced-Hyprland/metacity-1"
                         / ".spaced-frame-scale").is_file())

    def test_duplicate_dpi_uses_first_valid_value_for_dock_and_frames(self):
        self._tool("gsettings", "echo 'uint32 0'")
        self._tool("xrdb", "printf 'Xft.dpi: invalid\\nXft.dpi: 192.0\\nXft.dpi: 96\\n'")
        dock = OVERLAY / "usr/lib/spaced-linux/spaced-dock-supervise"
        for path, name in ((WATCHER_SRC, "effective_scale"), (dock, "scale_factor")):
            with self.subTest(name=name):
                source = path.read_text()
                start = source.index(name + "() {")
                function = source[start:source.index("\n}", start) + 2]
                result = subprocess.run(["bash" if path == WATCHER_SRC else "sh",
                                         "-uc", function + "\n" + name],
                                        env=dict(os.environ, PATH=f"{self.bin}:{os.environ['PATH']}"),
                                        text=True, capture_output=True)
                self.assertEqual(result.stdout.strip(), "2", result.stderr)

    def test_failed_refresh_retries_on_next_event_at_same_scale(self):
        self._tool("spaced-window-frame-scale", """
if [ ! -e "$TEST_LOG" ]; then
    echo failed >> "$TEST_LOG"
    exit 1
fi
echo succeeded >> "$TEST_LOG"
""")
        self.start_watcher(before="2", after="1")
        deadline = time.monotonic() + 5
        while "failed" not in self.log_text() and time.monotonic() < deadline:
            time.sleep(0.02)
        self.assertIn("failed", self.log_text())
        fifo = self.runtime / "spaced-frame-scale-watch-_99.fifo"
        with fifo.open("w") as stream:
            stream.write("retry\n")
        self.assertTrue(self.wait_for_restart(timeout=5))
        self.assertEqual(self.log_text().splitlines(),
                         ["failed", "succeeded", "decorator-restart --refresh"])

    def test_the_auto_scale_follows_xft_dpi(self):
        # With window-scaling-factor on auto (0) the effective scale is
        # Xft.dpi/96, which is what a resolution change moves; the watcher
        # must react to that too.
        self.run_tool_at_scale(2)
        self.start_watcher(before="0", after="0", dpi_first="192", dpi_last="96")
        self.assertTrue(self.wait_for_restart(), self.log_text())
        self.assertFalse(list((self.home / ".themes").glob("Spaced-*")))
        self.assertNotIn("FORBIDDEN", self.log_text())

    def test_it_never_writes_a_setting(self):
        # The user's explicit scale choice must never be fought: the watcher
        # only reads. (Every other behaviour test also greps for FORBIDDEN;
        # this one runs the full transition and checks the gsettings stub
        # was never asked to set.)
        self.start_watcher(before="1", after="2")
        self.assertTrue(self.wait_for_restart(), self.log_text())
        time.sleep(0.6)
        self.assertNotIn("FORBIDDEN", self.log_text())
        self.assertIn("frame-scale", self.log_text())

    def test_rerunning_the_tool_does_not_accumulate_variants(self):
        # Task step 3: the variants are marker-managed at fixed paths, so a
        # second run at the same scale rewrites them in place.
        self.run_tool_at_scale(2)
        first = sorted(p.name for p in (self.home / ".themes").iterdir())
        self.run_tool_at_scale(2)
        self.assertEqual(first, sorted(p.name for p in (self.home / ".themes").iterdir()))
        self.assertTrue((self.home / ".themes/Spaced-Hyprland/metacity-1"
                         / ".spaced-frame-scale").is_file())


class FrameScaleWatchPackagingTests(unittest.TestCase):
    def test_the_watcher_is_executable_and_event_driven(self):
        self.assertTrue(WATCHER_SRC.stat().st_mode & 0o111)
        text = WATCHER_SRC.read_text(encoding="utf-8")
        # Both triggers are present and nothing polls.
        self.assertIn("gsettings monitor org.mate.interface "
                      "window-scaling-factor", text)
        self.assertIn("xprop -root -spy -len 1 RESOURCE_MANAGER", text)
        self.assertIn('read -r -u 3 -t "$SETTLE_SECONDS"', text)
        # The singleton lock and the no-orphan cleanup.
        self.assertIn("flock -n 8", text)
        self.assertIn("pkill -P", text)
        # It re-runs the frame tool with the Flatpak export and restarts the
        # decorator, and never writes a setting.
        self.assertIn("spaced-window-frame-scale", text)
        self.assertIn("--export-root", text)
        self.assertIn("spaced-window-decorator", text)
        self.assertNotIn("gsettings set", text)

    def test_the_autostart_entry_ships(self):
        self.assertTrue(AUTOSTART.is_file())
        text = AUTOSTART.read_text(encoding="utf-8")
        self.assertRegex(text, r"(?m)^Exec=(setpriv --pdeathsig TERM )?/usr/local/bin/spaced-frame-scale-watch$")
        self.assertIn("OnlyShowIn=MATE;", text)
        self.assertIn("NoDisplay=true", text)
        builder = (ROOT / "scripts/iso/build-local-packages.sh").read_text(
            encoding="utf-8")
        self.assertIn("etc/xdg/autostart/spaced-frame-scale-watch.desktop",
                      builder)


if __name__ == "__main__":
    unittest.main()