"""crhy/spaced a07-01: every ISO and every install carried one set of SSH host keys.

The build chroot generated the openssh-server host keys and the image never
removed them, so every live session of the same ISO presented identical keys
and could be spoofed. The image now ships no host keys: the cleanup hook
removes the build-time ones and the spaced-ssh-hostkeys init script generates
the missing keys at every boot, ordered before ssh, so each live session and
each install presents its own. These tests run the init script against a
scratch directory with the real ssh-keygen and reproduce the runlevel ordering
with the host's update-rc.d and insserv under DPKG_ROOT.
"""
import os
from pathlib import Path
import shutil
import stat
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
INIT = ROOT / 'overlays' / 'etc' / 'init.d' / 'spaced-ssh-hostkeys'
CLEANUP = ROOT / 'scripts' / 'iso' / '99-cleanup.chroot'
CONFIGURE = ROOT / 'scripts' / 'iso' / 'configure.d' / '50-services-boot.sh'
UPDATE_RC_D = Path('/usr/sbin/update-rc.d')
INSSERV = Path('/usr/sbin/insserv')
INSSERV_CONF = Path('/etc/insserv.conf')

# The key files openssh-server's postinst generates for this image
# (OpenSSH 10.6p2): ssh-keygen type and the default sshd file name.
HOST_KEYS = (
    ('rsa', 'ssh_host_rsa_key'),
    ('ecdsa', 'ssh_host_ecdsa_key'),
    ('ed25519', 'ssh_host_ed25519_key'),
    ('mldsa44-ed25519', 'ssh_host_mldsa44_ed25519_key'),
)

FAKE_SSH_INIT = '''\
#!/bin/sh
### BEGIN INIT INFO
# Provides:          ssh sshd
# Required-Start:    $remote_fs $syslog
# Required-Stop:     $remote_fs $syslog
# Default-Start:     2 3 4 5
# Default-Stop:
### END INIT INFO
exit 0
'''


def run_init(hostkey_dir, *args, **extra_env):
    env = dict(os.environ, SPACED_SSH_HOSTKEY_DIR=str(hostkey_dir), **extra_env)
    return subprocess.run(['sh', str(INIT), *args], env=env,
                          text=True, capture_output=True, timeout=120)


def fingerprint(path):
    result = subprocess.run(['ssh-keygen', '-lf', str(path)],
                            text=True, capture_output=True, timeout=30)
    assert result.returncode == 0, result.stderr
    return result.stdout.split()[1]


def supported_host_keys():
    """HOST_KEYS this host's ssh-keygen can make (older OpenSSH has no ML-DSA)."""
    with tempfile.TemporaryDirectory() as tmp:
        return tuple(
            (kind, name) for kind, name in HOST_KEYS
            if subprocess.run(['ssh-keygen', '-q', '-t', kind, '-f',
                               str(Path(tmp) / name), '-N', ''],
                              capture_output=True, timeout=60).returncode == 0)


