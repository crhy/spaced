"""Rows a07-18 and a07-19: the image build targets must do what they claim.

a07-18: `lb build` ran without SOURCE_DATE_EPOCH, so the squashfs, ISO
metadata and GRUB/EFI images were stamped with the current time and two
builds of one commit could never be compared byte for byte. The recipe now
exports the last commit's epoch.

a07-19: `iso-test-safe` claimed a "safe resolution" but never passed
SAFE_XRES/SAFE_YRES to QEMU, so the test booted at whatever resolution the
virtual VGA chose. The recipe now passes the geometry through -global
VGA.xres/VGA.yres, the mechanism scripts/vm/qemu/smoke-iso.sh already uses.
"""
from pathlib import Path
import subprocess
import unittest


ROOT = Path(__file__).resolve().parents[1]


def make_dry_run(target):
    result = subprocess.run(['make', '-n', target], cwd=ROOT,
                            capture_output=True, text=True, timeout=120)
    assert result.returncode == 0, result.stderr
    return result.stdout


class ReproducibleBuildTests(unittest.TestCase):
    def test_lb_build_exports_the_last_commit_epoch(self):
        expected = subprocess.run(['git', 'log', '-1', '--format=%ct'],
                                  cwd=ROOT, capture_output=True, text=True,
                                  timeout=30).stdout.strip()
        self.assertTrue(expected.isdigit())
        dry_run = make_dry_run('lb-build')
        self.assertIn(f'SOURCE_DATE_EPOCH="{expected}"', dry_run)


class SafeResolutionTests(unittest.TestCase):
    def test_iso_test_safe_boots_at_the_resolution_it_advertises(self):
        dry_run = make_dry_run('iso-test-safe')
        self.assertIn('-global VGA.xres=1920', dry_run)
        self.assertIn('-global VGA.yres=1080', dry_run)


if __name__ == '__main__':
    unittest.main()