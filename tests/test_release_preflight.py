"""Offline guard tests for scripts/release-preflight.sh (task f474).

The script is the gate `make release` runs before it builds an ISO: it refuses
to proceed when a release input (a component SHA-256, the GPG fingerprint, or a
GitHub release tag) is not pinned to a released artifact. It had zero test
coverage, so this suite drives the committed script from a scratch ROOT with a
fixture config and pins every branch: the happy path, each refusal, and the
optional Welcome source VERSION file. Nothing here touches the network, sudo,
or the real repo config.
"""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'scripts' / 'release-preflight.sh'

# Valid defaults mirror config/external-artifacts.conf: digests are hex of the
# exact length require_digest demands (64 for SHA-256, 40 for the fingerprint)
# and every tag equals "v$VERSION".
VALID = {
    'SPACED_WELCOME_VERSION': '0.1.23',
    'SPACED_WELCOME_RELEASE_TAG': 'v0.1.23',
    'SPACED_WELCOME_SHA256': 'a' * 64,
    'SPACED_MONITOR_VERSION': '0.1.10',
    'SPACED_MONITOR_RELEASE_TAG': 'v0.1.10',
    'SPACED_MONITOR_SHA256': 'b' * 64,
    'SPACED_GITHUB_REMOTE_SHA256': 'c' * 64,
    'SPACED_GITHUB_GPG_FINGERPRINT': 'd' * 40,
}


def config_text(overrides=None):
    """A fixture config in the repo's `: "${VAR:=default}"` style so the
    environment (or an override dict) can break exactly one pin per run."""
    values = dict(VALID)
    if overrides:
        values.update(overrides)
    lines = ['# fixture config for release-preflight tests']
    for name in ('SPACED_WELCOME_VERSION', 'SPACED_WELCOME_RELEASE_TAG',
                 'SPACED_WELCOME_SHA256', 'SPACED_MONITOR_VERSION',
                 'SPACED_MONITOR_RELEASE_TAG', 'SPACED_MONITOR_SHA256',
                 'SPACED_GITHUB_REMOTE_SHA256', 'SPACED_GITHUB_GPG_FINGERPRINT'):
        lines.append(': "${%s:=%s}"' % (name, values[name]))
    return '\n'.join(lines) + '\n'


