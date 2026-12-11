"""Hint checks for the desktop reboot wrapper (ROADMAP a04-6).

These cases never invoke /sbin/reboot or request a real power action: the
non-root branch exits before the exec, and the root branch runs a temporary
copy whose exec target is replaced by a stub.
"""
from pathlib import Path
import os
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'overlays' / 'usr' / 'local' / 'bin' / 'reboot'


class RebootWrapperHintTests(unittest.TestCase):
    def run_script(self, path, *args, env=None):
        return subprocess.run([str(path), *args], text=True,
                              capture_output=True, timeout=10, env=env)

    def test_script_exists_parses_and_is_executable(self):
        self.assertTrue(SCRIPT.is_file(), f'missing {SCRIPT}')
        self.assertTrue(SCRIPT.stat().st_mode & 0o111, 'wrapper must be executable')
        result = subprocess.run(['sh', '-n', str(SCRIPT)], text=True,
                                capture_output=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_nonroot_caller_gets_hint_and_no_reboot(self):
        """The real script, run as the current non-root user, prints the hint
        and exits 1 before reaching exec /sbin/reboot."""
        if os.geteuid() == 0:
            self.skipTest('running as root; the non-root branch needs a non-root uid')
        result = self.run_script(SCRIPT)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn('logout menu', result.stderr)
        self.assertIn('sudo reboot', result.stderr)
        self.assertEqual(len(result.stderr.strip().splitlines()), 1, result.stderr)
        self.assertNotIn('superuser', result.stderr)

    def test_root_branch_execs_stub_and_passes_command_through(self):
        """Root branch: a temporary copy whose /sbin/reboot exec target is
        replaced by a stub, with a PATH shim so `id -u` reports root. The real
        /sbin/reboot is never invoked."""
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            stub = tmp / 'reboot-stub'
            stub.write_text('#!/bin/sh\nprintf "STUB_REBOOT %s\\n" "$*"\nexit 0\n',
                            encoding='utf-8')
            stub.chmod(0o755)
            shim = tmp / 'id'
            shim.write_text('#!/bin/sh\necho 0\n', encoding='utf-8')
            shim.chmod(0o755)
            source = SCRIPT.read_text(encoding='utf-8')
            self.assertIn('/sbin/reboot', source)
            copy = tmp / 'reboot-wrapper-copy'
            copy.write_text(source.replace('/sbin/reboot', str(stub)),
                            encoding='utf-8')
            copy.chmod(0o755)
            self.assertNotIn('/sbin/reboot', copy.read_text(encoding='utf-8'))
            env = dict(os.environ)
            env['PATH'] = f'{tmp}:{env.get("PATH", "")}'
            result = self.run_script(copy, 'passthrough-arg', env=env)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn('STUB_REBOOT', result.stdout)
            self.assertIn('passthrough-arg', result.stdout)
            self.assertNotIn('logout menu', result.stderr)


if __name__ == '__main__':
    unittest.main()