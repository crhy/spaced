"""Display policy regressions without a live X server or session bus."""
import os
from pathlib import Path
import signal
import subprocess
import tempfile
import time
import unittest


ROOT = Path(__file__).resolve().parents[1]
BIN = ROOT / 'overlays/usr/local/bin'


class DisplayPolicyTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.state = Path(self.temp.name)
        self.fakebin = self.state / 'bin'
        self.fakebin.mkdir()
        self.config = self.state / 'config'
        self.saved = self.config / 'spaced/screensaver-idle-activation'
        self.env = dict(os.environ, HOME=str(self.state),
                        XDG_CONFIG_HOME=str(self.config), DISPLAY=':spaced-test',
                        TEST_STATE=str(self.state),
                        PATH=f'{self.fakebin}:/usr/bin:/bin')
        self.write('schemas', 'org.mate.power-manager\norg.mate.screensaver\n')
        self.write('timeout', 'uint32 0\n')
        self.write('idle', 'true\n')
        self.command('xrandr', 'exit 0')
        self.command('xset', 'printf "%s\\n" "$*" >> "$TEST_STATE/xset-writes"')
        self.command('gsettings', '''case "$1" in
  list-schemas) cat "$TEST_STATE/schemas" ;;
  get)
    [ ! -e "$TEST_STATE/get-failure" ] || exit 1
    case "$2 $3" in
      "org.mate.power-manager sleep-display-"*) cat "$TEST_STATE/timeout" ;;
      "org.mate.screensaver idle-activation-enabled") cat "$TEST_STATE/idle" ;;
      *) exit 1 ;;
    esac ;;
  set)
    printf '%s\\n' "$*" >> "$TEST_STATE/settings-writes"
    [ ! -e "$TEST_STATE/set-failure" ] || exit 1
    [ "$2 $3" = 'org.mate.screensaver idle-activation-enabled' ] || exit 1
    printf '%s\\n' "$4" > "$TEST_STATE/idle" ;;
  *) exit 1 ;;
esac''')

    def write(self, name, value):
        (self.state / name).write_text(value)

    def command(self, name, body):
        executable = self.fakebin / name
        executable.write_text(f'#!/bin/bash\n{body}\n')
        executable.chmod(0o755)

    def run_helper(self, name='spaced-display-repair', args=()):
        result = subprocess.run([str(BIN / name), *args], env=self.env,
                                capture_output=True, text=True, timeout=5)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result

    def run_transition(self, prev, new):
        return self.run_helper(args=['--screensaver-transition', str(prev), str(new)])

    def writes(self, name='settings-writes'):
        path = self.state / name
        return path.read_text().splitlines() if path.exists() else []

    def test_never_startup_leaves_idle_alone_but_reapplies_dpms(self):
        # Issue #219: the login/periodic run must never flip the checkbox.
        self.run_helper()
        self.assertEqual(self.writes(), [])
        self.assertFalse(self.saved.exists())
        self.assertEqual(self.writes('xset-writes'), ['-dpms', 's off', 's noblank'])

    def test_never_periodic_run_keeps_user_enabled_idle(self):
        # Issue #219: ticking the box while display sleep is Never sticks.
        self.write('idle', 'true\n')
        self.run_helper()
        self.run_helper()
        self.assertEqual((self.state / 'idle').read_text(), 'true\n')
        self.assertEqual(self.writes(), [])
        self.assertFalse(self.saved.exists())

    def test_timeout_to_never_transition_disables_and_remembers(self):
        self.run_transition(1800, 0)
        self.assertEqual(self.writes(), ['set org.mate.screensaver idle-activation-enabled false'])
        self.assertEqual(self.saved.read_text(), 'true\n')
        self.assertEqual((self.state / 'idle').read_text(), 'false\n')

    def test_never_to_timeout_transition_restores_and_clears(self):
        self.run_transition(1800, 0)
        self.write('timeout', '1800\n')
        self.run_transition(0, 1800)
        self.assertEqual(self.writes(), [
            'set org.mate.screensaver idle-activation-enabled false',
            'set org.mate.screensaver idle-activation-enabled true'])
        self.assertFalse(self.saved.exists())
        self.assertEqual((self.state / 'idle').read_text(), 'true\n')

    def test_user_reenabled_idle_survives_periodic_run_and_discards_state(self):
        # Timeout -> Never remembers, the user ticks the box back on while
        # still on Never, then a periodic/startup run must leave it on and
        # drop the stale marker so a later switch does not flip it.
        self.run_transition(1800, 0)
        self.write('idle', 'true\n')
        self.write('timeout', 'uint32 0\n')
        self.run_helper()
        self.assertEqual((self.state / 'idle').read_text(), 'true\n')
        self.assertEqual(self.writes(), [
            'set org.mate.screensaver idle-activation-enabled false'])
        self.assertFalse(self.saved.exists())

    def test_never_to_timeout_with_already_true_discards_without_write(self):
        self.run_transition(1800, 0)
        self.write('idle', 'true\n')
        self.run_transition(0, 1800)
        self.assertEqual(self.writes(), [
            'set org.mate.screensaver idle-activation-enabled false'])
        self.assertFalse(self.saved.exists())

    def test_same_value_transition_is_noop(self):
        for prev, new in [('0', '0'), ('1800', '1800'), ('1800', '900')]:
            with self.subTest(prev=prev, new=new):
                (self.state / 'settings-writes').unlink(missing_ok=True)
                if self.saved.exists():
                    self.saved.unlink()
                self.run_transition(prev, new)
                self.assertEqual(self.writes(), [])
                self.assertFalse(self.saved.exists())

    def test_repeated_login_never_touches_idle(self):
        self.run_helper()
        self.run_helper()
        self.assertFalse(self.saved.exists())
        self.assertEqual(self.writes(), [])
        self.write('timeout', '1800\n')
        self.run_helper()
        self.run_helper()
        self.assertFalse(self.saved.exists())
        self.assertEqual(self.writes(), [])
        self.assertEqual(self.writes('xset-writes')[-2:], ['+dpms', '+dpms'])

    def test_previously_disabled_idle_stays_disabled(self):
        self.write('idle', 'false\n')
        self.run_helper()
        self.write('timeout', 'uint32 1800\n')
        self.run_helper()
        self.assertFalse(self.saved.exists())
        self.assertEqual(self.writes(), [])

    def test_positive_timeout_without_saved_state_preserves_screensaver(self):
        self.write('timeout', 'uint32 1800\n')
        self.run_helper()
        self.assertEqual(self.writes(), [])
        self.assertEqual(self.writes('xset-writes'), ['+dpms'])

    def test_missing_screensaver_schema_still_applies_dpms(self):
        self.write('schemas', 'org.mate.power-manager\n')
        self.run_helper()
        self.assertEqual(self.writes(), [])
        self.assertFalse(self.saved.exists())
        self.assertEqual(self.writes('xset-writes'), ['-dpms', 's off', 's noblank'])

    def test_invalid_timeout_never_disables_idle_or_dpms(self):
        for value in ['', 'unknown', 'uint32 bogus', '-1', 'uint32 0 garbage']:
            with self.subTest(value=value):
                self.write('timeout', value)
                self.run_helper()
                self.assertEqual(self.writes(), [])
                self.assertEqual(self.writes('xset-writes'), [])

    def test_failed_settings_read_is_not_treated_as_never(self):
        self.write('get-failure', '')
        self.run_helper()
        self.assertEqual(self.writes(), [])
        self.assertEqual(self.writes('xset-writes'), [])

    def test_invalid_idle_preference_is_not_overwritten(self):
        self.write('idle', 'unavailable\n')
        self.run_helper()
        self.assertEqual(self.writes(), [])
        self.assertFalse(self.saved.exists())

    def test_failed_state_save_does_not_disable_idle(self):
        self.saved.mkdir(parents=True)
        self.run_helper()
        self.assertEqual(self.writes(), [])

    def test_failed_restore_retains_state_for_retry(self):
        self.run_transition(1800, 0)
        self.write('set-failure', '')
        self.run_transition(0, 1800)
        self.assertEqual(self.saved.read_text(), 'true\n')
        (self.state / 'set-failure').unlink()
        self.run_transition(0, 1800)
        self.assertFalse(self.saved.exists())
        self.assertEqual((self.state / 'idle').read_text(), 'true\n')

    def test_invalid_transition_values_do_nothing(self):
        for prev, new in [('', '0'), ('0', ''), ('bogus', '0'), ('0', 'bogus'),
                          ('', ''), ('unknown', '1800')]:
            with self.subTest(prev=prev, new=new):
                (self.state / 'settings-writes').unlink(missing_ok=True)
                if self.saved.exists():
                    self.saved.unlink()
                self.run_transition(prev, new)
                self.assertEqual(self.writes(), [])
                self.assertFalse(self.saved.exists())

    def test_invalid_saved_preference_cannot_enable_idle(self):
        self.saved.parent.mkdir(parents=True)
        self.saved.write_text('not-a-boolean\n')
        self.write('idle', 'false\n')
        self.write('timeout', '1800\n')
        self.run_helper()
        self.assertEqual(self.writes(), [])

    def test_watch_mode_applies_a_real_transition_from_the_monitor(self):
        # Run the watcher against a fake gsettings monitor: a spurious line
        # (timeout unchanged) only re-applies DPMS, and a real 1800 -> 0 change
        # disables idle activation and remembers it was on.
        self.command('gsettings', '''case "$1" in
  list-schemas) cat "$TEST_STATE/schemas" ;;
  get)
    case "$2 $3" in
      "org.mate.power-manager sleep-display-battery") echo 0 ;;
      "org.mate.power-manager sleep-display-ac") cat "$TEST_STATE/timeout" ;;
      "org.mate.screensaver idle-activation-enabled") cat "$TEST_STATE/idle" ;;
      *) exit 1 ;;
    esac ;;
  set)
    printf '%s\\n' "$*" >> "$TEST_STATE/settings-writes"
    [ "$2 $3" = 'org.mate.screensaver idle-activation-enabled' ] || exit 1
    printf '%s\\n' "$4" > "$TEST_STATE/idle" ;;
  *) exit 1 ;;
esac''')
        # #646: one dconf watch carries the power-manager and screensaver keys.
        self.command('dconf', '''[ "$1" = watch ] || exit 1
printf '/org/mate/power-manager/sleep-display-battery\\n  uint32 0\\n\\n'
printf '/org/mate/power-manager/sleep-display-ac\\n  uint32 1800\\n\\n'
printf '/org/mate/power-manager/sleep-computer-ac\\n  uint32 0\\n\\n'
printf '/org/mate/screensaver/idle-activation-enabled\\n  true\\n\\n'
while [ ! -e "$TEST_STATE/ac-emit" ]; do sleep 0.05; done
printf '/org/mate/power-manager/sleep-display-ac\\n  uint32 0\\n\\n'
exec sleep 300''')
        self.command('gdbus', 'exec sleep 300')
        self.write('timeout', '1800\n')
        self.write('idle', 'true\n')
        self.write('schemas', 'org.mate.power-manager\norg.mate.screensaver\n')
        watcher = subprocess.Popen([str(BIN / 'spaced-display-repair'), '--watch'],
                                   env=self.env, stdout=subprocess.DEVNULL,
                                   stderr=subprocess.DEVNULL, start_new_session=True)
        self.addCleanup(self.stop_watcher, watcher)
        # Login and both unchanged timeouts each reapply DPMS once. Ignore
        # extra screensaver commands on hosts currently running on battery.
        def dpms_count():
            return sum(line in ('+dpms', '-dpms') for line in self.writes('xset-writes'))

        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and dpms_count() < 3:
            time.sleep(0.05)
        self.assertEqual(dpms_count(), 3)
        self.assertEqual(self.writes(), [], 'a spurious monitor line must not change idle')
        # A real change 1800 -> 0: poke the monitor and expect the transition.
        self.write('timeout', '0\n')
        (self.state / 'ac-emit').touch()
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and not self.writes():
            time.sleep(0.05)
        self.assertEqual(self.writes(),
                         ['set org.mate.screensaver idle-activation-enabled false'])
        self.assertEqual((self.state / 'idle').read_text(), 'false\n')
        self.assertEqual(self.saved.read_text(), 'true\n')

    def monitor_pids(self):
        path = self.state / 'monitor-pids'
        if not path.exists():
            return []
        return [int(line) for line in path.read_text().split()]

    def live_pids(self, pids):
        return [pid for pid in pids if Path(f'/proc/{pid}').is_dir()]

    def stop_watcher(self, watcher):
        # Tear down by PID only: the watcher's own cleanup should have done it,
        # and a failing test must not leave monitors behind on this machine.
        for pid in self.monitor_pids():
            try:
                os.kill(pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass
        try:
            os.killpg(watcher.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass
        try:
            watcher.wait(timeout=5)
        except subprocess.TimeoutExpired:
            pass

    def test_unlock_monitor_is_direct_and_repairs_only_on_unlock(self):
        self.write('schemas', '')
        self.command('xrandr', 'echo probe >> "$TEST_STATE/probes"')
        self.command('gdbus', """echo "$PPID" > "$TEST_STATE/bus-parent"
echo 'org.mate.ScreenSaver.ActiveChanged (true,)'
echo 'org.mate.ScreenSaver.ActiveChanged (false,)'""")
        watcher = subprocess.Popen([str(BIN / 'spaced-display-repair'), '--watch'],
                                   env=self.env, start_new_session=True)
        self.addCleanup(self.stop_watcher, watcher)
        self.assertEqual(watcher.wait(timeout=5), 0)
        self.assertEqual(self.writes('probes'), ['probe', 'probe'])
        self.assertEqual(self.writes('bus-parent'), [str(watcher.pid)])

    def test_watch_mode_cleanup_ends_its_monitor_children(self):
        # Logout must not leave the gsettings/gdbus monitors that the watchers
        # forked holding a session-bus connection: the cleanup kills the
        # children (pkill -P) before the watcher leaders, as spaced-theme-monitor
        # does.
        self.command('gsettings', '''case "$1" in
  list-schemas) cat "$TEST_STATE/schemas" ;;
  get)
    case "$2 $3" in
      "org.mate.power-manager sleep-display-"*) cat "$TEST_STATE/timeout" ;;
      "org.mate.screensaver idle-activation-enabled") cat "$TEST_STATE/idle" ;;
      *) exit 1 ;;
    esac ;;
  *) exit 1 ;;
esac''')
        self.command('dconf', '''[ "$1" = watch ] || exit 1
printf '%s\\n' "$$" >> "$TEST_STATE/monitor-pids"
exec sleep 300''')
        self.command('gdbus', '''case "$1" in
  monitor)
    printf '%s\\n' "$$" >> "$TEST_STATE/monitor-pids"
    exec sleep 300 ;;
  *) exit 0 ;;
esac''')
        watcher = subprocess.Popen([str(BIN / 'spaced-display-repair'), '--watch'],
                                   env=self.env, stdout=subprocess.DEVNULL,
                                   stderr=subprocess.DEVNULL,
                                   start_new_session=True)
        self.addCleanup(self.stop_watcher, watcher)
        # #646: one dconf watch for both settings, one gdbus monitor.
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and len(self.monitor_pids()) < 2:
            time.sleep(0.1)
        time.sleep(0.5)  # a third monitor would have started by now
        started = self.monitor_pids()
        self.assertEqual(len(started), 2, 'expected one settings watch and one bus monitor')
        watcher.send_signal(signal.SIGTERM)
        watcher.wait(timeout=5)
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline and self.live_pids(started):
            time.sleep(0.1)
        self.assertEqual(self.live_pids(started), [],
                         'stopping the watcher left a gsettings/gdbus monitor alive')

    def start_deadline_watcher(self, monitor, clock=None):
        # Exercise the real loop with a two-second interval, without adding a
        # production environment override or making every check take minutes.
        source = (BIN / 'spaced-display-repair').read_text()
        self.assertEqual(source.count('policy_interval_cs=30000'), 1)
        source = source.replace('policy_interval_cs=30000', 'policy_interval_cs=200')
        if clock is not None:
            source = source.replace('< /proc/uptime', f'< "{clock}"')
        executable = self.state / 'display-repair'
        executable.write_text(source)
        executable.chmod(0o755)
        self.command('xset', '''if [ "$1" = -dpms ]; then
    read -r uptime _ < /proc/uptime
    echo disabled > "$TEST_STATE/dpms"
    echo "$uptime" >> "$TEST_STATE/reconcile-times"  # last: the tests wait for it
fi''')
        self.command('xrandr', 'echo probe >> "$TEST_STATE/probes"')
        self.command('gdbus', monitor)
        watcher = subprocess.Popen([str(executable), '--watch'], env=self.env,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                                   text=True, start_new_session=True)
        self.addCleanup(watcher.stderr.close)
        self.addCleanup(self.stop_watcher, watcher)
        return watcher

    def wait_for_writes(self, name, count, timeout=7):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if len(self.writes(name)) >= count:
                return self.writes(name)
            time.sleep(0.01)
        self.fail(f'expected {count} lines in {name}, got {self.writes(name)}')

    def check_periodic_deadline(self, monitor):
        watcher = self.start_deadline_watcher(monitor)
        self.wait_for_writes('reconcile-times', 1)
        # Model a driver restoring DPMS after hotplug without a settings change.
        self.write('dpms', 'enabled\n')
        times = list(map(float, self.wait_for_writes('reconcile-times', 3)))
        self.assertIsNone(watcher.poll(), 'the event monitor must remain alive')
        for earlier, later in zip(times, times[1:]):
            self.assertGreaterEqual(later - earlier, 1.99)
            self.assertLessEqual(later - earlier, 3.0,
                                 'repair missed its deadline by more than one second')
        self.assertEqual((self.state / 'dpms').read_text(), 'disabled\n')
        self.assertEqual(self.writes(), [], 'periodic repair changed user settings')
        self.assertEqual(self.writes('probes'), ['probe'])

    def portal_watcher(self, healthy):
        # #654: the document portal check runs in this loop; the guard is
        # only called to repair. Short interval and fake paths for the test.
        runtime = self.state / 'runtime'
        (runtime / 'doc').mkdir(parents=True)
        mounts = self.state / 'mounts'
        line = f'portal {runtime}/doc fuse.portal rw 0 0\n' if healthy else ''
        mounts.write_text('proc /proc proc rw 0 0\n' + line)
        guard = self.fakebin / 'portal-guard'
        guard.write_text('#!/bin/bash\necho "$1" >> "$TEST_STATE/portal-repairs"\n')
        guard.chmod(0o755)
        source = (BIN / 'spaced-display-repair').read_text()
        for old, new in (('portal_interval_cs=1500', 'portal_interval_cs=20'),
                         ('portal_guard=/usr/lib/spaced-linux/spaced-portal-guard', f'portal_guard={guard}'),
                         ('portal_mounts=/proc/self/mounts', f'portal_mounts={mounts}')):
            self.assertEqual(source.count(old), 1)
            source = source.replace(old, new)
        executable = self.state / 'display-repair-portal'
        executable.write_text(source)
        executable.chmod(0o755)
        self.command('gdbus', 'exec sleep 300')
        env = dict(self.env, XDG_RUNTIME_DIR=str(runtime))
        watcher = subprocess.Popen([str(executable), '--watch'], env=env,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                                   text=True, start_new_session=True)
        self.addCleanup(watcher.stderr.close)
        self.addCleanup(self.stop_watcher, watcher)
        return watcher

    def test_a_lost_portal_mount_is_repaired_from_this_loop(self):
        watcher = self.portal_watcher(healthy=False)
        repairs = self.wait_for_writes('portal-repairs', 2)
        self.assertEqual(set(repairs), {'--repair'})
        self.assertIsNone(watcher.poll())

    def test_a_healthy_portal_mount_runs_nothing(self):
        watcher = self.portal_watcher(healthy=True)
        time.sleep(1.0)
        self.assertEqual(self.writes('portal-repairs'), [])
        self.assertIsNone(watcher.poll())

    def test_deadline_repeats_on_a_quiet_bus(self):
        self.check_periodic_deadline('exec sleep 300')

    def test_event_flood_cannot_starve_the_deadline(self):
        self.check_periodic_deadline('''while :; do
    printf '%s\\n' 'org.mate.ScreenSaver.ActiveChanged (true,)'
done''')

    def test_unlock_split_across_a_timeout_is_not_lost(self):
        self.start_deadline_watcher('''printf '%s' 'org.mate.ScreenSaver.ActiveChanged (fa'
sleep 2.5
printf '%s\\n' 'lse,)'
exec sleep 300''')
        self.wait_for_writes('probes', 2)
        self.wait_for_writes('reconcile-times', 3)
        self.assertEqual(self.writes('probes'), ['probe', 'probe'])

    def test_resume_elapsed_uptime_is_reconciled_on_next_event(self):
        # Suspend advances Linux uptime even though no bus events are read.
        # Model that advance without touching the host clock or session.
        clock = self.state / 'uptime'
        clock.write_text('1000.00 0.00\n')
        self.start_deadline_watcher('''echo ready > "$TEST_STATE/bus-ready"
while [ ! -e "$TEST_STATE/resumed" ]; do sleep 0.01; done
echo 'org.mate.ScreenSaver.ActiveChanged (true,)'
exec sleep 300''', clock=clock)
        self.wait_for_writes('bus-ready', 1)
        self.write('dpms', 'enabled\n')
        clock.write_text('1301.00 0.00\n')
        started = time.monotonic()
        (self.state / 'resumed').touch()
        self.wait_for_writes('reconcile-times', 2, timeout=1)
        self.assertLess(time.monotonic() - started, 1)
        self.assertEqual((self.state / 'dpms').read_text(), 'disabled\n')

    def test_deadline_read_still_exits_on_bus_eof(self):
        watcher = self.start_deadline_watcher('exit 0')
        self.assertEqual(watcher.wait(timeout=5), 0, watcher.stderr.read())
        self.assertEqual(len(self.writes('reconcile-times')), 1)

    def test_first_login_does_not_override_auto_or_explicit_scaling(self):
        self.command('python3', 'exit 0')
        self.command('xdpyinfo', 'echo invoked >> "$TEST_STATE/dpi-reads"; echo "resolution: 96x96 dots per inch"')
        self.write('schemas', 'org.mate.interface\n')
        marker = self.state / '.config/spaced/first-login-repair-v5'
        for value in ['0', '1', '2']:
            with self.subTest(scale=value):
                self.write('scale', value)
                self.run_helper('spaced-first-login-repair')
                self.assertEqual((self.state / 'scale').read_text(), value)
                self.assertEqual(self.writes(), [])
                self.assertEqual(self.writes('dpi-reads'), [])
                marker.unlink()

    def test_first_login_repairs_only_spaced_theme_adwaita_cursor(self):
        self.command('python3', 'exit 0')
        self.command('gsettings', '''case "$1 $2 $3" in
  "get org.mate.interface gtk-theme") printf "'Spaced-Linux-Dark'\\n" ;;
  "get org.mate.peripherals-mouse cursor-theme") cat "$TEST_STATE/cursor" ;;
  "set org.mate.peripherals-mouse cursor-theme") printf '%s\\n' "$*" >> "$TEST_STATE/settings-writes" ;;
  "list-schemas  ") exit 0 ;;
  *) exit 1 ;;
esac''')
        self.write('cursor', "'Adwaita'\n")
        self.run_helper('spaced-first-login-repair')
        self.assertEqual(self.writes(), [
            'set org.mate.peripherals-mouse cursor-theme Spaced-Cursors'])

        (self.state / 'settings-writes').unlink()
        (self.state / '.config/spaced/first-login-repair-v5').unlink()
        self.write('cursor', "'Bibata-Modern-Ice'\n")
        self.run_helper('spaced-first-login-repair')
        self.assertEqual(self.writes(), [])

    def test_graphics_report_collects_policy_without_writes(self):
        self.command('timeout', 'printf "%s\\n" "${*:3}" >> "$TEST_STATE/report-commands"')
        for command in ['uname', 'cat', 'lspci', 'lsusb', 'lsmod', 'glxinfo',
                        'xdpyinfo', 'xrdb', 'xprop', 'ps', 'dpkg-query', 'mokutil',
                        'nvidia-smi', 'env', 'dkms', 'dmesg']:
            self.command(command, 'exit 0')
        self.run_helper('spaced-graphics-report')
        commands = self.writes('report-commands')
        for schema in ['interface', 'font-rendering', 'power-manager', 'session', 'screensaver']:
            self.assertIn(f'gsettings list-recursively org.mate.{schema}', commands)
        self.assertIn('xset q', commands)
        self.assertIn('xrdb -query', commands)
        self.assertIn('xrandr --verbose', commands)
        self.assertEqual(self.writes(), [])


if __name__ == '__main__':
    unittest.main()
