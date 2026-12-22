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


class TransitionStagingTests(unittest.TestCase):
    def test_prepare_stages_the_transition_package_before_the_local_packages(self):
        dry_run = make_dry_run('prepare')
        self.assertIn('scripts/iso/stage-transition-packages.sh', dry_run)
        self.assertLess(dry_run.index('stage-transition-packages.sh'),
                        dry_run.index('build-local-packages.sh'))

    def test_the_transition_stager_lands_its_pinned_package_in_the_output(self):
        import os
        import subprocess as sp
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            bin_dir = Path(tmp) / 'bin'
            bin_dir.mkdir()
            for tool, body in {
                'curl': '#!/bin/sh\nwhile [ $# -gt 0 ]; do case "$1" in -o|--output) shift; touch "$1" ;; esac; shift; done\n',
                'sha256sum': '#!/bin/sh\nexit 0\n',
            }.items():
                path = bin_dir / tool
                path.write_text(body)
                path.chmod(0o755)
            output = Path(tmp) / 'local-packages'
            env = dict(os.environ, PATH=f'{bin_dir}:/usr/bin:/bin',
                       LOCAL_PACKAGE_OUTPUT=str(output))
            result = sp.run(['bash', str(ROOT / 'scripts/iso/stage-transition-packages.sh')],
                            env=env, capture_output=True, text=True, timeout=60)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue((output / 'xkb-data_2.47-1_all.deb').exists())


if __name__ == '__main__':
    unittest.main()