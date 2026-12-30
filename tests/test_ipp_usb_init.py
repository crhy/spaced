"""Issue #510: the ipp-usb start script must not mistake itself for the daemon.
Issue #648: it runs only while an IPP-over-USB printer is plugged in."""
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
    @staticmethod
    def printer(root, iface='1-2:1.0', klass=('07', '01', '04'), vendor='04b8'):
        device = root / 'sys/bus/usb/devices' / iface.split(':')[0]
        device.mkdir(parents=True, exist_ok=True)
        (device / 'idVendor').write_text(vendor + '\n')
        interface = root / 'sys/bus/usb/devices' / iface
        interface.mkdir(parents=True, exist_ok=True)
        for name, value in zip(('bInterfaceClass', 'bInterfaceSubClass', 'bInterfaceProtocol'), klass):
            (interface / name).write_text(value + '\n')

    def script(self, root):
        daemon = root / 'daemon'
        shutil.copy('/usr/bin/tail', daemon)
        text = SCRIPT.read_text()
        for old, new in (('/usr/sbin/ipp-usb', str(daemon)), ('/run/ipp-usb.pid', str(root / 'pid')),
                         ('/run/lock/ipp-usb.lock', str(root / 'lock')),
                         ('/var/', f'{root}/var/'), ('SYSFS=/sys', f'SYSFS={root}/sys'),
                         ('-- udev', '-- -f /dev/null')):
            self.assertIn(old, text)
            text = text.replace(old, new)
        script = root / 'ipp-usb'   # the real name is what broke it
        script.write_text(text)
        script.chmod(0o755)
        return script, daemon, root / 'pid'

    def test_no_printer_means_no_daemon(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            self.printer(root, klass=('09', '00', '00'))  # a USB hub is not a printer
            script, _daemon, pidfile = self.script(root)
            result = subprocess.run([str(script), 'start'], capture_output=True, text=True, timeout=60)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertFalse(pidfile.exists())

    def test_hp_non_standard_interface_counts_only_for_hp(self):
        for vendor, expected in (('03f0', True), ('04b8', False)):
            with self.subTest(vendor=vendor), tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                self.printer(root, klass=('ff', '09', '01'), vendor=vendor)
                script, _daemon, pidfile = self.script(root)
                try:
                    subprocess.run([str(script), 'start'], capture_output=True, text=True, timeout=60)
                    time.sleep(0.3)
                    self.assertEqual(pidfile.exists(), expected)
                finally:
                    if pidfile.exists():
                        os.kill(int(pidfile.read_text()), signal.SIGTERM)

    def test_udev_starts_it_when_a_printer_is_plugged_in(self):
        rule = (SCRIPT.parents[2] / 'etc/udev/rules.d/72-spaced-ipp-usb.rules').read_text()
        self.assertIn('ENV{ID_USB_INTERFACES}=="*:070104:*", RUN+="/etc/init.d/ipp-usb start"', rule)
        self.assertIn('ENV{ID_VENDOR_ID}=="03f0", ENV{ID_USB_INTERFACES}=="*:ff0901:*"', rule)
        self.assertNotIn('-- standalone', SCRIPT.read_text())

    def test_start_runs_exactly_one_daemon(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            self.printer(root)
            script, daemon, pidfile = self.script(root)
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
