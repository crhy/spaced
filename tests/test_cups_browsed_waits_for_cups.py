"""Issue #600: cups-browsed started before cupsd's socket existed talks TCP for ever, is not root there, and every
network printer is refused as "Unauthorized". The init script puts cups first and waits for the socket."""
import os
import re
import socket
import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path

INIT = Path(__file__).resolve().parents[1] / 'overlays/etc/init.d/cups-browsed'


class CupsBrowsedWaitsForCups(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.sock = self.tmp / 'cups.sock'
        real = self.tmp / 'real'
        real.write_text(f'#!/bin/sh\n[ -S {self.sock} ] && echo "socket $1" || echo "none $1"\n')
        cupsd = self.tmp / 'cupsd'
        cupsd.write_text('#!/bin/sh\n')
        for path in (real, cupsd):
            path.chmod(0o755)
        self.script = self.tmp / 'init'
        self.script.write_text(INIT.read_text().replace('REAL=/usr/lib/spaced-linux/cups-browsed.init.distrib', f'REAL={real}')
                               .replace('/usr/sbin/cupsd', str(cupsd)))

    def run_init(self, action):
        began = time.monotonic()
        out = subprocess.run(['sh', str(self.script), action], capture_output=True, text=True, check=True,
                             env=dict(os.environ, SPACED_CUPS_SOCKET=str(self.sock)))
        return out.stdout.strip(), time.monotonic() - began

    def make_socket(self):
        server = socket.socket(socket.AF_UNIX)
        self.addCleanup(server.close)
        server.bind(str(self.sock))

    def test_boot_order_puts_cups_first(self):
        header = INIT.read_text().split('### END INIT INFO')[0]
        self.assertRegex(header, re.compile(r'^# Should-Start:.*\bcups\b', re.M))

    def test_start_waits_until_the_socket_is_there(self):
        timer = threading.Timer(0.7, self.make_socket)
        timer.start()
        self.addCleanup(timer.join)
        said, took = self.run_init('start')
        self.assertEqual(said, 'socket start')
        self.assertLess(took, 4)

    def test_it_does_not_wait_for_ever_and_not_for_a_stop(self):
        self.assertEqual(self.run_init('stop')[0], 'none stop')
        said, took = self.run_init('start')
        self.assertEqual(said, 'none start')
        self.assertLess(took, 9)


if __name__ == '__main__':
    unittest.main()
