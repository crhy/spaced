"""The one command the 12.26 release notes give 11.26.x users (issue #451).

docs/dev/old-mirror-fix.txt is shown to users and run by the upgrade gates, so it
must rewrite only the retired mirror and be safe to run twice.
"""
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIX = (ROOT / "docs" / "dev" / "old-mirror-fix.txt").read_text(encoding="utf-8").strip()


class OldMirrorFixTests(unittest.TestCase):
    def run_fix(self, apt_dir):
        command = FIX.replace("/etc/apt", str(apt_dir)).replace("sudo ", "")
        subprocess.run(["bash", "-c", command], check=True)

    def test_rewrites_only_the_retired_mirror_and_is_idempotent(self):
        with tempfile.TemporaryDirectory() as temp:
            apt = Path(temp)
            (apt / "sources.list.d").mkdir()
            (apt / "sources.list").write_text(
                "deb http://mirror.hootsoftware.com/devuan/merged ceres main\n"
                "# deb-src http://mirror.hootsoftware.com/devuan/merged ceres main\n"
                "deb [signed-by=/k.gpg] https://crhy.github.io/spaced-apt spaced main\n",
                encoding="utf-8")
            extra = apt / "sources.list.d" / "other.list"
            extra.write_text("deb http://example.org/debian stable main\n", encoding="utf-8")
            self.run_fix(apt)
            self.assertEqual(
                (apt / "sources.list").read_text(encoding="utf-8"),
                "deb http://deb.devuan.org/merged ceres main\n"
                "# deb-src http://deb.devuan.org/merged ceres main\n"
                "deb [signed-by=/k.gpg] https://crhy.github.io/spaced-apt spaced main\n")
            self.assertEqual(extra.read_text(encoding="utf-8"),
                             "deb http://example.org/debian stable main\n")
            before = (apt / "sources.list").read_text(encoding="utf-8")
            self.run_fix(apt)
            self.assertEqual((apt / "sources.list").read_text(encoding="utf-8"), before)

    def test_both_upgrade_gates_apply_the_documented_command(self):
        for gate in ("upgrade-test.sh", "network-services-gate.sh"):
            text = (ROOT / "scripts" / "vm" / "qemu" / gate).read_text(encoding="utf-8")
            self.assertIn("docs/dev/old-mirror-fix.txt", text, gate)


if __name__ == "__main__":
    unittest.main()
