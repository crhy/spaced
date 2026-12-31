"""The one release command: make release VERSION=<month.year[.n]> (issue #450).

Drives scripts/release.sh directly: the dry run must list every gate the
per-release scripts used to hard-code, in order; no step may hard-code a
version; bad and mismatching VERSIONs are refused; the per-release stubs
point at the command; the sudo askpass helper is mode 0700 and removed.
"""

import os
import re
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RELEASE_SCRIPT = ROOT / "scripts" / "release.sh"
VERSION = (ROOT / "VERSION").read_text(encoding="utf-8").strip()

# Every gate, in lane order (host, live, installed, people; the lanes run side
# by side, the dry run lists them one lane after another).
# apt-repo runs first, right after the ISO build, so a package whose rebuilt
# bytes clash with the published version stops the run before the VM gates.
GATES = [
    "apt-repo",
    "printing-gate",
    "screen-fit-gate",
    "iso-smoke-kvm",
    "iso-smoke-kvm-efi",
    "live-checks",  # #496: home ownership + Flatpak as the desktop user
    "network-services-gate",
    "published-upgrade-network-gate",
    "reboot-loop",
    "idle-duplicates-gate",
    "install-encrypted",
    "install-reuse-home",
    "undo-update-gate",
    "boot-fallback-gate",
    "multiuser-gate",
    "boot-streak (3 boots)",
    "soak-gate (20 min, desktop in use)",
]

STUBS = [
    "scripts/build-rc-11263.sh",
    "scripts/build-rc-11264.sh",
    "scripts/release-gates-11264.sh",
    "scripts/installed-gates-11264.sh",
]


def run_release(**env_overrides):
    env = dict(os.environ)
    env.pop("SPACED_SUDO_PW", None)
    env.update(env_overrides)
    return subprocess.run(
        ["bash", str(RELEASE_SCRIPT)],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
    )


class ReleaseCommandTest(unittest.TestCase):
    def test_dry_run_lists_every_gate_in_order(self):
        proc = run_release(VERSION=VERSION, DRY_RUN="1")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn(f"release {VERSION}: 0 failed", proc.stdout)
        positions = []
        for gate in GATES:
            match = re.search(rf"STEP: {re.escape(gate)}$", proc.stdout, re.M)
            self.assertIsNotNone(match, f"dry run does not list {gate}")
            positions.append(match.start())
        self.assertEqual(positions, sorted(positions), "gates are not in order")

    def test_no_version_literal_in_release_script(self):
        text = RELEASE_SCRIPT.read_text(encoding="utf-8")
        match = re.search(r"\b\d{1,2}\.\d{2}(\.\d+)?\b", text)
        if match:
            self.fail(f"scripts/release.sh hard-codes a version: {match.group(0)!r}")

    def test_bad_version_is_refused(self):
        proc = run_release(VERSION="", DRY_RUN="1")
        self.assertNotEqual(proc.returncode, 0)
        for bad in ["not-a-version", "13.26", "1.2", "12.260", "0.26", "11.26.4.x"]:
            proc = run_release(VERSION=bad, DRY_RUN="1")
            self.assertNotEqual(proc.returncode, 0, bad)
            self.assertIn("invalid VERSION", proc.stderr, bad)

    def test_version_mismatch_with_version_file_is_refused(self):
        other = "1.26" if VERSION != "1.26" else "2.26"
        proc = run_release(VERSION=other, DRY_RUN="1")
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("does not match the VERSION file", proc.stderr)

    def test_stubs_exit_1_with_pointer(self):
        for stub in STUBS:
            proc = subprocess.run(
                ["bash", str(ROOT / stub)], cwd=ROOT, capture_output=True, text=True
            )
            self.assertNotEqual(proc.returncode, 0, stub)
            self.assertIn("use: make release VERSION=", proc.stderr, stub)

    def test_askpass_file_is_0700_and_removed(self):
        env = dict(os.environ)
        env.pop("SPACED_SUDO_PW", None)
        script = (
            "source scripts/release.sh || exit 9;"
            "SPACED_SUDO_PW=dummy setup_askpass || exit 9;"
            '[ "$(stat -c %a "$ASKPASS_FILE")" = 700 ] || exit 9;'
            'grep -q SPACED_SUDO_PW "$ASKPASS_FILE" || exit 9;'
            "teardown_askpass;"
            '[ ! -e "$ASKPASS_FILE" ] || exit 9'
        )
        proc = subprocess.run(
            ["bash", "-c", script], cwd=ROOT, env=env, capture_output=True, text=True
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_askpass_is_refused_without_a_password(self):
        env = dict(os.environ)
        env.pop("SPACED_SUDO_PW", None)
        proc = subprocess.run(
            ["bash", "-c", "source scripts/release.sh; if setup_askpass; then exit 1; else exit 0; fi"],
            cwd=ROOT,
            env=env,
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout)


if __name__ == "__main__":
    unittest.main()