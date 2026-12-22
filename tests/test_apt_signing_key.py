"""crhy/spaced a08-12: the repository signing key was taken as the FIRST
fingerprint record of the shipped keyring.

During a key rotation the shipped keyring can legitimately hold more than one
key; the build must sign with a key the clients hold (any key in the shipped
keyring) and must reject a signing key none of them carries. The previous
check compared SPACED_APT_SIGNING_KEY against only the first fingerprint, so
a legitimate rotation key was rejected and the failure only appeared on the
client once the keyring order changed. Both repository generators are run with
a fake gpg on PATH: it reports the fingerprints the test chooses and fails on
--list-secret-keys, so the scripts stop right after the identity check without
touching the network, a real keyring or any signing secret.
"""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
BUILD_SCRIPT = ROOT / 'scripts' / 'build-apt-repo.sh'
PUBLISH_SCRIPT = ROOT / 'scripts' / 'publish-apt-package.sh'

# The exact record shape gpg --batch --show-keys --with-colons emits; with -F:
# the fingerprint is field 10, which is what the scripts parse.
def fpr_line(fingerprint):
    return f'fpr:::::::::{fingerprint}:'

FAKE_GPG = '''\
#!/bin/sh
case "$*" in
    *--show-keys*)
        printf '%s\\n' "$FAKE_GPG_FPR_LINES"
        ;;
    *--list-secret-keys*)
        exit "${FAKE_GPG_SECRET_RC:-1}"
        ;;
esac
exit 0
'''

SIGNING_KEY = '6C16F77C2DAE19D262CFD9F0CC05F885576EBB05'
ROTATION_KEY = 'AAAAAAAABBBBBBBBCCCCCCCCDDDDDDDD'
UNKNOWN_KEY = 'EEEEEEEEFFFFFFFF1111111122222222'

MISMATCH_MESSAGES = {
    BUILD_SCRIPT: 'Signing key does not match the shipped archive key',
    PUBLISH_SCRIPT: 'signing key does not match the shipped archive key',
}


class AptSigningKeyTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        base = Path(self._tmp.name)
        self.bin = base / 'bin'
        self.bin.mkdir()
        fake_gpg = self.bin / 'gpg'
        fake_gpg.write_text(FAKE_GPG, encoding='utf-8')
        fake_gpg.chmod(0o755)
        # publish-apt-package.sh validates its arguments before the identity
        # check, so the run needs a repository clone and a package file.
        self.repo = base / 'apt-repo'
        (self.repo / '.git').mkdir(parents=True)
        (self.repo / 'dists' / 'spaced' / 'main' / 'binary-amd64').mkdir(parents=True)
        self.deb = base / 'package.deb'
        self.deb.write_text('not a real deb; the fake gpg stops the script first')
        self.addCleanup(self._tmp.cleanup)

    def env(self, fingerprints, signing_key=SIGNING_KEY):
        environment = dict(os.environ)
        environment['PATH'] = str(self.bin) + os.pathsep + environment['PATH']
        environment['FAKE_GPG_FPR_LINES'] = ''.join(
            fpr_line(fingerprint) + '\n' for fingerprint in fingerprints)
        environment['SPACED_APT_SIGNING_KEY'] = signing_key
        # The fake gpg fails on --list-secret-keys: a script that passed the
        # identity check stops there, before any staging or signing.
        environment['FAKE_GPG_SECRET_RC'] = '1'
        return environment

    def run_script(self, script, fingerprints, signing_key=SIGNING_KEY):
        if script is BUILD_SCRIPT:
            argv = ['bash', str(script), str(self.repo)]
        else:
            argv = ['bash', str(script), str(self.deb), str(self.repo)]
        return subprocess.run(argv, cwd=ROOT, env=self.env(fingerprints, signing_key),
                              text=True, capture_output=True, timeout=120, check=False)

    def test_rotation_key_from_the_shipped_keyring_is_accepted(self):
        # The keyring holds the old key first and the rotation key second:
        # signing with the rotation key must pass the identity check. The
        # script then stops at the fake --list-secret-keys, so the only
        # acceptable failure is NOT the mismatch message.
        for script in (BUILD_SCRIPT, PUBLISH_SCRIPT):
            result = self.run_script(script, [SIGNING_KEY, ROTATION_KEY],
                                     signing_key=ROTATION_KEY)
            self.assertNotIn(MISMATCH_MESSAGES[script], result.stderr,
                             f'{script.name} rejected a key the keyring ships')

    def test_signing_key_outside_the_shipped_keyring_is_refused(self):
        for script in (BUILD_SCRIPT, PUBLISH_SCRIPT):
            result = self.run_script(script, [SIGNING_KEY], signing_key=UNKNOWN_KEY)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(MISMATCH_MESSAGES[script], result.stderr)

    def test_keyring_without_any_key_is_refused(self):
        for script in (BUILD_SCRIPT, PUBLISH_SCRIPT):
            result = self.run_script(script, [], signing_key=SIGNING_KEY)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(MISMATCH_MESSAGES[script], result.stderr)


if __name__ == '__main__':
    unittest.main()