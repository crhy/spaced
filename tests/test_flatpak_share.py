"""An administrator's own apps become shared by every user, once (#670)."""
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "overlays/usr/local/bin/spaced-flatpak-share"
AUTOSTART = ROOT / "overlays/etc/xdg/autostart/spaced-flatpak-share.desktop"

FAKE = r"""#!/bin/bash
echo "$*" >> "$LOG"
case "$1 $2" in
    "list --user") printf '%b' "$APPS" ;;
    "remotes --system") printf 'flathub\nspaced-github\n' ;;
    "info --system") grep -qx "$3" "$SYSTEM_HAS" 2>/dev/null ;;
    "install --system") [ -z "$FAIL_INSTALL" ] ;;
    *) exit 0 ;;
esac
"""


class FlatpakShareTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.fake = self.root / "flatpak"
        self.fake.write_text(FAKE)
        self.fake.chmod(0o755)
        self.log = self.root / "log"
        self.system_has = self.root / "system-has"
        self.system_has.write_text("")

    def run_share(self, apps, groups="user sudo", fail=False):
        env = dict(os.environ, HOME=str(self.root), XDG_CONFIG_HOME=str(self.root / "config"),
                   SPACED_FLATPAK_REAL=str(self.fake), SPACED_USER_GROUPS=groups,
                   LOG=str(self.log), APPS=apps, SYSTEM_HAS=str(self.system_has),
                   FAIL_INSTALL="1" if fail else "", PATH="/usr/bin:/bin")
        result = subprocess.run(["bash", str(SCRIPT)], env=env, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        return self.log.read_text() if self.log.exists() else ""

    def marker(self):
        return (self.root / "config/spaced/flatpak-shared-v1").exists()

    def test_an_admins_flathub_app_moves_to_the_system_keeping_its_data(self):
        log = self.run_share("org.a.App\tstable\tflathub\n")
        self.assertIn("install --system -y --noninteractive flathub org.a.App//stable", log)
        self.assertIn("uninstall --user -y --noninteractive org.a.App//stable", log)
        self.assertNotIn("--delete-data", log)
        self.assertTrue(self.marker())

    def test_an_app_already_shared_only_loses_its_user_copy(self):
        self.system_has.write_text("org.a.App//stable\n")
        log = self.run_share("org.a.App\tstable\tflathub\n")
        self.assertNotIn("install --system", log)
        self.assertIn("uninstall --user -y --noninteractive org.a.App//stable", log)

    def test_an_app_from_another_remote_stays_the_users(self):
        log = self.run_share("org.b.App\tstable\tmy-remote\n")
        self.assertNotIn("install --system", log)
        self.assertNotIn("uninstall --user -y --noninteractive org.b.App", log)
        self.assertTrue(self.marker())

    def test_a_failed_install_removes_nothing_and_tries_again_next_login(self):
        log = self.run_share("org.a.App\tstable\tflathub\n", fail=True)
        self.assertNotIn("uninstall --user -y --noninteractive org.a.App", log)
        self.assertFalse(self.marker())

    def test_a_standard_user_keeps_their_apps(self):
        log = self.run_share("org.a.App\tstable\tflathub\n", groups="user audio")
        self.assertEqual("", log)
        self.assertFalse(self.marker())

    def test_it_runs_once(self):
        self.run_share("org.a.App\tstable\tflathub\n")
        self.log.unlink()
        self.assertEqual("", self.run_share("org.a.App\tstable\tflathub\n"))

    def test_it_starts_at_login(self):
        entry = AUTOSTART.read_text(encoding="utf-8")
        self.assertIn("Exec=/usr/local/bin/spaced-flatpak-share", entry)
        self.assertTrue(os.access(SCRIPT, os.X_OK))


if __name__ == "__main__":
    unittest.main()
