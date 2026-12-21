"""Issue audit a04-6: the unqualified reboot wrapper must point desktop
users at the logout menu and sudo reboot when they are not root, and keep
execing the real system reboot for root. The wrapper runs against a stubbed
id and a stubbed /sbin/reboot, so nothing here can reboot the host."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
WRAPPER = ROOT / "overlays/usr/local/bin/reboot"


class RebootWrapperTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.executed = self.root / "reboot-executed"
        # A stand-in for /sbin/reboot: records that the wrapper execed it.
        selfsbin = self.root / "sbin"
        selfsbin.mkdir()
        (selfsbin / "reboot").write_text(
            '#!/bin/sh\n'
            'printf "%s\\n" "$*" > "$TEST_STATE/reboot-executed"\n',
            encoding="utf-8")
        (selfsbin / "reboot").chmod(0o755)
        script = WRAPPER.read_text(encoding="utf-8").replace(
            "/sbin/reboot", str(selfsbin / "reboot"))
        self.script = self.root / "reboot"
        self.script.write_text(script, encoding="utf-8")
        self.script.chmod(0o755)
        self.env = dict(os.environ, TEST_STATE=str(self.root),
                        PATH=f"{self.bin}:/usr/bin:/bin")

    def stub_id(self, uid):
        (self.bin / "id").write_text(
            f'#!/bin/sh\ncase "$1" in -u) echo {uid} ;; *) exit 1 ;; esac\n',
            encoding="utf-8")
        (self.bin / "id").chmod(0o755)

    def run_wrapper(self, *args):
        return subprocess.run(["sh", str(self.script), *args],
                              env=self.env, capture_output=True, text=True,
                              timeout=10)

    def test_a_non_root_user_is_pointed_at_the_logout_menu_and_sudo(self):
        # Finding a04-6: desktop users typing reboot used to see only the raw
        # sysvinit "must be superuser" error with no hint what to do next.
        self.stub_id(1000)
        result = self.run_wrapper()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        output = result.stdout + result.stderr
        self.assertIn("sudo reboot", output)
        self.assertIn("logout", output.lower())
        self.assertFalse(self.executed.exists(),
                         "the wrapper execed the real reboot for a non-root user")

    def test_root_still_execs_the_real_reboot_with_its_arguments(self):
        self.stub_id(0)
        result = self.run_wrapper("--force")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.executed.read_text(encoding="utf-8").strip(),
                         "--force")


if __name__ == "__main__":
    unittest.main()