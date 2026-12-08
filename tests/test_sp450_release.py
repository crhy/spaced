#!/usr/bin/env python3
"""The one release command (issue #450): `make release VERSION=...`.

These tests never build: every run is a dry run or a stub that exits during
argument handling, so no VM, network, root, display or hardware is needed.
They pin the parts the release depends on: the dry run lists every step and
gate the last release ran (read from docs/release/steps.md, recorded before
the per-release scripts were stubbed), no step is version-hardcoded in
scripts/release.sh, the per-version facts come only from config/releases.yaml,
and the old per-release scripts are stubs that point at the command.
"""

import os
import re
import shutil
import subprocess
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
RELEASE_SH = ROOT / "scripts/release.sh"
MAKEFILE = ROOT / "Makefile"
FACTS = ROOT / "config/releases.yaml"
STEPS_DOC = ROOT / "docs/release/steps.md"
STUBS = [
    "scripts/build-rc-11263.sh",
    "scripts/build-rc-11264.sh",
    "scripts/release-gates-11264.sh",
    "scripts/installed-gates-11264.sh",
]
VERSION = "12.26"
VERSION_RE = r"^(?:[1-9]|1[0-2])\.[0-9]{2}(?:\.[0-9]+)?$"
ENV = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}


def run(cmd, *args):
    return subprocess.run([*cmd, *args], cwd=ROOT, env=ENV, text=True,
                          capture_output=True, timeout=120)


def step_ids():
    """The step ids recorded in docs/release/steps.md, in run order."""
    text = STEPS_DOC.read_text(encoding="utf-8")
    block = re.search(r"```\n(.*?)```", text, re.S)
    assert block, "docs/release/steps.md has no fenced step-id block"
    ids = [line.strip() for line in block.group(1).splitlines() if line.strip()]
    assert ids, "the step-id block in docs/release/steps.md is empty"
    return ids


def releases():
    return yaml.safe_load(FACTS.read_text(encoding="utf-8"))["releases"]


class ReleaseCommandTests(unittest.TestCase):
    def test_release_sh_has_no_hardcoded_version(self):
        text = RELEASE_SH.read_text(encoding="utf-8")
        self.assertNotRegex(text, r"11\.26\.[0-9]")
        self.assertNotRegex(text, r"\b(?:[1-9]|1[0-2])\.[0-9]{2}(?:\.[0-9]+)?\b")

    def test_make_release_calls_the_driver(self):
        text = MAKEFILE.read_text(encoding="utf-8")
        self.assertIn("scripts/release.sh", text)

    def test_dry_run_lists_every_step(self):
        result = run(["make", "release", f"VERSION={VERSION}", "DRY_RUN=1"])
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        for step_id in step_ids():
            self.assertIn(f"step {step_id}:", result.stdout)

    def test_dry_run_upgrade_bases_come_from_releases_yaml(self):
        result = run(["make", "release", f"VERSION={VERSION}", "DRY_RUN=1"])
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        bases = releases()[VERSION]["upgrade_from"]
        self.assertTrue(bases)
        for base in bases:
            self.assertIn(f"UPGRADE_BASE_VERSION={base}", result.stdout)

    def test_unknown_version_is_refused(self):
        result = run(["make", "release", "VERSION=1.27", "DRY_RUN=1"])
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("no facts", result.stdout + result.stderr)

    def test_stub_scripts_point_to_the_release_command(self):
        for stub in STUBS:
            result = run(["bash", str(ROOT / stub)])
            self.assertEqual(result.returncode, 1, stub)
            self.assertIn("use: make release VERSION=...",
                          result.stdout + result.stderr)

    def test_releases_yaml_facts_are_well_formed(self):
        self.assertIn(VERSION, releases())
        for version, entry in releases().items():
            self.assertRegex(str(version), VERSION_RE)
            bases = entry["upgrade_from"]
            self.assertTrue(bases)
            for base in bases:
                self.assertRegex(str(base), VERSION_RE)

    def test_release_sh_parses(self):
        result = run(["bash", "-n", str(RELEASE_SH)])
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_shellcheck_is_clean(self):
        shellcheck = shutil.which("shellcheck")
        if shellcheck is None:
            self.skipTest("shellcheck is not installed")
        version = subprocess.run([shellcheck, "--version"], text=True,
                                 capture_output=True, timeout=30).stdout
        found = re.search(r"version: (\d+)\.(\d+)", version)
        if not found or (int(found[1]), int(found[2])) < (0, 10):
            self.skipTest("shellcheck 0.10 or newer is required")
        result = run([shellcheck, str(RELEASE_SH)])
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_make_dry_run_target_parses(self):
        result = run(["make", "-n", "release", f"VERSION={VERSION}", "DRY_RUN=1"])
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()