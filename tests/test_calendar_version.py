"""The January rollover must work for both APT and the upgrade gates."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
CALENDAR = ROOT / "scripts/calendar-version.sh"


class CalendarTests(unittest.TestCase):
    def test_sortable_suffix(self):
        for name, expected in (("12.26.4", "26.12.4"), ("1.27", "27.1"),
                               ("1.27.2", "27.1.2")):
            self.assertEqual(subprocess.check_output([CALENDAR, name], text=True).strip(),
                             expected)

    @unittest.skipUnless(shutil.which("dpkg"), "requires Debian version comparison")
    def test_previous_tag_before_and_after_january(self):
        with tempfile.TemporaryDirectory() as repo:
            def git(*args):
                subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True)

            git("init")
            git("-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                "commit", "--allow-empty", "-m", "fixture")
            for tag in ("v12.26.4", "v1.27", "v1.27.1", "v1.27.2-rc1", "v2.27"):
                git("tag", tag)
            for version, expected in (("1.27", "v12.26.4"), ("2.27", "v1.27.1")):
                self.assertEqual(subprocess.check_output(
                    [CALENDAR, version, "--previous"], cwd=repo, text=True).strip(), expected)

    @unittest.skipUnless(shutil.which("dpkg"), "requires Debian version comparison")
    def test_native_packages_supersede_december(self):
        for package in ("meta", "mate-default-settings", "themes", "nm-focus"):
            control = ROOT / f"packages/spaced-{package}/DEBIAN/control"
            version = next(line.split()[1] for line in control.read_text().splitlines()
                           if line.startswith("Version:"))
            subprocess.run(["dpkg", "--compare-versions", version, "gt", "12.26.4-1"],
                           check=True)