class SshHostkeyRequestTests(unittest.TestCase):
    """Runs everywhere: a recording ssh-keygen, whatever the host's OpenSSH."""

    def start(self, tmp, body):
        tool = Path(tmp) / 'bin' / 'ssh-keygen'
        tool.parent.mkdir()
        tool.write_text('#!/bin/sh\n' + body, encoding='utf-8')
        tool.chmod(0o755)
        hostkeys = Path(tmp) / 'etc-ssh'
        result = run_init(hostkeys, 'start',
                          PATH=f"{tool.parent}:{os.environ['PATH']}")
        return hostkeys, result

    def test_every_key_type_is_requested(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / 'log'
            hostkeys, result = self.start(tmp, f'echo "$3 $5" >> "{log}"\n')
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(log.read_text(encoding='utf-8').splitlines(),
                             [f'{kind} {hostkeys / name}' for kind, name in HOST_KEYS])

    def test_a_failed_key_type_is_logged_and_does_not_stop_boot(self):
        with tempfile.TemporaryDirectory() as tmp:
            _hostkeys, result = self.start(tmp, 'exit 1\n')
            self.assertEqual(result.returncode, 0, result.stderr)
            for kind, _name in HOST_KEYS:
                self.assertIn(f'ssh-keygen -t {kind} failed', result.stderr)


@unittest.skipUnless(shutil.which('ssh-keygen'), 'ssh-keygen is not installed')
class SshHostkeyInitScriptTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.keys = supported_host_keys()

    def test_the_host_supports_the_long_standing_key_types(self):
        self.assertLessEqual(set(HOST_KEYS[:3]), set(self.keys))

    def test_start_generates_the_missing_host_keys(self):
        with tempfile.TemporaryDirectory() as tmp:
            hostkeys = Path(tmp) / 'etc-ssh'
            hostkeys.mkdir()
            result = run_init(hostkeys, 'start')
            self.assertEqual(result.returncode, 0, result.stderr)
            for _type, name in self.keys:
                private = hostkeys / name
                self.assertTrue(private.is_file(), f'{name} was not generated')
                self.assertTrue((hostkeys / f'{name}.pub').is_file(),
                                f'{name}.pub was not generated')
                self.assertEqual(stat.S_IMODE(private.stat().st_mode), 0o600,
                                 f'{name} is not private')

    def test_start_keeps_existing_keys(self):
        with tempfile.TemporaryDirectory() as tmp:
            hostkeys = Path(tmp) / 'etc-ssh'
            hostkeys.mkdir()
            self.assertEqual(run_init(hostkeys, 'start').returncode, 0)
            before = {name: fingerprint(hostkeys / f'{name}.pub')
                      for _type, name in self.keys}
            # A second boot must present the same keys, never replace them.
            self.assertEqual(run_init(hostkeys, 'start').returncode, 0)
            for name, digest in before.items():
                self.assertEqual(fingerprint(hostkeys / f'{name}.pub'), digest,
                                 f'{name} changed on a later boot')

    def test_stop_and_status_are_accepted(self):
        with tempfile.TemporaryDirectory() as tmp:
            hostkeys = Path(tmp) / 'etc-ssh'
            hostkeys.mkdir()
            for action in ('stop', 'status'):
                result = run_init(hostkeys, action)
                self.assertEqual(result.returncode, 0, result.stderr)

    def test_unknown_action_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = run_init(Path(tmp), 'frobnicate')
            self.assertNotEqual(result.returncode, 0)


class SshHostkeyImageWiringTests(unittest.TestCase):
    def test_cleanup_hook_removes_the_build_time_host_keys(self):
        text = CLEANUP.read_text(encoding='utf-8')
        self.assertIn('rm -f "$image_root"/etc/ssh/ssh_host_*', text,
                      'the image still ships one build-time set of host keys')

    def test_hostkey_service_is_registered_for_the_live_image(self):
        text = CONFIGURE.read_text(encoding='utf-8')
        self.assertIn('update-rc.d spaced-ssh-hostkeys defaults', text,
                      'the host key service is not registered in the image')


@unittest.skipUnless(UPDATE_RC_D.exists() and INSSERV.exists()
                     and INSSERV_CONF.exists(),
                     'update-rc.d/insserv are not installed on this host')
class SshHostkeyRunlevelOrderTests(unittest.TestCase):
    """ssh must never start before the host keys exist."""

    def test_ssh_starts_after_spaced_ssh_hostkeys(self):
        with tempfile.TemporaryDirectory() as tmp:
            sandbox = Path(tmp)
            init_d = sandbox / 'etc' / 'init.d'
            init_d.mkdir(parents=True)
            (sandbox / 'etc' / 'insserv').mkdir()
            shutil.copyfile(INSSERV_CONF, sandbox / 'etc' / 'insserv.conf')
            (sandbox / 'usr' / 'lib' / 'insserv').mkdir(parents=True)
            (sandbox / 'usr' / 'lib' / 'insserv' / 'insserv').symlink_to(INSSERV)
            (init_d / 'ssh').write_text(FAKE_SSH_INIT, encoding='utf-8')
            shutil.copyfile(INIT, init_d / 'spaced-ssh-hostkeys')
            for script in init_d.iterdir():
                script.chmod(0o755)
            env = dict(os.environ, DPKG_ROOT=str(sandbox))
            for name in ('ssh', 'spaced-ssh-hostkeys'):
                subprocess.run([str(UPDATE_RC_D), name, 'defaults'], env=env,
                               check=True, capture_output=True, timeout=60)
            # update-rc.d under DPKG_ROOT does not resequence through insserv
            # itself, so run insserv with exactly the arguments update-rc.d
            # would pass inside the image chroot.
            subprocess.run(
                [str(INSSERV), '-f',
                 '--path', str(init_d),
                 '--override', str(sandbox / 'etc' / 'insserv' / 'overrides'),
                 '--insserv-dir', str(init_d),
                 '--config', str(sandbox / 'etc' / 'insserv.conf')],
                check=True, capture_output=True, timeout=60)
            rc2 = sandbox / 'etc' / 'rc2.d'
            starts = sorted(p.name for p in rc2.iterdir()
                            if p.name.startswith('S'))
            hostkey_links = [name for name in starts
                             if name.endswith('spaced-ssh-hostkeys')]
            ssh_links = [name for name in starts if name.endswith('ssh')]
            self.assertEqual(len(hostkey_links), 1, starts)
            self.assertEqual(len(ssh_links), 1, starts)
            self.assertLess(int(hostkey_links[0][1:3]), int(ssh_links[0][1:3]),
                            'ssh can start before the host keys exist')


if __name__ == '__main__':
    unittest.main()