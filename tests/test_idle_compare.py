"""Offline checks for the idle comparison harness task r1262a needs.

These cases never start QEMU: the script exits before the VM stage for a bad
version or a missing ISO, --help prints the usage, and the guest-side commands
are checked by reading the script. The VM disk must be destroyed with every
run, and Spaced is sysvinit-only, so the script may never name systemd.
"""
from pathlib import Path
import os
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'scripts/vm/bench' / 'idle-compare.sh'

REQUIRED_GUEST_OUTPUTS = (
    'free -m',
    '/proc/meminfo',
    '--sort=-rss',
    '/etc/rc',
    'autostart',
)


def run_script(args, env=None, cwd=None):
    environ = dict(os.environ)
    if env:
        environ.update(env)
    return subprocess.run([str(SCRIPT)] + [str(item) for item in args],
                          text=True, capture_output=True, timeout=60,
                          env=environ, cwd=str(cwd) if cwd else None)


class IdleCompareTests(unittest.TestCase):
    def test_script_exists_and_parses(self):
        self.assertTrue(SCRIPT.is_file(), 'idle-compare.sh is missing')
        self.assertTrue(os.access(SCRIPT, os.X_OK), 'idle-compare.sh is not executable')
        result = subprocess.run(['bash', '-n', str(SCRIPT)], text=True,
                                capture_output=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_help_exits_zero(self):
        result = run_script(['--help'])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('Usage:', result.stderr)

    def test_bad_version_exits_two_without_a_vm(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = run_script(['not-a-version', 'b1'],
                                env={'BENCH_VM_DIR': tmp})
            self.assertEqual(result.returncode, 2)
            self.assertEqual(os.listdir(tmp), [], 'a bad version must not create a VM dir')

    def test_missing_iso_exits_one_without_a_vm(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = run_script(['11.26.3', 'b1'],
                                env={'BENCH_VM_DIR': tmp,
                                     'BENCH_ISO_DIR': tmp,
                                     'BENCH_OUT_DIR': tmp})
            self.assertEqual(result.returncode, 1)
            self.assertIn('SKIP: no iso at', result.stderr)
            self.assertEqual(os.listdir(tmp), [], 'a missing ISO must not create a VM dir')

    def test_defaults_match_the_bench_runner_machine(self):
        text = SCRIPT.read_text(encoding='utf-8')
        self.assertIn('BENCH_VM_DIR:-/home/rhy/bench-vms', text)
        self.assertIn('BENCH_QEMU_RAM:-8192', text)
        self.assertIn('BENCH_QEMU_CPUS:-4', text)
        self.assertIn('WAIT_UNTIL=300', text)
        self.assertIn('-cpu host', ROOT.joinpath('scripts/vm/qemu/common.sh')
                      .read_text(encoding='utf-8'))

    def test_the_vm_disk_is_destroyed_with_the_run(self):
        text = SCRIPT.read_text(encoding='utf-8')
        self.assertIn('rm -rf "$CURRENT_VM_DIR"', text)
        self.assertIn('trap cleanup EXIT', text)

    def test_guest_snapshot_records_the_required_readings(self):
        text = SCRIPT.read_text(encoding='utf-8')
        for needle in REQUIRED_GUEST_OUTPUTS:
            self.assertIn(needle, text, 'guest snapshot misses %s' % needle)

    def test_never_names_systemd(self):
        # Spaced is sysvinit-only: the harness may not add or name systemd.
        text = SCRIPT.read_text(encoding='utf-8').lower()
        self.assertNotIn('systemd', text)


if __name__ == '__main__':
    unittest.main()