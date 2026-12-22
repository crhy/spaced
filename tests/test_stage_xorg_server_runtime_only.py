"""Row a07-03/a07-10: the desktop image stages only the X server's runtime binaries.

The rebuilt X server ships eight binaries from one source. Only the runtime
pair plus the shared pieces (xserver-common, xserver-xorg-core,
xserver-xorg-legacy) belong in the desktop image; the development and source
set (xserver-xorg-dev, xorg-server-source), the alternative servers (xnest,
xserver-xephyr) and headless xvfb go straight to the APT archive. The ABI pin
from issue #298 must stay exactly as it was. Every fixture .deb here is built
on the fly with dpkg-deb; the real build/ trees are never touched.
"""
from pathlib import Path
import os
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
STAGER = ROOT / 'scripts/iso/stage-xorg-server.sh'
REPO_SCRIPT = ROOT / 'scripts/build-apt-repo.sh'
PIN = ROOT / 'overlays/etc/apt/preferences.d/spaced-xorg-abi'
VERSION = '2:21.1.26-1devuan1+spaced12.26'
FILE_VERSION = VERSION.split(':', 1)[1]
RUNTIME = ('xserver-common', 'xserver-xorg-core', 'xserver-xorg-legacy')
ARCHIVE_ONLY = ('xserver-xorg-dev', 'xorg-server-source', 'xnest',
                'xserver-xephyr', 'xvfb')
ALL_PACKAGES = RUNTIME + ARCHIVE_ONLY


def make_deb(out_dir, package):
    """Build a minimal .deb carrying the Package/Version/Architecture the stager checks."""
    stage = tempfile.mkdtemp(prefix='stage-xorg-deb-')
    try:
        debian = Path(stage) / 'DEBIAN'
        debian.mkdir()
        arch = 'all' if package in ('xserver-common', 'xorg-server-source') else 'amd64'
        (debian / 'control').write_text(
            f'Package: {package}\n'
            f'Version: {VERSION}\n'
            f'Architecture: {arch}\n'
            'Maintainer: Spaced runtime test <test@spaced.lan>\n'
            'Description: stage-xorg-server test fixture\n',
            encoding='utf-8')
        target = Path(out_dir) / f'{package}_{FILE_VERSION}_{arch}.deb'
        subprocess.run(['dpkg-deb', '--build', '--root-owner-group', stage, str(target)],
                       check=True, capture_output=True, timeout=120)
        return target
    finally:
        subprocess.run(['rm', '-rf', stage], check=True)


def run_stager(artifacts, output, *args):
    env = dict(os.environ, SPACED_XORG_ARTIFACT_DIR=str(artifacts),
               LOCAL_PACKAGE_OUTPUT=str(output))
    return subprocess.run(['bash', str(STAGER), *args], env=env,
                          capture_output=True, text=True, timeout=120)


class RuntimeOnlyStagingTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.artifacts = Path(self._tmp.name) / 'artifacts'
        self.artifacts.mkdir()
        self.output = Path(self._tmp.name) / 'local-packages'
        self.debs = {package: make_deb(self.artifacts, package) for package in ALL_PACKAGES}

    def staged_names(self):
        return sorted(path.name for path in self.output.iterdir()) if self.output.exists() else []

    def test_image_gets_only_the_x_server_runtime_binaries(self):
        result = run_stager(self.artifacts, self.output)
        self.assertEqual(result.returncode, 0, result.stderr)
        staged = {name.split('_', 1)[0] for name in self.staged_names()}
        self.assertEqual(staged, set(RUNTIME))
        for package in ARCHIVE_ONLY:
            self.assertNotIn(package, staged)

    def test_check_mode_verifies_every_artifact_without_staging(self):
        result = run_stager(self.artifacts, self.output, '--check')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(self.output.exists(), '--check must not stage anything')

    def test_refuses_a_missing_artifact_even_in_check_mode(self):
        os.remove(self.debs['xserver-xorg-core'])
        result = run_stager(self.artifacts, self.output, '--check')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('xserver-xorg-core', result.stderr)


class ArchivePublicationTests(unittest.TestCase):
    def test_apt_repo_publishes_the_archive_only_binaries_from_the_artifacts(self):
        text = REPO_SCRIPT.read_text(encoding='utf-8')
        for package in ARCHIVE_ONLY:
            self.assertRegex(
                text,
                rf'xorg_artifacts.*/{package}_[^"\s]*\.deb',
                f'build-apt-repo.sh does not publish {package} from the xorg artifacts')
        # The publication must keep the immutability rule of every other block.
        self.assertIn('Refusing to replace published package bytes', text)

    def test_runtime_staging_and_the_abi_pin_are_untouched(self):
        self.assertIn('xserver-common', STAGER.read_text(encoding='utf-8'))
        self.assertTrue(PIN.exists(), 'the Xorg ABI pin from issue #298 disappeared')


if __name__ == '__main__':
    unittest.main()