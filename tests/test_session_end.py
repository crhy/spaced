"""Spaced's background watchers stop when the desktop session ends (#684)."""
import os
import re
import shlex
import signal
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

OVERLAY = Path(__file__).resolve().parents[1] / 'overlays'
WATCHERS = ('spaced-theme-monitor', 'spaced-audio-restore', 'spaced-frame-scale-watch')
# These wait for events, exactly like the real ones, and outlive the session
# when nobody stops them.
WAITING = {'pactl': 'subscribe', 'dconf': 'watch', 'gsettings': 'monitor', 'xprop': '-root'}


class SessionEndTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.bin = self.root / 'bin'
        self.bin.mkdir()
        self.mark = f'SPACED_TEST_SESSION={self.root}'
        for name, event in WAITING.items():
            self.script(name, f'for a; do [ "$a" != {event} ] || exec sleep 300; done')
        for name in ('logger', 'xrdb', 'spaced-theme-palette', 'spaced-switch-theme'):
            self.script(name, ':')
        for name in WATCHERS:
            source = (OVERLAY / 'usr/local/bin' / name).read_text()
            self.script(name, source.replace('/usr/local/bin/', f'{self.bin}/'), shebang='')
        self.addCleanup(self.kill_leftovers)

    def script(self, name, body, shebang='#!/bin/bash\n'):
        path = self.bin / name
        path.write_text(f'{shebang}{body}\n')
        path.chmod(0o755)

    def running(self):
        """Command lines of everything the test session started, by pid."""
        found = {}
        for proc in Path('/proc').glob('[0-9]*'):
            try:
                if self.mark.encode() in (proc / 'environ').read_bytes().split(b'\0'):
                    found[int(proc.name)] = (proc / 'cmdline').read_bytes().replace(b'\0', b' ').decode()
            except OSError:
                continue
        return found

    def kill_leftovers(self):
        for pid in self.running():
            try:
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass

    def wait_for(self, condition, message):
        deadline = time.monotonic() + 10
        while not condition():
            self.assertLess(time.monotonic(), deadline, f'{message}: {self.running()}')
            time.sleep(0.05)

    def count(self, text):
        return sum(text in command for command in self.running().values())

    def login(self):
        commands = []
        for name in WATCHERS:
            entry = (OVERLAY / f'etc/xdg/autostart/{name}.desktop').read_text()
            command = re.search(r'^Exec=(.+)$', entry, re.M).group(1)
            commands.append(shlex.split(command.replace('/usr/local/bin/', f'{self.bin}/')))
        # elogind deletes the runtime directory at logout, and the locks in it.
        runtime = Path(tempfile.mkdtemp(dir=self.root))
        variable, value = self.mark.split('=', 1)
        environment = dict(os.environ, HOME=str(self.root), DISPLAY=':98', XDG_RUNTIME_DIR=str(runtime),
                           XDG_CONFIG_HOME=str(self.root / 'config'), DBUS_SESSION_BUS_ADDRESS='unix:path=/none',
                           PATH=f'{self.bin}:{os.environ["PATH"]}', **{variable: value})
        # Starts its autostart entries as direct children, like mate-session.
        start = 'import subprocess,sys,time\nfor c in %r: subprocess.Popen(c)\ntime.sleep(300)' % (commands,)
        return subprocess.Popen(['python3', '-c', start], env=environment,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def test_nothing_outlives_the_session_over_several_logins(self):
        for _ in range(3):
            session = self.login()
            # dconf, pactl, gsettings and xprop all waiting: fully started.
            self.wait_for(lambda: self.count('sleep 300') == 4, 'the watchers did not start')
            self.assertEqual(self.count('spaced-theme-monitor --supervise'), 1)
            session.kill()
            session.wait()
            self.wait_for(lambda: not self.running(), 'still running after the session ended')


if __name__ == '__main__':
    unittest.main()
