#!/usr/bin/env python3
"""Issue #601: notice when Devuan publishes a newer version of a patched source.

scripts/check-patched-upstream.sh compares every patches/ source version with
Devuan ceres' current one. These tests drive it against a fixture Sources
index and fixture changelogs (no network): the two sources whose fixture
version is newer must be reported as newer with their changelog line and the
security-fix verdict; the two at the same version must be reported up to date;
and the release refusal must fire only for a divergence older than 14 days
without a written reason in config/patched-upstream-accepted.txt.
"""
import datetime
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/check-patched-upstream.sh"

SOURCES = """\
Package: compiz
Version: 2:0.8.18-10
Architecture: source
Maintainer: Devuan <devuan@example.org>
Description: fake fixture

Package: mate-panel
Version: 1.28.1
Architecture: source
Maintainer: Devuan <devuan@example.org>
Description: fake fixture

Package: marco
Version: 1.26.2-6
Architecture: source
Maintainer: Devuan <devuan@example.org>
Description: fake fixture

Package: elogind
Version: 257.13-1
Architecture: source
Maintainer: Devuan <devuan@example.org>
Description: fake fixture
"""

COMPIZ_CHANGELOG = """\
compiz (2:0.8.18-10) ceres; urgency=medium

  * New upstream point release: fixes CVE-2026-54321 in the plugin loader.
  * Drop the merged framebuffer patch, upstream took it.

 -- Devuan Build <devuan@example.org>  Mon, 23 Nov 2026 10:00:00 +0100

compiz (2:0.8.18-9) ceres; urgency=high

  * Previous entry, older than the one above.

 -- Devuan Build <devuan@example.org>  Mon, 1 Sep 2026 10:00:00 +0100
"""

PANEL_CHANGELOG = """\
mate-panel (1.28.1) ceres; urgency=medium

  * New upstream release, nothing special here.

 -- Devuan Build <devuan@example.org>  Mon, 23 Nov 2026 10:00:00 +0100
"""


class PatchedUpstreamTests(unittest.TestCase):

    def setUp(self):
        self.work = Path(tempfile.mkdtemp(prefix="patched-upstream-"))
        self.sources = self.work / "Sources"
        self.sources.write_text(SOURCES, encoding="utf-8")
        self.changelogs = self.work / "changelogs"
        self.changelogs.mkdir()
        (self.changelogs / "compiz.changelog").write_text(COMPIZ_CHANGELOG,
                                                           encoding="utf-8")
        (self.changelogs / "mate-panel.changelog").write_text(PANEL_CHANGELOG,
                                                              encoding="utf-8")
        self.state = self.work / "divergence.txt"
        self.accepted = self.work / "accepted.txt"

    def run_script(self, *args):
        self.assertTrue(SCRIPT.is_file(), "scripts/check-patched-upstream.sh missing")
        return subprocess.run(
            ["bash", str(SCRIPT), "--sources", str(self.sources),
             "--offline", "--changelogs", str(self.changelogs),
             "--state", str(self.state), "--accepted", str(self.accepted),
             *args],
            capture_output=True, text=True, cwd=ROOT)

    def test_reports_which_source_is_newer(self):
        result = self.run_script()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIsNotNone(
            re.search(r"^compiz: .*Devuan newer", result.stdout, re.M),
            result.stdout)
        self.assertIsNotNone(
            re.search(r"^mate-panel: .*Devuan newer", result.stdout, re.M),
            result.stdout)
        self.assertIsNotNone(
            re.search(r"^marco: .*up to date", result.stdout, re.M),
            result.stdout)
        self.assertIsNotNone(
            re.search(r"^elogind: .*up to date", result.stdout, re.M),
            result.stdout)
        self.assertIn("2:0.8.18-10", result.stdout)
        self.assertIn("1.28.1", result.stdout)

    def test_reports_changelog_line_and_security_verdict(self):
        result = self.run_script()
        self.assertEqual(result.returncode, 0, result.stderr)
        compiz_block = re.search(r"^compiz:.*$(?:\n^  .*$)*", result.stdout, re.M)
        self.assertIsNotNone(compiz_block, result.stdout)
        block = compiz_block.group(0)
        self.assertIn("CVE-2026-54321", block)
        self.assertRegex(block, r"security fix named: yes")
        panel_block = re.search(r"^mate-panel:.*$(?:\n^  .*$)*", result.stdout, re.M)
        self.assertIsNotNone(panel_block, result.stdout)
        self.assertRegex(panel_block.group(0), r"security fix named: no")

    def test_release_refuses_divergence_older_than_14_days(self):
        old = (datetime.date.today() - datetime.timedelta(days=20)).isoformat()
        self.state.write_text(f"compiz {old}\nmate-panel {old}\n", encoding="utf-8")
        result = self.run_script("--release-check")
        self.assertEqual(result.returncode, 1,
                         f"release must refuse an old divergence:\n{result.stdout}")
        self.assertIn("compiz", result.stdout)
        self.assertIn("mate-panel", result.stdout)

    def test_release_passes_with_a_written_reason(self):
        old = (datetime.date.today() - datetime.timedelta(days=20)).isoformat()
        self.state.write_text(f"compiz {old}\nmate-panel {old}\n", encoding="utf-8")
        self.accepted.write_text(
            "# source|reason\n"
            "compiz|waiting for upstream review of the gwd fixes\n"
            "mate-panel|applet set tested against 1.27.1-6 repairs\n",
            encoding="utf-8")
        result = self.run_script("--release-check")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_release_passes_while_divergence_is_young(self):
        recent = (datetime.date.today() - datetime.timedelta(days=3)).isoformat()
        self.state.write_text(f"compiz {recent}\n", encoding="utf-8")
        result = self.run_script("--release-check")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_state_update_records_first_seen_dates(self):
        self.state.write_text("mate-panel 2026-12-01\n", encoding="utf-8")
        result = self.run_script("--update-state")
        self.assertEqual(result.returncode, 0, result.stderr)
        lines = dict(line.split() for line in
                     self.state.read_text(encoding="utf-8").splitlines() if line)
        self.assertEqual(lines["mate-panel"], "2026-12-01",
                         "an existing first-seen date must be kept")
        self.assertIn("compiz", lines, "a new divergence must be recorded")


if __name__ == "__main__":
    unittest.main()