"""Issue #510: the ipp-usb start script must not mistake itself for the daemon."""
import os
import shutil
import signal
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / 'overlays/etc/init.d/ipp-usb'


@unittest.skipUnless(shutil.which('start-stop-daemon', path='/sbin:/usr/sbin:/usr/bin'),
                     'start-stop-daemon is missing')
class IppUsbTests(unittest.TestCase):
    def test_start_runs_exactly_one_daemon(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            daemon = root / 'daemon'
            shutil.copy('/usr/bin/tail', daemon)
            pidfile = root / 'pid'
            text = SCRIPT.read_text()
            for old, new in (('/usr/sbin/ipp-usb', str(daemon)), ('/run/ipp-usb.pid', str(pidfile)),
                             ('/run/lock/ipp-usb.lock', str(root / 'lock')),
                             ('/var/', f'{root}/var/'), ('-- standalone', '-- -f /dev/null')):
                self.assertIn(old, text)
                text = text.replace(old, new)
            script = root / 'ipp-usb'   # the real name is what broke it
            script.write_text(text)
            script.chmod(0o755)
            try:
                for _ in range(2):
                    result = subprocess.run([str(script), 'start'], capture_output=True, text=True,
                                            timeout=60)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    time.sleep(0.3)
                    pid = int(pidfile.read_text())
                    self.assertEqual(os.readlink(f'/proc/{pid}/exe'), str(daemon))
                running = [p for p in os.listdir('/proc') if p.isdigit()
                           and os.path.exists(f'/proc/{p}/exe')
                           and os.access(f'/proc/{p}', os.R_OK)
                           and self.exe(p) == str(daemon)]
                self.assertEqual(len(running), 1)
            finally:
                if pidfile.exists():
                    os.kill(int(pidfile.read_text()), signal.SIGTERM)

    @staticmethod
    def exe(pid):
        try:
            return os.readlink(f'/proc/{pid}/exe')
        except OSError:
            return ''


if __name__ == '__main__':
    unittest.main()
