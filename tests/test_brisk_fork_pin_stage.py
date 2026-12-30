"""The ISO only takes a Brhysk build from the pinned fork commit (#619).

The package version does not change with a new pin, so a build left from an
older pin passed stage-brisk-menu.sh --check and the 1.27 ISO shipped the old
menu. The build records the commit; the stage check compares it to the pin.
"""
import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "scripts/iso/build-brisk-menu.sh"
STAGE = ROOT / "scripts/iso/stage-brisk-menu.sh"


def version():
    calendar = subprocess.run([str(ROOT / "scripts/calendar-version.sh"),
                               (ROOT / "VERSION").read_text(encoding="utf-8").strip()],
                              capture_output=True, text=True, check=True).stdout.strip()
    return f"0.7.0-1+spaced{calendar}"


def fake_deb(directory, commit, depends="mate-panel (>= 1.22.0), libgtk-3-0t64 (>= 3.19.12)"):
    stage = Path(directory) / "stage"
    (stage / "DEBIAN").mkdir(parents=True)
    fields = [f"Package: mate-applet-brisk-menu", f"Version: {version()}",
              "Architecture: amd64", "Maintainer: rhY <noreply@spacedlinux.org>",
              "Description: test", f"Depends: {depends}"]
    if commit:
        fields.append(f"Spaced-Fork-Commit: {commit}")
    (stage / "DEBIAN/control").write_text("\n".join(fields) + "\n", encoding="utf-8")
    artifacts = Path(directory) / "artifacts"
    artifacts.mkdir()
    subprocess.run(["dpkg-deb", "--build", str(stage),
                    str(artifacts / f"mate-applet-brisk-menu_{version()}_amd64.deb")],
                   check=True, capture_output=True)
    return artifacts


class BriskForkPinStageTests(unittest.TestCase):
    def pinned(self):
        return re.search(r"^FORK_COMMIT=([0-9a-f]{40})$", BUILD.read_text(encoding="utf-8"), re.M).group(1)

    def check(self, commit):
        with tempfile.TemporaryDirectory() as directory:
            artifacts = fake_deb(directory, commit)
            return subprocess.run([str(STAGE), "--check"], capture_output=True, text=True,
                                  env={**os.environ, "SPACED_BRISK_MENU_ARTIFACT_DIR": str(artifacts)})

    def test_a_build_from_the_pin_is_taken(self):
        self.assertEqual(self.check(self.pinned()).returncode, 0)

    def test_a_build_from_another_commit_is_refused(self):
        result = self.check("01a91e757fe490f603dbc152a74d905df92cab06")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("not the pinned", result.stderr)

    def test_a_build_without_a_recorded_commit_is_refused(self):
        self.assertNotEqual(self.check(None).returncode, 0)

    def test_a_build_without_library_dependencies_is_refused(self):
        # dpkg-shlibdeps can fail quietly on a plain-host build.
        with tempfile.TemporaryDirectory() as directory:
            artifacts = fake_deb(directory, self.pinned(), depends="mate-panel (>= 1.22.0)")
            result = subprocess.run([str(STAGE), "--check"], capture_output=True, text=True,
                                    env={**os.environ, "SPACED_BRISK_MENU_ARTIFACT_DIR": str(artifacts)})
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("no library dependencies", result.stderr)

    def test_the_build_records_the_pin(self):
        self.assertIn("Spaced-Fork-Commit: %s", BUILD.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
