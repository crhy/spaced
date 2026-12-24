"""The soak runs once per release line (month.year): the first published tag of
the line soaks it, later patch releases skip it. SPACED_SOAK=1 forces it.

Drives scripts/release-gate.sh in DRY_RUN mode inside throwaway git repos with
specific VERSION files and tags, so every branch of the decision is pinned:
first release of a month runs it, a later one skips it, January after December
runs it, the candidate already tagged skips it, and SPACED_SOAK=1 forces it.
"""

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RELEASE_GATE = ROOT / "scripts" / "release-gate.sh"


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


if __name__ == "__main__":
    unittest.main()