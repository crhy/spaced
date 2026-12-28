"""Issue #601: every patch in patches/ is live against its pinned source.

Each source with patches is prepared through its build script's --prepare-only
(the pinned archives are downloaded, hashed and the whole series applied), and
then each patch's own added lines are read back from the prepared tree. A patch
removed from the series loses its marker and fails here; an upstream that moved
past the patch fails when the series no longer applies. Sources whose runtime
behaviour has a dedicated test (scripts/tests/titlebar-hit-test.sh,
tests/test_compiz_vblank_wait.py, tests/test_mate_panel_applet_retry.py, the
release KVM poweroff check) keep those tests; this guard is the floor for all.
"""
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BUILD = {
    "brisk-menu": "build-brisk-menu.sh",
    "caja": "build-caja.sh",
    "compiz": "build-compiz.sh",
    "compiz-plugins-main": "build-compiz-plugins-main.sh",
    "elogind": "build-elogind.sh",
    "glycin": "build-glycin.sh",
    "libmatekbd": "build-libmatekbd.sh",
    "marco": "build-marco.sh",
    "mate-control-center": "build-mate-control-center.sh",
    "mate-panel": "build-mate-panel.sh",
}


def patch_targets(patch_path):
    """[(target path, added lines)] for every file the patch touches."""
    files = []
    current = None
    for line in patch_path.read_text(errors="replace").splitlines():
        if line.startswith("+++ "):
            target = line[4:].split("\t")[0]
            current = (re.sub(r"^b/", "", target), [])
            files.append(current)
        elif line.startswith(("--- ", "diff ")):
            current = None
        elif current is not None and line.startswith("+"):
            current[1].append(line[1:])
    return files


def marker(added):
    """The patch's most distinctive added line."""
    best = ""
    for line in added:
        stripped = line.rstrip()
        if len(stripped.strip()) >= 12 and len(stripped) > len(best):
            best = stripped
    if not best:
        for line in added:
            if len(line.rstrip().strip()) >= 4:
                return line.rstrip()
    return best


class PatchGuardTests(unittest.TestCase):

    def test_every_patch_is_present_in_the_prepared_source(self):
        for name, script in BUILD.items():
            with self.subTest(source=name), tempfile.TemporaryDirectory() as tmp:
                run = subprocess.run(
                    ["bash", str(ROOT / "scripts/iso" / script), "--prepare-only", tmp],
                    capture_output=True, text=True, check=False)
                if "curl: (" in run.stderr:
                    self.skipTest(f"the pinned {name} sources cannot be downloaded here")
                self.assertEqual(run.returncode, 0, run.stderr[-2000:])
                source = Path((Path(tmp) / "prepared-source").read_text().strip())
                for patch in sorted((ROOT / "patches" / name).glob("*.patch")):
                    for target, added in patch_targets(patch):
                        want = marker(added)
                        self.assertTrue(want, f"{patch.name}: no marker line")
                        found = None
                        for candidate in (source / target,
                                          *source.glob("**/" + Path(target).name)):
                            if candidate.is_file() and want in candidate.read_text(
                                    errors="replace"):
                                found = candidate
                                break
                        self.assertIsNotNone(
                            found,
                            f"{patch.name}: its line {want!r} for {target} is not "
                            f"in the prepared {name} source — the patch is not live")


if __name__ == "__main__":
    unittest.main()