class ReleasePreflightTests(unittest.TestCase):
    def setUp(self):
        # A scratch ROOT that mirrors the layout the script derives from
        # BASH_SOURCE: scratch/scripts/release-preflight.sh, scratch/config/...,
        # scratch/VERSION, and optionally components/spacedwelcome/VERSION.
        self.tmp = tempfile.TemporaryDirectory()
        self.scratch = Path(self.tmp.name)
        (self.scratch / 'scripts').mkdir()
        (self.scratch / 'config').mkdir()
        shutil.copy(SCRIPT, self.scratch / 'scripts' / 'release-preflight.sh')
        self.script = self.scratch / 'scripts' / 'release-preflight.sh'

    def tearDown(self):
        self.tmp.cleanup()

    def write_config(self, overrides=None):
        config = self.scratch / 'config' / 'external-artifacts.conf'
        config.write_text(config_text(overrides), encoding='utf-8')
        return config

    def run_preflight(self, config, os_release='11.26.4',
                      welcome_source_version=None):
        (self.scratch / 'VERSION').write_text(os_release + '\n', encoding='utf-8')
        welcome_file = self.scratch / 'components' / 'spacedwelcome' / 'VERSION'
        if welcome_source_version is None:
            if welcome_file.exists():
                welcome_file.unlink()
        else:
            welcome_file.parent.mkdir(parents=True, exist_ok=True)
            welcome_file.write_text(welcome_source_version + '\n',
                                    encoding='utf-8')
        env = {'PATH': '/usr/bin:/bin:/usr/local/bin',
               'SPACED_EXTERNAL_ARTIFACT_CONFIG': str(config)}
        return subprocess.run(['bash', str(self.script)], text=True,
                              capture_output=True, timeout=60, env=env)

    # --- happy path -------------------------------------------------------
    def test_pinned_inputs_pass_and_name_the_release(self):
        config = self.write_config()
        result = self.run_preflight(config, welcome_source_version='0.1.23')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('Release inputs are pinned for Spaced Linux 11.26.4',
                      result.stdout)

    def test_passes_without_the_optional_welcome_version_file(self):
        config = self.write_config()
        result = self.run_preflight(config, welcome_source_version=None)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    # --- unreadable config ------------------------------------------------
    def test_unreadable_configuration_refuses(self):
        missing = self.scratch / 'config' / 'absent.conf'
        result = self.run_preflight(missing)
        self.assertEqual(result.returncode, 1)
        self.assertIn('cannot read artifact configuration: %s' % missing,
                      result.stderr)

    # --- digest pins ------------------------------------------------------
    def test_empty_sha256_refuses(self):
        config = self.write_config({'SPACED_WELCOME_SHA256': ''})
        result = self.run_preflight(config)
        self.assertEqual(result.returncode, 1)
        self.assertIn('SPACED_WELCOME_SHA256 is not pinned to a released '
                      'artifact', result.stderr)

    def test_short_sha256_refuses(self):
        config = self.write_config({'SPACED_WELCOME_SHA256': 'a' * 63})
        result = self.run_preflight(config)
        self.assertEqual(result.returncode, 1)
        self.assertIn('SPACED_WELCOME_SHA256 is not pinned to a released '
                      'artifact', result.stderr)

    def test_non_hex_sha256_refuses(self):
        config = self.write_config(
            {'SPACED_MONITOR_SHA256': 'z' + 'b' * 63})
        result = self.run_preflight(config)
        self.assertEqual(result.returncode, 1)
        self.assertIn('SPACED_MONITOR_SHA256 is not pinned to a released '
                      'artifact', result.stderr)

    def test_non_hex_remote_sha256_refuses(self):
        config = self.write_config({'SPACED_GITHUB_REMOTE_SHA256': 'q' * 64})
        result = self.run_preflight(config)
        self.assertEqual(result.returncode, 1)
        self.assertIn('SPACED_GITHUB_REMOTE_SHA256 is not pinned to a released '
                      'artifact', result.stderr)

    def test_short_fingerprint_refuses(self):
        config = self.write_config({'SPACED_GITHUB_GPG_FINGERPRINT': 'd' * 39})
        result = self.run_preflight(config)
        self.assertEqual(result.returncode, 1)
        self.assertIn('SPACED_GITHUB_GPG_FINGERPRINT is not pinned to a '
                      'released artifact', result.stderr)

    def test_non_hex_fingerprint_refuses(self):
        config = self.write_config(
            {'SPACED_GITHUB_GPG_FINGERPRINT': 'g' + 'd' * 39})
        result = self.run_preflight(config)
        self.assertEqual(result.returncode, 1)
        self.assertIn('SPACED_GITHUB_GPG_FINGERPRINT is not pinned to a '
                      'released artifact', result.stderr)

    # --- tag / version agreement -----------------------------------------
    def test_welcome_tag_mismatch_refuses(self):
        config = self.write_config({'SPACED_WELCOME_RELEASE_TAG': 'v9.9.9'})
        result = self.run_preflight(config)
        self.assertEqual(result.returncode, 1)
        self.assertIn("Welcome tag 'v9.9.9' does not match version "
                      "'0.1.23'", result.stderr)

    def test_monitor_tag_mismatch_refuses(self):
        config = self.write_config({'SPACED_MONITOR_RELEASE_TAG': 'v9.9.9'})
        result = self.run_preflight(config)
        self.assertEqual(result.returncode, 1)
        self.assertIn("Monitor tag 'v9.9.9' does not match version "
                      "'0.1.10'", result.stderr)

    # --- optional Welcome source VERSION file ----------------------------
    def test_mismatched_welcome_source_version_refuses(self):
        config = self.write_config()
        result = self.run_preflight(config, welcome_source_version='0.1.99')
        self.assertEqual(result.returncode, 1)
        self.assertIn("Welcome source version '0.1.99' does not match "
                      "'0.1.23'", result.stderr)

    def test_matching_welcome_source_version_passes(self):
        config = self.write_config()
        result = self.run_preflight(config, welcome_source_version='0.1.23')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == '__main__':
    unittest.main()
