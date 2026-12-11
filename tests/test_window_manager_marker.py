"""a02-12: the "no Compiz" dialog marker lifecycle in spaced-window-manager.

The marker keys on the session boot id (not the parent PID), lives in
XDG_RUNTIME_DIR or the per-user state directory (never bare /tmp), suppresses a
component restarted while the first dialog loop still lives, and is removed
when the loop ends so the next login shows the dialog again.

The harness copies tests/test_desktop_reliability.py WindowManagerNoticeTests
with two adjustments: rm/mkdir/chmod/sleep join the isolated PATH (the marker
lifecycle itself shells out to rm, mkdir and chmod), and mate-terminal exits 1
so each dialog offer is 2 s apart (the a02-5 backoff) - a tight spin would
race the suppression count. Stubs only: no compiz, zenity or window manager
ever runs for real, and mate-session-save is never called for real.
"""
import os
import shutil
import stat
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BIN = ROOT / 'overlays/usr/local/bin'


class WindowMarkerLifecycleTests(unittest.TestCase):
    SENTINEL_GLOB = 'spaced-window-manager-no-compiz-*'

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.state = Path(self.temp.name)
        self.bindir = self.state / 'bin'
        self.bindir.mkdir()
        # An isolated PATH: the helpers the notice path shells out to, plus
        # the tools the a02-12 marker lifecycle uses (rm, mkdir, chmod) and
        # sleep for the a02-5 backoff.
        for tool in ('timeout', 'grep', 'tr', 'id', 'rm', 'mkdir', 'chmod', 'sleep'):
            target = shutil.which(tool)
            self.assertIsNotNone(target, tool)
            os.symlink(target, self.bindir / tool)
        self.env = dict(os.environ, HOME=str(self.state),
                        XDG_RUNTIME_DIR=str(self.state),
                        DISPLAY=':spaced-test', TEST_STATE=str(self.state),
                        PATH=str(self.bindir))
        self.stub('logger', 'printf "%s\\n" "$*" >> "$TEST_STATE/logger-calls"')
        self.stub('glxinfo', "printf 'direct rendering: No\\nOpenGL renderer string: llvmpipe\\n'")
        self.stub('zenity', 'printf "%s\\n" "$*" | tr "\\n" "|" >> "$TEST_STATE/zenity-calls"\n'
                              'echo >> "$TEST_STATE/zenity-calls"\n'
                              '# ZENITY_STATUS lists one exit status per call, e.g. "1,0";\n'
                              '# calls beyond the list answer 0 (Log Out).\n'
                              'IFS=, read -ra answers <<< "${ZENITY_STATUS:-0}"\n'
                              'mapfile -t seen < "$TEST_STATE/zenity-calls"\n'
                              'exit "${answers[${#seen[@]}-1]:-0}"')
        self.stub('mate-session-save', 'printf "%s\\n" "$*" >> "$TEST_STATE/logout-calls"')
        # Exits 1 like both GTK helpers on a dying X server: the loop backs
        # off 2 s between offers, which keeps the suppression count race-free.
        self.stub('mate-terminal',
                  'printf "%s\\n" "$*" >> "$TEST_STATE/terminal-calls"\nexit 1')
        for fallback in ('marco', 'metacity', 'mutter', 'openbox', 'xfwm4'):
            self.stub(fallback, 'printf "%s\\n" "$*" >> "$TEST_STATE/fallback-calls"')
        self.stub('compiz', 'printf invoked >> "$TEST_STATE/compiz-calls"')

    def stub(self, name, body):
        path = self.bindir / name
        path.write_text('#!/bin/bash\n' + body + '\n')
        path.chmod(0o755)

    def run_manager(self, extra=None, timeout=10):
        env = dict(self.env)
        if extra:
            env.update(extra)
        return subprocess.run([str(BIN / 'spaced-window-manager')], env=env,
                              capture_output=True, text=True, timeout=timeout)

    def run_manager_killed(self, extra=None, kill_after=2):
        """Run the manager under `timeout` so a live dialog loop is killed
        mid-loop (the marker stays behind, as the session manager would see
        a component killed while its loop still lives)."""
        timeout = shutil.which('timeout')
        self.assertIsNotNone(timeout)
        env = dict(self.env)
        if extra:
            env.update(extra)
        return subprocess.run([timeout, str(kill_after),
                               str(BIN / 'spaced-window-manager')],
                              env=env, capture_output=True, text=True,
                              timeout=kill_after + 8)

    def calls(self, name):
        path = self.state / name
        return path.read_text().splitlines() if path.exists() else []

    def markers(self):
        return list(self.state.glob(self.SENTINEL_GLOB))

    def reap(self, proc):
        # The first instance dies at its own `timeout` mark (which kills the
        # script); never signal `timeout` itself, or the script could orphan.
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)

    def test_restart_during_the_dialog_is_suppressed(self):
        # a02-12: a component restarted while the first dialog loop still
        # lives shares the boot-id key and is suppressed: no extra zenity
        # call, and the sentinel stays exactly one.
        # Six answers keep the terminal-choice loop alive until the timeout
        # kill (one answer would fall out of range and answer Log Out).
        first = subprocess.Popen(
            [shutil.which('timeout'), '3', str(BIN / 'spaced-window-manager')],
            env=dict(self.env, ZENITY_STATUS='1,1,1,1,1,1'),
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(self.reap, first)
        deadline = time.monotonic() + 5
        while not self.markers():
            self.assertLess(time.monotonic(), deadline,
                            'the sentinel never appeared')
            time.sleep(0.05)
        # Wait for the first offer, then let the stub finish writing it: the
        # next offer from the first instance is 2 s away (the a02-5 backoff),
        # so the count below is stable across the second run.
        deadline = time.monotonic() + 5
        while not (self.state / 'zenity-calls').exists():
            self.assertLess(time.monotonic(), deadline,
                            'the dialog was never offered')
            time.sleep(0.05)
        time.sleep(0.15)
        self.assertEqual(len(self.markers()), 1)
        before = len(self.calls('zenity-calls'))
        self.assertGreaterEqual(before, 1)
        second = self.run_manager_killed({'ZENITY_STATUS': '1'}, kill_after=2)
        # Suppressed: the notice path returns 1 at once instead of spinning
        # the dialog loop (which would end in the timeout kill, rc 124).
        self.assertEqual(second.returncode, 1, second.stderr)
        self.assertEqual(len(self.calls('zenity-calls')), before)
        self.assertEqual(len(self.markers()), 1)

    def test_marker_key_is_the_boot_id(self):
        # a02-12: the key is the boot id, so a restarted component in the
        # same boot shares it while the next boot starts clean - not the
        # parent PID of the runner.
        boot_id = Path('/proc/sys/kernel/random/boot_id').read_text().strip()
        self.assertTrue(boot_id)
        # ZENITY_STATUS=1 keeps the loop alive; the timeout kill leaves the
        # marker behind so its name can be checked.
        result = self.run_manager_killed({'ZENITY_STATUS': '1'}, kill_after=2)
        self.assertEqual(result.returncode, 124, result.stderr)
        markers = self.markers()
        self.assertEqual(len(markers), 1)
        expected = f'spaced-window-manager-no-compiz-{os.getuid()}-{boot_id}'
        # The exact name proves both halves: the key ends in the boot id, and
        # the runner's PID cannot appear there (an exact match subsumes it).
        self.assertEqual(markers[0].name, expected)

    def test_without_xdg_runtime_dir_the_marker_uses_the_state_directory(self):
        # a02-12: no bare /tmp. With XDG_RUNTIME_DIR unset the marker lands
        # in the per-user state directory (mode 700), or under $XDG_STATE_HOME
        # when that is set.
        env = dict(self.env, ZENITY_STATUS='1')
        env.pop('XDG_RUNTIME_DIR')
        env.pop('XDG_STATE_HOME', None)
        timeout = shutil.which('timeout')
        self.assertIsNotNone(timeout)
        tmp_before = set(Path('/tmp').glob(self.SENTINEL_GLOB))
        result = subprocess.run([timeout, '2', str(BIN / 'spaced-window-manager')],
                                env=env, capture_output=True, text=True, timeout=10)
        self.assertNotEqual(result.returncode, 0)
        state_dir = self.state / '.local/state' / 'spaced-window-manager'
        self.assertEqual(len(list(state_dir.glob(self.SENTINEL_GLOB))), 1)
        self.assertEqual(stat.S_IMODE(state_dir.stat().st_mode), 0o700)
        # Nothing new appeared in bare /tmp (checked by prefix only, never by
        # walking the whole shared /tmp).
        self.assertEqual(set(Path('/tmp').glob(self.SENTINEL_GLOB)), tmp_before)

        # $XDG_STATE_HOME overrides the location. Reset the shared call log
        # first: the zenity stub indexes its answers by total calls, and the
        # first run already logged one (same reset the stock harness does
        # between subtests).
        (self.state / 'zenity-calls').unlink(missing_ok=True)
        alt = self.state / 'xdg-state'
        env2 = dict(env, XDG_STATE_HOME=str(alt))
        result2 = subprocess.run([timeout, '2', str(BIN / 'spaced-window-manager')],
                                 env=env2, capture_output=True, text=True, timeout=10)
        self.assertNotEqual(result2.returncode, 0)
        alt_dir = alt / 'spaced-window-manager'
        self.assertEqual(len(list(alt_dir.glob(self.SENTINEL_GLOB))), 1)
        self.assertEqual(stat.S_IMODE(alt_dir.stat().st_mode), 0o700)
        self.assertEqual(set(Path('/tmp').glob(self.SENTINEL_GLOB)), tmp_before)

    def test_zenity_death_leaves_no_marker_and_the_next_run_shows_it_again(self):
        # a02-12: the marker ends with the loop. A zenity-death run (X went
        # away) breaks the loop and removes the marker, so the following run
        # shows the dialog again.
        first = self.run_manager({'ZENITY_STATUS': '5'})
        self.assertNotEqual(first.returncode, 0)
        self.assertEqual(len(self.markers()), 0)
        second = self.run_manager({'ZENITY_STATUS': '5'})
        self.assertNotEqual(second.returncode, 0)
        self.assertEqual(len(self.calls('zenity-calls')), 2)
        self.assertEqual(len(self.markers()), 0)


if __name__ == '__main__':
    unittest.main()