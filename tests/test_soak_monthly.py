"""The soak runs once per release line (month.year): the first published tag of
the line soaks it, later patch releases skip it. SPACED_SOAK=1 forces it.

Drives scripts/release-gate.sh in DRY_RUN mode inside throwaway git repos with
specific VERSION files and tags, so every branch of the decision is pinned:
first release of a month runs it, a later one skips it, January after December
runs it, the candidate already tagged skips it, and SPACED_SOAK=1 forces it.
"""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RELEASE_GATE = ROOT / "scripts" / "release-gate.sh"
ANALYZER = ROOT / "scripts" / "vm" / "soak" / "analyze-soak.py"


def run_gate_dry(version, tags, spaced_soak=None):
    """Run release-gate.sh in DRY_RUN in a temp repo with the given VERSION and tags."""
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        scripts_dir = tmp / "scripts"
        scripts_dir.mkdir()
        (scripts_dir / "release-gate.sh").write_text(
            (ROOT / "scripts" / "release-gate.sh").read_text(encoding="utf-8"))
        (tmp / "VERSION").write_text(version + "\n")
        subprocess.run(["git", "init", "-q"], cwd=tmp, check=True)
        subprocess.run(["git", "config", "user.email", "test@test"], cwd=tmp, check=True)
        subprocess.run(["git", "config", "user.name", "test"], cwd=tmp, check=True)
        (tmp / "dummy").write_text("x")
        subprocess.run(["git", "add", "dummy"], cwd=tmp, check=True)
        subprocess.run(["git", "commit", "-qm", "init"], cwd=tmp, check=True)
        for tag in tags:
            subprocess.run(["git", "tag", tag], cwd=tmp, check=True)

        env = dict(os.environ)
        env["DRY_RUN"] = "1"
        if spaced_soak is not None:
            env["SPACED_SOAK"] = str(spaced_soak)
        proc = subprocess.run(
            ["bash", str(scripts_dir / "release-gate.sh")],
            cwd=tmp, env=env, capture_output=True, text=True,
        )
        return proc


class SoakMonthlyTest(unittest.TestCase):
    def test_first_release_of_month_runs_soak(self):
        proc = run_gate_dry("12.26", ["v12.26"])
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("soak-gate (full length)", proc.stdout)
        self.assertNotIn("SKIPPED", proc.stdout)

    def test_later_release_skips_soak(self):
        proc = run_gate_dry("12.26.4", ["v12.26", "v12.26.4"])
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("SKIPPED (12.26 was soaked with v12.26)", proc.stdout)

    def test_january_after_december_runs_soak(self):
        proc = run_gate_dry("1.27", ["v12.26"])
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("soak-gate (full length)", proc.stdout)
        self.assertNotIn("SKIPPED", proc.stdout)

    def test_candidate_already_tagged_skips(self):
        proc = run_gate_dry("12.26.4", ["v12.26", "v12.26.4"])
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("SKIPPED", proc.stdout)

    def test_spaced_soak_forces_run(self):
        proc = run_gate_dry("12.26.4", ["v12.26", "v12.26.4"], spaced_soak=1)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("soak-gate (full length)", proc.stdout)
        self.assertNotIn("SKIPPED", proc.stdout)


PS_SNAPSHOT = (
    "1 0 root bash /sbin/init\n"
    "2 1 root kworker/0:1-events [kworker/0:1H]\n"
    "3 1 root bash /usr/bin/spaced-monitor\n"
)
RSS_SNAPSHOT = "1 1024\n2 64\n3 2048\n"


def run_analyzer(action_rows, setup_lines=None):
    """Run analyze-soak.py over a fabricated guest directory with the given
    actions.tsv rows (action, rc) and optional setup.txt lines."""
    tmp = Path(tempfile.mkdtemp())
    guest = tmp / "guest"
    samples = guest / "samples"
    samples.mkdir(parents=True)
    base = 1700000000
    for i in range(4):
        epoch = base + i * 30
        (samples / f"{epoch}.ps").write_text(PS_SNAPSHOT, encoding="utf-8")
        (samples / f"{epoch}.rss").write_text(RSS_SNAPSHOT, encoding="utf-8")
    (guest / "services.tsv").write_text(
        f"{base}\tcron\t0\tcron is running\n"
        f"{base + 90}\tcron\t0\tcron is running\n", encoding="utf-8")
    (guest / "dmesg.txt").write_text("Linux version 6.1.0\n", encoding="utf-8")
    (guest / "seed.txt").write_text("12345\n", encoding="utf-8")
    (guest / "DONE").touch()
    if setup_lines is not None:
        (guest / "setup.txt").write_text(
            "".join(line + "\n" for line in setup_lines), encoding="utf-8")
    rows = "".join(f"{base + i}\t{action}\t{rc}\t1\n"
                   for i, (action, rc) in enumerate(action_rows))
    (guest / "actions.tsv").write_text(rows, encoding="utf-8")
    proc = subprocess.run(
        [sys.executable, str(ANALYZER),
         "--guest", str(guest),
         "--budgets", str(ROOT / "config" / "memory-budgets.txt"),
         "--singletons", str(ROOT / "config" / "singleton-processes.txt"),
         "--report", str(tmp / "report"),
         "--out", str(tmp / "summary.txt")],
        capture_output=True, text=True,
    )
    return proc


class BusyAnalyzerTest(unittest.TestCase):
    def test_all_pass_actions_pass(self):
        proc = run_analyzer([("caja", 0)] * 100 + [("pluma", 0)] * 100)
        self.assertEqual(proc.returncode, 0, proc.stdout)
        self.assertIn("PASS", proc.stdout)

    def test_three_consecutive_failures_fail_the_run(self):
        proc = run_analyzer([("caja", 0)] * 97 + [("caja", 1)] * 3)
        self.assertEqual(proc.returncode, 1)
        self.assertIn("action caja failed in 3 of 100 attempts", proc.stdout)
        self.assertIn("longest run 3", proc.stdout)

    def test_two_failures_in_twenty_fail_on_rate(self):
        proc = run_analyzer([("caja", 0)] * 18 + [("caja", 1)] * 2)
        self.assertEqual(proc.returncode, 1)
        self.assertIn("action caja failed in 2 of 20 attempts", proc.stdout)

    def test_one_failure_in_twenty_is_exactly_five_percent_passes(self):
        proc = run_analyzer([("caja", 0)] * 19 + [("caja", 1)] * 1)
        self.assertEqual(proc.returncode, 0, proc.stdout)

    def test_two_consecutive_in_forty_is_five_percent_passes(self):
        proc = run_analyzer([("caja", 0)] * 38 + [("caja", 1)] * 2)
        self.assertEqual(proc.returncode, 0, proc.stdout)

    def test_missing_command_is_a_setup_failure(self):
        proc = run_analyzer([("caja", 0)] * 10, setup_lines=["missing: paplay"])
        self.assertEqual(proc.returncode, 1)
        self.assertIn("test setup", proc.stdout)
        self.assertIn("paplay", proc.stdout)

    def test_suspend_not_tested_is_reported_once_and_passes(self):
        proc = run_analyzer([("suspend-not-tested", 0)] * 1)
        self.assertEqual(proc.returncode, 0, proc.stdout)
        self.assertIn("suspend: not tested", proc.stdout)


if __name__ == "__main__":
    unittest.main()