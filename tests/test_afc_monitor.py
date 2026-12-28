"""The iPhone monitor of gvfs must not poll for a usbmuxd that is not installed (#610)."""
import configparser
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OVERLAYS = ROOT / "overlays"
WRAPPER = OVERLAYS / "usr/lib/spaced-linux/spaced-afc-monitor"
SERVICE = OVERLAYS / "usr/local/share/dbus-1/services/org.gtk.vfs.AfcVolumeMonitor.service"


class AfcMonitorTests(unittest.TestCase):
    def test_the_service_runs_the_wrapper_and_reaches_installed_systems(self):
        service = configparser.ConfigParser()
        service.read(SERVICE)
        self.assertEqual(service["D-BUS Service"]["Name"], "org.gtk.vfs.AfcVolumeMonitor")
        self.assertEqual("/" + str(WRAPPER.relative_to(OVERLAYS)), service["D-BUS Service"]["Exec"])
        build = (ROOT / "scripts/iso/build-local-packages.sh").read_text(encoding="utf-8")
        self.assertIn(str(SERVICE.relative_to(OVERLAYS)), build)

    def test_the_monitor_starts_only_with_usbmuxd(self):
        with tempfile.TemporaryDirectory() as tmp:
            muxd, monitor, copy = (Path(tmp) / name for name in ("usbmuxd", "monitor", "wrapper"))
            text = WRAPPER.read_text(encoding="utf-8")
            for path, replacement in (("/usr/sbin/usbmuxd", muxd),
                                      ("/usr/libexec/gvfs-afc-volume-monitor", monitor)):
                self.assertIn(path, text)
                text = text.replace(path, str(replacement))
            copy.write_text(text, encoding="utf-8")
            monitor.write_text("#!/bin/sh\necho started\n", encoding="utf-8")
            monitor.chmod(0o755)
            without = subprocess.run(["sh", copy], capture_output=True, text=True)
            self.assertEqual((without.returncode, without.stdout), (1, ""))
            muxd.write_text("", encoding="utf-8")
            muxd.chmod(0o755)
            with_muxd = subprocess.run(["sh", copy], capture_output=True, text=True)
            self.assertEqual((with_muxd.returncode, with_muxd.stdout), (0, "started\n"))


if __name__ == "__main__":
    unittest.main()
