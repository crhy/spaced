"""Issues #479 and #484: several panel applets run as their own D-Bus activated
process. When one fails to start at login, MATE never respawns it, so its panel
space stays missing until an applet reload. spaced-panel-applet-repair checks
each listed applet's process and reloads only the ones that did not start,
journalling the complete settings so interrupted or failed reloads can recover."""
import ast
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

# Some tests exec the repair helper in-process and it imports
# spaced_panel_recovery; dont_write_bytecode keeps overlays free of
# __pycache__ pollution, which check.sh rejects as bytecode leaking into
# the image.
sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parents[1]
BIN = ROOT / 'overlays/usr/local/bin'
APPLET_IDS = ['brisk-menu', 'window-list', 'notification-area',
              'volume-control-applet', 'clock', 'show-desktop']


class RealCommandTests(unittest.TestCase):
    def test_the_package_and_the_image_bring_the_dconf_command(self):
        # Every other test here runs against a fake dconf, so 12.26.4 shipped
        # without the real one and each reload failed in silence.
        recovery = (ROOT / 'overlays/usr/lib/spaced-linux/spaced_panel_recovery.py').read_text()
        self.assertIn("['dconf', 'dump'", recovery)
        control = (ROOT / 'packages/spaced-mate-default-settings/DEBIAN/control').read_text()
        depends = next(line for line in control.splitlines() if line.startswith('Depends:'))
        self.assertIn('dconf-cli', [item.split()[0] for item in depends[8:].split(',')])
        self.assertIn('  - dconf-cli\n', (ROOT / 'config/packages.yaml').read_text())


class PanelAppletRepairTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.state = Path(self.temp.name)
        self.fakebin = self.state / 'bin'
        self.fakebin.mkdir()
        (self.state / 'list').write_text(str(APPLET_IDS))
        self.command('gsettings', r'''
case "$1" in
  get)
    if [ "$3" = object-id-list ]; then cat "$TEST_STATE/list"; else printf "''\n"; fi ;;
  set)
    printf '%s\n' "$*" >> "$TEST_STATE/set-calls"
    if [ "$3" = object-id-list ]; then printf '%s\n' "$4" > "$TEST_STATE/list"; fi ;;
esac''')
        self.command('pgrep', r'''
args="$*"
for pat in $DEAD; do
  case "$args" in *"$pat"*) exit 1 ;; esac
done
exit 0''')
        self.command('dconf', r'''
case "$1" in
  dump) printf "[/]\napplet-iid='SomeFactory::SomeApplet'\n" ;;
  load)
    cat >> "$TEST_STATE/load-calls"
    [ -z "${LOAD_FAIL:-}" ] || exit 1 ;;
esac''')
        self.command('logger', 'printf "%s\n" "$*" >> "$TEST_STATE/log-calls"')

    def command(self, name, body):
        path = self.fakebin / name
        path.write_text('#!/bin/bash\n' + body + '\n')
        path.chmod(0o755)

    def run_repair(self, **extra):
        env = dict(os.environ, TEST_STATE=str(self.state),
                   SPACED_APPLET_REPAIR_WAIT='1', DEAD='',
                   # The helper imports spaced_panel_recovery; without this the
                   # subprocess leaves __pycache__ in overlays, which check.sh
                   # rejects as bytecode leaking into the image.
                   PYTHONDONTWRITEBYTECODE='1',
                   # Keep pending markers and the panel lock inside the temp
                   # dir so a test never touches rhY's real state or lock.
                   SPACED_APPLET_REPAIR_STATE=str(self.state / 'pending'),
                   XDG_RUNTIME_DIR=str(self.state / 'run'),
                   XDG_CONFIG_HOME=str(self.state / 'config'),
                   PATH=str(self.fakebin) + os.pathsep + os.environ['PATH'])
        env.update(extra)
        return subprocess.run([str(BIN / 'spaced-panel-applet-repair')],
                              env=env, capture_output=True, text=True, timeout=20)

    def pending(self):
        path = self.state / 'pending'
        return sorted(p.name for p in path.iterdir()) if path.exists() else []

    def set_calls(self):
        path = self.state / 'set-calls'
        return path.read_text().splitlines() if path.exists() else []

    def listed(self):
        return ast.literal_eval((self.state / 'list').read_text())

    def test_healthy_login_touches_nothing(self):
        result = self.run_repair()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.set_calls(), [])
        self.assertFalse((self.state / 'load-calls').exists())

    def test_listed_but_not_running_is_reloaded(self):
        result = self.run_repair(DEAD='brisk-menu')
        self.assertEqual(result.returncode, 0, result.stderr)
        calls = self.set_calls()
        self.assertEqual(len(calls), 2, calls)
        self.assertNotIn("'brisk-menu'", calls[0])
        self.assertIn("'brisk-menu'", calls[1])
        self.assertEqual(sorted(self.listed()), sorted(APPLET_IDS))
        self.assertTrue((self.state / 'load-calls').exists())
        self.assertIn('brisk-menu', (self.state / 'log-calls').read_text())

    def test_volume_applet_that_did_not_start_is_reloaded(self):
        result = self.run_repair(DEAD='volume-control-applet')
        self.assertEqual(result.returncode, 0, result.stderr)
        calls = self.set_calls()
        self.assertEqual(len(calls), 2, calls)
        self.assertNotIn("'volume-control-applet'", calls[0])
        self.assertEqual(sorted(self.listed()), sorted(APPLET_IDS))

    def test_both_wncklet_applets_are_reloaded_together(self):
        # window-list and show-desktop are applets of the one wnck-applet
        # process; if it never started, both are missing.
        result = self.run_repair(DEAD='wnck-applet')
        self.assertEqual(result.returncode, 0, result.stderr)
        calls = self.set_calls()
        self.assertEqual(len(calls), 4, calls)
        self.assertEqual(sorted(self.listed()), sorted(APPLET_IDS))

    def test_applet_not_listed_is_left_alone(self):
        (self.state / 'list').write_text(
            str([i for i in APPLET_IDS if i != 'brisk-menu']))
        result = self.run_repair(DEAD='brisk-menu')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.set_calls(), [])

    def test_failed_load_retains_full_recovery_until_retry(self):
        result = self.run_repair(DEAD='brisk-menu', LOAD_FAIL='1')
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertNotIn('brisk-menu', self.listed())
        self.assertEqual(self.pending(), ['brisk-menu'])
        result = self.run_repair()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(sorted(self.listed()), sorted(APPLET_IDS))
        self.assertEqual(self.pending(), [])

    def test_autostart_wiring(self):
        desktop = (ROOT / 'overlays/etc/xdg/autostart/spaced-panel-applet-repair.desktop').read_text()
        self.assertIn('Exec=/usr/local/bin/spaced-panel-applet-repair\n', desktop)
        self.assertIn('X-MATE-Autostart-Phase=Applications', desktop)
        self.assertIn('NoDisplay=true', desktop)
        self.assertTrue(os.access(BIN / 'spaced-panel-applet-repair', os.X_OK))

    def test_sigterm_unwinds_so_the_id_goes_back(self):
        # The helper installs a SIGTERM handler that raises, so the finally
        # block runs and the repaired id is restored before the process exits.
        # compile/exec avoids the import machinery so no bytecode is written
        # into the source tree.
        import signal
        source = (BIN / 'spaced-panel-applet-repair').read_text(encoding='utf-8')
        namespace = {'__name__': 'spaced_panel_applet_repair_under_test',
                     '__file__': str(BIN / 'spaced-panel-applet-repair')}
        exec(compile(source, str(BIN / 'spaced-panel-applet-repair'), 'exec'),
             namespace)
        with self.assertRaises(SystemExit):
            namespace['_terminate'](signal.SIGTERM, None)

    def test_interrupted_reload_marker_is_recovered(self):
        # A kill -9, crash or power loss between removing the id and putting
        # it back leaves a pending marker; the next run re-adds the id from it
        # without needing a full reload.
        pending = self.state / 'pending'
        pending.mkdir(parents=True, exist_ok=True)
        (pending / 'brisk-menu').write_text(str(APPLET_IDS))
        (self.state / 'list').write_text(
            str([i for i in APPLET_IDS if i != 'brisk-menu']))
        result = self.run_repair()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('brisk-menu', self.listed())
        self.assertEqual(sorted(self.listed()), sorted(APPLET_IDS))
        self.assertEqual(self.pending(), [])
        self.assertIn('recovered brisk-menu', (self.state / 'log-calls').read_text())

    def test_concurrent_add_is_preserved_on_restore(self):
        # A theme switch or user action can rewrite object-id-list while the
        # reload sleeps. The id is restored against the latest list, so the
        # concurrent change is not overwritten (issue #479 review).
        self.command('dconf', r'''
case "$1" in
  dump) printf "[/]\napplet-iid='SomeFactory::SomeApplet'\n" ;;
  load)
    cat >> "$TEST_STATE/load-calls"
    printf "%s\n" "['window-list', 'notification-area', 'volume-control-applet', 'clock', 'show-desktop', 'new-launcher']" > "$TEST_STATE/list"
    ;;
esac''')
        result = self.run_repair(DEAD='brisk-menu')
        self.assertEqual(result.returncode, 0, result.stderr)
        listed = self.listed()
        self.assertIn('brisk-menu', listed)
        self.assertIn('new-launcher', listed)

    def test_helper_skips_writes_while_theme_lock_is_held(self):
        # The repair holds spaced-switch-theme's lock; when a writer holds it
        # and does not release in time, the writes are skipped, not raced.
        import fcntl
        run_dir = self.state / 'run'
        run_dir.mkdir(parents=True, exist_ok=True)
        lock = open(run_dir / 'spaced-switch-theme.lock', 'w')
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        self.addCleanup(lock.close)
        result = self.run_repair(DEAD='brisk-menu',
                                 SPACED_APPLET_REPAIR_WAIT='0',
                                 SPACED_APPLET_REPAIR_LOCK_WAIT='0.2')
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(self.set_calls(), [])
        self.assertIn('theme-switch lock is held',
                      (self.state / 'log-calls').read_text())

    def test_another_session_does_not_mask_missing_applet(self):
        from unittest import mock
        source = (BIN / 'spaced-panel-applet-repair').read_text()
        namespace = {'__name__': 'repair_test', '__file__': str(BIN / 'spaced-panel-applet-repair')}
        exec(compile(source, namespace['__file__'], 'exec'), namespace)
        result = subprocess.CompletedProcess([], 0, stdout='123\n')
        with mock.patch.dict(os.environ, DISPLAY=':88', DBUS_SESSION_BUS_ADDRESS='unix:path=/test-bus'), \
             mock.patch.object(subprocess, 'run', return_value=result), \
             mock.patch.object(Path, 'read_bytes', return_value=b'DISPLAY=:77\0DBUS_SESSION_BUS_ADDRESS=unix:path=/other-bus\0'):
            self.assertFalse(namespace['running']('window-list'))
        with mock.patch.dict(os.environ, DISPLAY=':88', DBUS_SESSION_BUS_ADDRESS='unix:path=/test-bus'), \
             mock.patch.object(subprocess, 'run', return_value=result), \
             mock.patch.object(Path, 'read_bytes', return_value=b'DISPLAY=:88\0DBUS_SESSION_BUS_ADDRESS=unix:path=/test-bus\0'):
            self.assertTrue(namespace['running']('window-list'))

    def test_parent_theme_lock_is_reused_without_deadlock(self):
        run_dir = self.state / 'run'
        run_dir.mkdir()
        env = dict(os.environ, XDG_RUNTIME_DIR=str(run_dir),
                   SPACED_APPLET_REPAIR_LOCK_WAIT='0.2')
        module_dir = ROOT / 'overlays/usr/lib/spaced-linux'
        child = "import sys; sys.path.insert(0, sys.argv[1]); import spaced_panel_recovery as r;\nwith r.panel_lock(): print('locked')"
        result = subprocess.run(
            ['bash', '-c', 'exec 7> "$1/spaced-switch-theme.lock"; flock -x 7; exec python3 -B -c "$2" "$3"',
             'test', str(run_dir), child, str(module_dir)],
            env=env, capture_output=True, text=True, timeout=5)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), 'locked')

    def test_late_starting_applet_is_not_reloaded(self):
        # brisk-menu is still starting for the first two polls and comes up by
        # the third; the helper waits for it instead of reloading a healthy
        # applet. The pgrep counter flips after two brisk-menu probes, so this
        # does not depend on wall-clock timing.
        self.command('pgrep', r'''
args="$*"
case "$args" in
  *brisk-menu*)
    cf="$TEST_STATE/brisk-count"
    n=0; [ -f "$cf" ] && n=$(cat "$cf")
    n=$((n+1)); printf '%s\n' "$n" > "$cf"
    [ "$n" -le 2 ] && exit 1
    exit 0 ;;
esac
exit 0''')
        result = self.run_repair(DEAD='brisk-menu', SPACED_APPLET_REPAIR_WAIT='3')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.set_calls(), [])
        self.assertFalse((self.state / 'load-calls').exists())


if __name__ == '__main__':
    unittest.main()
