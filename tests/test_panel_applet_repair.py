"""Issues #479 and #484: several panel applets run as their own D-Bus activated
process. When one fails to start at login, MATE never respawns it, so its panel
space stays missing until an applet reload. spaced-panel-applet-repair checks
each listed applet's process and reloads only the ones that did not start,
restoring the id in a finally block so a failed reload cannot drop it."""
import ast
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BIN = ROOT / 'overlays/usr/local/bin'
APPLET_IDS = ['brisk-menu', 'window-list', 'notification-area',
              'volume-control-applet', 'clock', 'show-desktop']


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
  dump) printf "[\/]\napplet-iid='SomeFactory::SomeApplet'\n" ;;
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
                   PATH=str(self.fakebin) + os.pathsep + os.environ['PATH'])
        env.update(extra)
        return subprocess.run([str(BIN / 'spaced-panel-applet-repair')],
                              env=env, capture_output=True, text=True, timeout=20)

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

    def test_failed_reload_still_restores_the_id(self):
        result = self.run_repair(DEAD='brisk-menu', LOAD_FAIL='1')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('brisk-menu', self.listed())
        self.assertEqual(sorted(self.listed()), sorted(APPLET_IDS))

    def test_autostart_wiring(self):
        desktop = (ROOT / 'overlays/etc/xdg/autostart/spaced-panel-applet-repair.desktop').read_text()
        self.assertIn('Exec=/usr/local/bin/spaced-panel-applet-repair\n', desktop)
        self.assertIn('X-MATE-Autostart-Phase=Applications', desktop)
        self.assertIn('NoDisplay=true', desktop)
        self.assertTrue(os.access(BIN / 'spaced-panel-applet-repair', os.X_OK))


if __name__ == '__main__':
    unittest.main()
