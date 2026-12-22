"""a08-04: an unattended update must not open a private home.

The first `spaced-meta` configuration used to `chmod 0711` every desktop
user's 0700 home, on a machine that may never share a folder from one, so a
user who keeps a private home lost that without being asked. The gate is a
Samba usershare: with none, every home stays private and the marker is left
unwritten, so the next configuration after the user shares a folder still
opens it.

The block is lifted out of the maintainer script and run against a scratch
root with a stub traverse, so nothing on the host is read or changed.
"""
import os
from pathlib import Path
import re
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
POSTINST = (ROOT / 'packages/spaced-meta/DEBIAN/postinst').read_text()

REWRITES = (
    '/var/lib/spaced-linux/home-traverse-10.26.3',
    '/usr/lib/spaced-linux/spaced-home-traverse',
    '/var/lib/samba/usershares',
    '/var/lib/spaced-linux',
)
REWRITE = re.compile('|'.join(re.escape(path)
                              for path in sorted(REWRITES, key=len, reverse=True)))


def home_traverse_block():
    match = re.search(r'(?ms)^marker=/var/lib/spaced-linux/home-traverse.*?^fi$',
                      POSTINST)
    assert match, 'the postinst has no home-traverse block any more'
    return match.group(0)


class HomeTraverseGateTests(unittest.TestCase):
    def run_block(self, temp, shares, usershare_dir=True):
        root = Path(temp) / 'root'
        for directory in ('usr/lib/spaced-linux', 'var/lib/spaced-linux'):
            (root / directory).mkdir(parents=True, exist_ok=True)
        if usershare_dir:
            (root / 'var/lib/samba/usershares').mkdir(parents=True, exist_ok=True)
            for name in shares:
                (root / 'var/lib/samba/usershares' / name).write_text('path=/home/space\n')
        stub = root / 'usr/lib/spaced-linux/spaced-home-traverse'
        stub.write_text('#!/bin/sh\necho ran >> "$LOG"\n')
        stub.chmod(0o755)
        script = REWRITE.sub(lambda found: f'{root}{found.group(0)}',
                             home_traverse_block())
        env = dict(os.environ, LOG=str(Path(temp) / 'log'))
        Path(env['LOG']).unlink(missing_ok=True)
        result = subprocess.run(['sh', '-c', script, 'sh', 'configure'],
                                env=env, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        log = Path(temp) / 'log'
        return (log.read_text().splitlines() if log.exists() else [],
                (root / 'var/lib/spaced-linux/home-traverse-10.26.3').exists())

    def test_a_machine_that_never_shared_keeps_every_home_private(self):
        with tempfile.TemporaryDirectory() as temp:
            ran, marker = self.run_block(temp, shares=[])
            self.assertEqual(ran, [], 'the traverse ran on a machine with no share')
            self.assertFalse(marker, 'the marker was written without running it')

    def test_a_machine_without_a_usershare_directory_is_the_same(self):
        with tempfile.TemporaryDirectory() as temp:
            ran, marker = self.run_block(temp, shares=[], usershare_dir=False)
            self.assertEqual(ran, [], 'the traverse ran without a usershare directory')
            self.assertFalse(marker, 'the marker was written without a share')

    def test_a_machine_that_shares_a_folder_opens_the_homes_once(self):
        with tempfile.TemporaryDirectory() as temp:
            ran, marker = self.run_block(temp, shares=['downloads'])
            self.assertEqual(ran, ['ran'], 'the traverse did not open the shared home')
            self.assertTrue(marker, 'the marker was not written after the traverse')
            ran, marker = self.run_block(temp, shares=['downloads'])
            self.assertEqual(ran, [], 'the traverse ran again on the next update')


if __name__ == '__main__':
    unittest.main()