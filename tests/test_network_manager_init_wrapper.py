"""12.26: the network-manager init wrapper and its diversion.

Devuan's /etc/init.d/network-manager restarts NetworkManager with "stop" then
"start" at once. The old daemon exits, the system bus frees its name a moment
later, and the new daemon dies with "fatal failure to acquire D-Bus service
org.freedesktop.NetworkManager (3). Service already taken" - 2 of 5 restarts
of a running daemon in a 12.26 VM, and the 11.26.x -> 12.26 upgrade gate lost
the network on both machines. spaced-mate-default-settings diverts Devuan's
script out of /etc/init.d and ships a wrapper that waits for the name.
"""
import os
import shutil
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WRAPPER = ROOT / 'overlays' / 'etc' / 'init.d' / 'network-manager'
PKG = ROOT / 'packages' / 'spaced-mate-default-settings'
DIVERTED = '/usr/lib/spaced-linux/network-manager.init.distrib'


class WrapperBehaviourTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='nm-wrapper-'))
        self.addCleanup(shutil.rmtree, self.tmp)
        self.bin = self.tmp / 'bin'
        self.bin.mkdir()
        self.log = self.tmp / 'log'
        self.real = self.tmp / 'network-manager.init.distrib'
        self.real.write_text('#!/bin/sh\necho "real $*" >> "$TEST_LOG"\n', encoding='utf-8')
        self.real.chmod(0o755)
        # pidof: no NetworkManager process is left.
        self._tool('pidof', 'exit 1')
        # dbus-send: the name keeps a stale owner for the first N checks.
        self.counter = self.tmp / 'checks'
        self.counter.write_text('0', encoding='utf-8')
        self._tool('dbus-send', '''n=$(cat "$TEST_COUNTER"); n=$((n + 1)); echo "$n" > "$TEST_COUNTER"
echo "dbus-check $n" >> "$TEST_LOG"
if [ "$n" -le "${TEST_STALE_CHECKS:-0}" ]; then echo "   boolean true"; else echo "   boolean false"; fi''')
        self._tool('sleep', 'exit 0')

    def _tool(self, name, body):
        path = self.bin / name
        path.write_text('#!/bin/sh\n' + body + '\n', encoding='utf-8')
        path.chmod(0o755)

    def run_wrapper(self, *args, stale=0):
        env = dict(os.environ, PATH=f'{self.bin}:/usr/bin:/bin', TEST_LOG=str(self.log),
                   TEST_COUNTER=str(self.counter), TEST_STALE_CHECKS=str(stale),
                   SPACED_NM_INIT_REAL=str(self.real))
        result = subprocess.run(['sh', str(WRAPPER), *args], env=env, capture_output=True, text=True)
        lines = self.log.read_text(encoding='utf-8').splitlines() if self.log.exists() else []
        return result, lines

    def test_restart_waits_for_the_stale_bus_name_before_start(self):
        result, lines = self.run_wrapper('restart', stale=3)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(lines, ['real stop', 'dbus-check 1', 'dbus-check 2', 'dbus-check 3',
                                 'dbus-check 4', 'real start'])

    def test_start_without_a_stale_owner_starts_at_once(self):
        result, lines = self.run_wrapper('start', stale=0)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(lines, ['dbus-check 1', 'real start'])

    def test_the_wait_is_bounded(self):
        result, lines = self.run_wrapper('restart', stale=1000)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(lines[0], 'real stop')
        self.assertEqual(lines[-1], 'real start')
        self.assertEqual(sum(1 for line in lines if line.startswith('dbus-check')), 51)

    def test_a_running_daemon_is_not_waited_for(self):
        self._tool('pidof', 'echo 1234')
        result, lines = self.run_wrapper('start', stale=1000)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(lines, ['real start'])

    def test_other_actions_pass_straight_through(self):
        for action in ('stop', 'status', 'reload', 'force-reload'):
            self.log.unlink(missing_ok=True)
            result, lines = self.run_wrapper(action)
            self.assertEqual(lines, [f'real {action}'], action)

    def test_it_refuses_to_call_itself(self):
        self.real.write_text(WRAPPER.read_text(encoding='utf-8'), encoding='utf-8')
        result, lines = self.run_wrapper('restart')
        self.assertEqual(result.returncode, 1)
        self.assertIn('missing', result.stderr)
        self.assertEqual(lines, [])


class PackagingTests(unittest.TestCase):
    def test_wrapper_is_executable_and_keeps_devuans_lsb_header(self):
        self.assertTrue(WRAPPER.stat().st_mode & stat.S_IXUSR)
        text = WRAPPER.read_text(encoding='utf-8')
        for line in ('# Provides:          network-manager', '# Required-Start:    $remote_fs dbus udev',
                     '# Default-Start:     2 3 4 5', '# Default-Stop:      0 1 6'):
            self.assertIn(line, text)
        self.assertNotIn('systemd', text.replace('systemd-resolved', ''))

    def test_preinst_and_postrm_divert_devuans_script_out_of_init_d(self):
        preinst = (PKG / 'DEBIAN' / 'preinst').read_text(encoding='utf-8')
        postrm = (PKG / 'DEBIAN' / 'postrm').read_text(encoding='utf-8')
        self.assertIn(f'--divert {DIVERTED}', preinst)
        self.assertIn('--rename --add /etc/init.d/network-manager', preinst)
        self.assertIn(f'--divert {DIVERTED}', postrm)
        self.assertIn('--rename --remove /etc/init.d/network-manager', postrm)
        self.assertNotIn('/etc/init.d/', DIVERTED)

    def test_the_package_stages_the_wrapper(self):
        script = (ROOT / 'scripts' / 'iso' / 'build-local-packages.sh').read_text(encoding='utf-8')
        self.assertIn('\n    etc/init.d/network-manager\n', script)


if __name__ == '__main__':
    unittest.main()
