"""Issue #468: an orphaned -dbgsym package must not block an upgrade.

The fake apt-get mirrors the real apt 3 behaviour measured on Spaced 12.26:
a --no-remove simulation whose plan must remove packages prints
"The following packages will be REMOVED:" plus
"E: Packages need to be removed but remove is disabled." and exits 100;
after those packages are removed the same simulation succeeds. The helper
may remove exactly debug-symbol packages on its own and must refuse when a
real package is in the way.
"""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

from spaced_update_payload import session_payload

ROOT = Path(__file__).resolve().parents[1]
HELPER = ROOT / 'overlays/usr/lib/spaced-linux/spaced-update-helper'


class DbgsymBlockerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.state = Path(self.temp.name)
        self.bin = self.state / 'bin'
        self.bin.mkdir()
        self.log = self.state / 'apt.log'
        guard = self.state / 'guard'
        guard.write_text('#!/bin/bash\nexit 0\n')
        guard.chmod(0o755)
        self.command('apt-get', r'''
printf 'apt-get %s\n' "$*" >> "$TEST_STATE/apt.log"
case " $* " in
  *" --simulate "*)
    if [[ -n $REMOVALS && ! -e $TEST_STATE/dbgsym-removed ]]; then
      printf 'The following packages will be REMOVED:\n  %s\n' "$REMOVALS"
      printf 'The following packages will be upgraded:\n  elogind\n'
      printf 'E: Packages need to be removed but remove is disabled.\n'
      exit 100
    fi
    printf 'Inst elogind [1.0] (2.0)\nInst libelogind0 [1.0] (2.0)\n'
    printf 'Conf elogind (2.0)\n'
    printf '2 upgraded, 0 newly installed, 0 to remove and 0 not upgraded.\n'
    exit 0 ;;
  *" remove "*)
    touch "$TEST_STATE/dbgsym-removed"
    exit 0 ;;
esac
exit 0
''')
        self.command('apt-cache', r'''
printf 'apt-cache %s\n' "$*" >> "$TEST_STATE/apt.log"
case "$2" in
  spaced-themes)
    printf 'Package: spaced-themes\nVersion: 1.0\nSection: admin\n'
    printf 'Description: Spaced Linux themes\n Spaced Linux themes.\n' ;;
  libwidget)
    printf 'Package: libwidget\nVersion: 1.0\nSection: debug\n'
    printf 'Description: debug symbols for libwidget\n debug symbols for libwidget.\n' ;;
  *) exit 1 ;;
esac
''')
        self.command('dpkg-query', '''
case "$*" in
  *uninstalled*) exit 1 ;;
  *) printf 'installed' ;;
esac
''')
        self.command('dpkg', '[[ ${1:-} == --audit ]] && exit 0; exit 0')
        self.command('apt-mark', 'exit 0')
        self.command('update-initramfs', 'exit 0')
        self.command('update-grub', 'exit 0')
        self.command('findmnt', 'printf "overlay\\n"')
        self.payload = session_payload(self.state)
        self.env = dict(
            os.environ,
            PATH=str(self.bin) + os.pathsep + os.environ['PATH'],
            TEST_STATE=str(self.state),
            SPACED_UPDATE_TEST='1',
            SPACED_UPDATE_TEST_SESSION_PAYLOAD=self.payload,
            SPACED_UPDATE_TEST_SESSION_POLICY=str(self.state / 'policy-rc.d'),
            SPACED_UPDATE_TEST_GUARD=str(guard),
        )

    def command(self, name, body):
        path = self.bin / name
        path.write_text('#!/bin/bash\n' + body + '\n')
        path.chmod(0o755)

    def run_helper(self, removals):
        return subprocess.run(
            ['bash', str(HELPER), 'apt-install', 'elogind'],
            env=dict(self.env, REMOVALS=removals),
            capture_output=True, text=True, timeout=30)

    def calls(self):
        if not self.log.exists():
            return []
        return self.log.read_text().splitlines()

    def removal_calls(self):
        return [line for line in self.calls() if ' remove ' in line]

    def transactions(self):
        return [line for line in self.calls()
                if '--only-upgrade --no-remove install' in line
                and '--simulate' not in line]

    def test_only_dbgsym_removals_are_removed_and_the_upgrade_proceeds(self):
        result = self.run_helper('elogind-dbgsym')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn(
            'SPACED_WARNING:Removing debug symbols that block the update: '
            'elogind-dbgsym',
            result.stdout)
        removals = self.removal_calls()
        self.assertEqual(len(removals), 1)
        self.assertIn('elogind-dbgsym', removals[0])
        simulations = [line for line in self.calls() if '--simulate' in line]
        self.assertEqual(len(simulations), 2)
        lines = self.calls()
        self.assertLess(lines.index(removals[0]), lines.index(self.transactions()[0]))

    def test_dbgsym_plus_a_real_package_is_refused_and_nothing_is_removed(self):
        result = self.run_helper('elogind-dbgsym spaced-themes')
        self.assertEqual(result.returncode, 100, result.stdout + result.stderr)
        self.assertIn('could not produce a safe upgrade plan', result.stdout)
        self.assertNotIn('Removing debug symbols', result.stdout)
        self.assertEqual(self.removal_calls(), [])
        self.assertEqual(self.transactions(), [])

    def test_a_plan_without_removals_is_unchanged(self):
        result = self.run_helper('')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertNotIn('Removing debug symbols', result.stdout)
        self.assertEqual(self.removal_calls(), [])
        simulations = [line for line in self.calls() if '--simulate' in line]
        self.assertEqual(len(simulations), 1)
        self.assertTrue(self.transactions())

    def test_a_debug_section_package_without_the_name_suffix_is_removed(self):
        result = self.run_helper('libwidget')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn(
            'Removing debug symbols that block the update: libwidget',
            result.stdout)
        removals = self.removal_calls()
        self.assertEqual(len(removals), 1)
        self.assertIn('libwidget', removals[0])


if __name__ == '__main__':
    unittest.main()