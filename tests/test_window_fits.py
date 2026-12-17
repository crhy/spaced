"""Issue #494: the shipped Spaced Update window must fit the monitor workarea
and keep its action buttons visible.  The overlay is what users run (AGENTS.md),
so the geometry guarantee is proven here against the real overlay App under
Xvfb at the geometries from the issue report and at scale 2, where a 1080p
panel leaves 960x540 logical pixels.  See tests/window_fit_probe.py for what
is measured and what is fake."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
PROBE = ROOT / "tests" / "window_fit_probe.py"


@unittest.skipUnless(shutil.which("xvfb-run") and shutil.which("Xvfb"), "requires Xvfb")
class WindowFitsTests(unittest.TestCase):
    def run_probe(self, screen, gdk_scale=None):
        env = dict(os.environ, NO_AT_BRIDGE="1")
        if gdk_scale is None:
            env.pop("GDK_SCALE", None)
        else:
            env["GDK_SCALE"] = str(gdk_scale)
        result = subprocess.run(
            [
                "xvfb-run",
                "-a",
                f"--server-args=-screen 0 {screen}x24",
                sys.executable,
                str(PROBE),
            ],
            capture_output=True,
            text=True,
            timeout=300,
            env=env,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("PROBE_ALL_OK", result.stdout)
        self.assertGreaterEqual(
            result.stdout.count("PROBE ok "), 5, "the probe checked too little"
        )

    def test_window_fits_1920x1080(self):
        self.run_probe("1920x1080")

    def test_window_fits_1366x768(self):
        # Before the fix the window's minimum content height (~803px) exceeded
        # this screen and the action row fell below the visible area (#494).
        self.run_probe("1366x768")

    def test_window_fits_1920x1080_at_scale_2(self):
        # A 1080p panel at scale 2 leaves 960x540 logical pixels; the window
        # must still fit and the buttons stay reachable.
        self.run_probe("1920x1080", gdk_scale=2)


if __name__ == "__main__":
    unittest.main()