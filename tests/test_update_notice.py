"""#666: Spaced checks for updates daily and says so at login; Never means never."""
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHECK = ROOT / "overlays/etc/cron.daily/spaced-update-check"
NOTIFY = ROOT / "overlays/usr/lib/spaced-linux/spaced-update-notify"
AUTOCHECK = ROOT / "overlays/usr/lib/spaced-linux/spaced-update-autocheck"


class UpdateNoticeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.calls = self.root / "calls"
        self.setting = self.root / "spaced-update-autocheck"
        self.state = self.root / "state"
        self.env = dict(os.environ, PATH=f"{self.bin}:/usr/bin:/bin",
                        SPACED_UPDATE_AUTOCHECK=str(self.setting),
                        SPACED_UPDATE_STATE=str(self.state),
                        SPACED_UPDATE_LOCK=str(self.root / "lock"), CALLS=str(self.calls))
        self.fake("apt-get", 'echo "apt-get $*" >> "$CALLS"\n'
                  'case "$*" in *dist-upgrade*) printf "Inst a\\nInst b\\nConf a\\nInst c\\n" ;; esac')
        self.fake("gdbus", 'echo "(<uint32 4>,)"')
        self.fake("notify-send", 'echo "notify-send $*" >> "$CALLS"; cat "$CALLS.answer" 2>/dev/null')
        self.fake("spaced-update", 'echo "spaced-update opened" >> "$CALLS"')

    def fake(self, name, body):
        path = self.bin / name
        path.write_text(f"#!/bin/sh\n{body}\n")
        path.chmod(0o755)

    def run_script(self, script):
        result = subprocess.run(["sh", str(script)], env=self.env, capture_output=True,
                                text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)

    def calls_text(self):
        return self.calls.read_text() if self.calls.exists() else ""

    def test_the_daily_check_counts_what_is_waiting(self):
        self.run_script(CHECK)
        self.assertEqual((self.state / "pending").read_text(), "3\n")
        self.assertIn("apt-get -qq -o Acquire::Languages=none update", self.calls_text())

    def test_a_metered_connection_downloads_nothing(self):
        self.fake("gdbus", 'echo "(<uint32 1>,)"')
        self.run_script(CHECK)
        self.assertEqual(self.calls_text(), "")

    def test_never_means_no_check_and_no_notice(self):
        self.setting.write_text("never\n")
        self.state.mkdir()
        (self.state / "pending").write_text("5\n")
        self.run_script(CHECK)
        self.run_script(NOTIFY)
        self.assertEqual(self.calls_text(), "")

    def test_the_login_notice_names_the_count_and_opens_spaced_update(self):
        self.state.mkdir()
        (self.state / "pending").write_text("3\n")
        Path(str(self.calls) + ".answer").write_text("open\n")
        self.run_script(NOTIFY)
        text = self.calls_text()
        self.assertIn("3 updates are ready to install.", text)
        self.assertIn("--action=open=Open Spaced Update", text)
        self.assertIn("spaced-update opened", text)

    def test_nothing_waiting_means_no_notice(self):
        self.state.mkdir()
        (self.state / "pending").write_text("0\n")
        self.run_script(NOTIFY)
        self.assertEqual(self.calls_text(), "")

    def test_the_setting_helper_accepts_only_daily_or_never(self):
        text = AUTOCHECK.read_text()
        self.assertIn("daily) rm -f /etc/spaced-update-autocheck", text)
        self.assertIn("never) printf 'never\\n' > /etc/spaced-update-autocheck", text)
        bad = subprocess.run(["sh", str(AUTOCHECK), "weekly"], capture_output=True)
        self.assertEqual(bad.returncode, 2)

    def test_it_is_wired_into_the_session_and_the_package(self):
        entry = (ROOT / "overlays/etc/xdg/autostart/spaced-update-notify.desktop").read_text()
        self.assertIn("Exec=/usr/lib/spaced-linux/spaced-update-notify", entry)
        build = (ROOT / "scripts/iso/build-local-packages.sh").read_text()
        self.assertIn("etc/cron.daily/spaced-update-check", build)
        self.assertIn("etc/xdg/autostart/spaced-update-notify.desktop", build)
        policy = (ROOT / "overlays/usr/share/polkit-1/actions/com.spacedlinux.update.policy").read_text()
        self.assertIn("/usr/lib/spaced-linux/spaced-update-autocheck", policy)


if __name__ == "__main__":
    unittest.main()
