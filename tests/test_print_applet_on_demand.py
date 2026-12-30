"""#649: the print queue applet starts at login only when there is a printer."""
import os
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WRAPPER = ROOT / "overlays/usr/local/bin/system-config-printer-applet"


class PrintAppletTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.started = self.root / "started"
        real = self.bin / "real-applet"
        real.write_text(f'#!/bin/sh\necho "$@" > {self.started}\n')
        real.chmod(0o755)
        text = WRAPPER.read_text()
        for old, new in (("real=/usr/bin/system-config-printer-applet", f"real={real}"),
                         ("sysfs=/sys", f"sysfs={self.root}/sys")):
            self.assertEqual(text.count(old), 1)
            text = text.replace(old, new)
        self.wrapper = self.root / "system-config-printer-applet"
        self.wrapper.write_text(text)
        self.wrapper.chmod(0o755)

    def lpstat(self, output="", status=0):
        fake = self.bin / "lpstat"
        fake.write_text(f"#!/bin/sh\nprintf '%s' '{output}'\nexit {status}\n")
        fake.chmod(0o755)

    def usb_printer(self):
        iface = self.root / "sys/bus/usb/devices/1-1:1.0"
        iface.mkdir(parents=True)
        (iface / "bInterfaceClass").write_text("07\n")

    def run_wrapper(self, autostart=True):
        env = dict(os.environ, PATH=f"{self.bin}:/usr/bin:/bin")
        env.pop("DESKTOP_AUTOSTART_ID", None)
        if autostart:
            env["DESKTOP_AUTOSTART_ID"] = "1"
        result = subprocess.run([str(self.wrapper)], env=env, capture_output=True, text=True,
                                timeout=20)
        self.assertEqual(result.returncode, 0, result.stderr)
        return self.started.exists()

    def test_login_without_a_printer_starts_nothing(self):
        self.lpstat("")
        self.assertFalse(self.run_wrapper())

    def test_login_with_a_queue_starts_the_applet(self):
        self.lpstat("Brother_HL_L2480DW\\n")
        self.assertTrue(self.run_wrapper())

    def test_login_with_a_usb_printer_starts_the_applet(self):
        self.lpstat("")
        self.usb_printer()
        self.assertTrue(self.run_wrapper())

    def test_cups_not_answering_starts_the_applet(self):
        self.lpstat("", status=1)
        self.assertTrue(self.run_wrapper())

    def test_started_by_hand_it_always_runs(self):
        self.lpstat("")
        self.assertTrue(self.run_wrapper(autostart=False))


class PrintersAppTests(unittest.TestCase):
    def test_opening_the_printers_app_starts_the_applet_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            started, opened = root / "applet-started", root / "app-opened"
            applet = root / "applet"
            applet.write_text(f"#!/bin/sh\necho \"$DESKTOP_AUTOSTART_ID\" >> {started}\n")
            app = root / "app"
            app.write_text(f"#!/bin/sh\necho opened > {opened}\n")
            for path in (applet, app):
                path.chmod(0o755)
            text = (ROOT / "overlays/usr/local/bin/system-config-printer").read_text()
            text = (text.replace("applet=/usr/local/bin/system-config-printer-applet", f"applet={applet}")
                        .replace("real=/usr/bin/system-config-printer", f"real={app}")
                        # The host may run a real applet; this test's applet is never running.
                        .replace("/usr/share/system-config-printer/applet.py", f"{root}/no-such-applet"))
            wrapper = root / "system-config-printer"
            wrapper.write_text(text)
            wrapper.chmod(0o755)
            env = dict(os.environ, DESKTOP_AUTOSTART_ID="from-login")
            subprocess.run([str(wrapper)], env=env, check=True, timeout=20)
            for _ in range(50):
                if started.exists():
                    break
                time.sleep(0.05)
            self.assertTrue(opened.exists())
            # Started as by hand: without the login-only printer check.
            self.assertEqual(started.read_text(), "\n")


if __name__ == "__main__":
    unittest.main()
