"""Spaced Update stops or asks before an update that would do harm.

Audit issues #514 (held packages), #515 (smooth restore-point progress), #517
(customised package sources), #518 (removals), #520 (home folders in a restore
point), #522 (extra Flatpak installations), #523 (free space) and #559 (login
service notice). Fake commands only: no root, no real APT or Timeshift.
"""
import importlib.util
import os
import re
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from spaced_update_payload import session_payload

ROOT = Path(__file__).resolve().parents[1]
LIB = ROOT / 'overlays/usr/lib/spaced-linux'
HELPER = LIB / 'spaced-update-helper'
GUARD = LIB / 'spaced-update-apt-guard'
sys.dont_write_bytecode = True
try:
    _spec = importlib.util.spec_from_file_location('spaced_update_safety', LIB / 'spaced-update.py')
    spaced_update = importlib.util.module_from_spec(_spec)
    _spec.loader.exec_module(spaced_update)
except Exception:
    if importlib.util.find_spec('gi') is not None:
        raise
    spaced_update = None


class HelperHarness(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.state = Path(temp.name)
        self.bin = self.state / 'bin'
        self.bin.mkdir()
        self.log = self.state / 'log'
        guard = self.state / 'guard'
        guard.write_text('#!/bin/bash\nexit 0\n')
        guard.chmod(0o755)
        self.command('apt-get', """
printf 'apt-get %s\\n' "$*" >> "$TEST_STATE/log"
case " $* " in
  *" --simulate "*) printf '%s\\n' "$PLAN"; exit "${FAKE_PLAN_STATUS:-0}" ;;
  *" --print-uris "*) printf '%s\\n' "$SUMMARY"; exit 0 ;;
esac
exit 0
""")
        self.command('apt-mark', 'printf "%s\\n" "${HELD:-}"')
        self.command('dpkg-query', "printf 'installed'")
        self.command('flatpak', """
printf 'flatpak %s\\n' "$*" >> "$TEST_STATE/log"
[[ $1 == list ]] && { printf 'system\\nsystem (extra)\\nuser\\n'; exit 0; }
exit "${FLATPAK_STATUS:-0}"
""")
        self.command('df', """
for last; do :; done
[[ $last == /boot ]] && { printf 'h\\n/boot %s\\n' "${BOOT_FREE:-900000}"; exit; }
printf 'h\\n/ %s\\n' "${ROOT_FREE:-90000000}"
""")
        for name in ('dpkg', 'update-initramfs', 'update-grub'):
            self.command(name, 'exit 0')
        self.command('findmnt', 'printf "overlay\\n"')
        self.env = dict(
            os.environ, PATH=f'{self.bin}:/usr/bin:/bin', TEST_STATE=str(self.state),
            SPACED_UPDATE_TEST='1',
            SPACED_UPDATE_TEST_SESSION_PAYLOAD=session_payload(self.state),
            SPACED_UPDATE_TEST_SESSION_POLICY=str(self.state / 'policy-rc.d'),
            SPACED_UPDATE_TEST_GUARD=str(guard),
            PLAN='Inst curl [1] (2)', SUMMARY='Need to get 1 MB of archives.')

    def command(self, name, body):
        path = self.bin / name
        path.write_text('#!/bin/bash\n' + body + '\n')
        path.chmod(0o755)

    def run_helper(self, *args, **env):
        return subprocess.run(['bash', str(HELPER), *args], env=dict(self.env, **env),
                              capture_output=True, text=True, timeout=60)

    def installed(self):
        return any(self.changes(line) for line in self.log.read_text().splitlines())

    @staticmethod
    def changes(line):
        """True for an apt-get call that downloads or installs the update."""
        return bool(re.search(r' (install|dist-upgrade)( |$)', line)) and not (
            '--simulate' in line or '--print-uris' in line)


class PlanTests(HelperHarness):
    def test_a_plain_update_goes_through(self):
        result = self.run_helper('all')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertTrue(self.installed())

    def test_nothing_is_installed_before_the_download_step(self):
        """--assume-no installed a single chosen package while its size was looked up (12.26.4)."""
        for args in (('all',), ('apt-install', 'curl')):
            with self.subTest(args=args):
                self.log.unlink(missing_ok=True)
                result = self.run_helper(*args)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                first = next(line for line in self.log.read_text().splitlines() if self.changes(line))
                self.assertIn('--download-only', first)

    def test_core_packages_are_never_removed(self):
        for name in ('elogind', 'xserver-xorg-core', 'sudo', 'pkexec', 'polkitd',
                     'linux-image-amd64', 'grub-pc', 'compiz-core', 'mate-panel'):
            with self.subTest(name=name):
                self.log.unlink(missing_ok=True)
                result = self.run_helper('all', PLAN=f'Remv {name} [1]\nInst curl [1] (2)')
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertIn(f'Refusing removal of a core Spaced Linux package: {name}',
                              result.stdout)
                self.assertFalse(self.installed())

    def test_other_removals_are_named_and_need_agreement(self):
        plan = 'Remv libold1 [1]\nRemv libold2:amd64 [1]\nInst curl [1] (2)'
        result = self.run_helper('all', PLAN=plan)
        self.assertEqual(result.returncode, 5, result.stdout)
        self.assertIn('SPACED_NOTICE:removals:libold1 libold2', result.stdout)
        self.assertFalse(self.installed())
        partly = self.run_helper('all', '--allow-removals=libold1', PLAN=plan)
        self.assertEqual(partly.returncode, 5, 'an unnamed removal went through')
        agreed = self.run_helper('all', '--allow-removals=libold1,libold2', PLAN=plan)
        self.assertEqual(agreed.returncode, 0, agreed.stdout + agreed.stderr)
        self.assertTrue(self.installed())

    def test_the_removal_option_accepts_only_package_names(self):
        self.assertEqual(self.run_helper('all', '--allow-removals=a;b').returncode, 2)

    def test_a_full_disk_stops_before_anything_is_downloaded(self):
        summary = ('Need to get 113 MB of archives.\n'
                   'After this operation, 2,495 MB of additional disk space will be used.')
        result = self.run_helper('all', SUMMARY=summary, ROOT_FREE='3000000')
        self.assertEqual(result.returncode, 6, result.stdout)
        self.assertIn('SPACED_NOTICE:space:This update needs 3608 MB free on /, '
                      'and only 3000 MB are free.', result.stdout)
        self.assertFalse(self.installed())
        self.assertEqual(self.run_helper('all', SUMMARY=summary, ROOT_FREE='3700000').returncode, 0)

    def test_a_new_kernel_needs_room_on_boot(self):
        kernel = 'Inst linux-image-7.4-amd64 (2)'
        self.assertEqual(self.run_helper('all', PLAN=kernel, BOOT_FREE='90000').returncode, 6)
        self.assertEqual(self.run_helper('all', BOOT_FREE='90000').returncode, 0)

    def test_the_login_service_is_announced_before_the_download(self):
        result = self.run_helper('all', PLAN='Inst elogind [1] (2)')
        self.assertLess(result.stdout.index('SPACED_NOTICE:elogind:'),
                        result.stdout.index('Downloading package upgrades'))
        self.assertNotIn('SPACED_NOTICE:elogind', self.run_helper('all').stdout)

    def test_a_held_package_is_named_instead_of_blaming_the_mirrors(self):
        result = self.run_helper(
            'apt-install', 'curl', FAKE_PLAN_STATUS='100', HELD='curl',
            PLAN='E: Held packages were changed and -y was used without '
                 '--allow-change-held-packages.')
        self.assertEqual(result.returncode, 100)
        self.assertIn('on hold: curl', result.stdout)
        self.assertNotIn('coordinated uploads', result.stdout)

    def test_a_failing_flatpak_is_a_warning_and_extra_installations_are_named_right(self):
        result = self.run_helper('all', FLATPAK_STATUS='1')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('SPACED_WARNING:Some system Flatpak', result.stdout)
        self.assertIn('--installation=extra', self.log.read_text())
        self.assertNotIn('system (extra)', self.log.read_text())


class RestorePointProgressTests(HelperHarness):
    def test_progress_arrives_while_timeshift_is_still_working(self):
        helper = HELPER.read_text()
        self.assertIn("stdbuf -oL tr '\\r' '\\n' | restore_point_filter", helper)
        start = time.monotonic()
        process = subprocess.Popen(
            ['bash', '-c', "{ printf '1.00%% a\\r'; sleep 3; printf '2.00%% b\\r'; } | "
                           "stdbuf -oL tr '\\r' '\\n'"], stdout=subprocess.PIPE, text=True)
        process.stdout.readline()
        self.assertLess(time.monotonic() - start, 2)
        process.communicate()


class SourceTests(HelperHarness):
    MIRROR = ('deb [arch=amd64 signed-by={key}] https://mirror.example/spaced-apt spaced main\n',
              'deb [ signed-by={key} ] https://mirror.example/spaced-apt spaced main\n',
              'deb [signed-by={key} arch=amd64] https://mirror.example/spaced-apt spaced main\n')

    def setUp(self):
        super().setUp()
        self.sources = self.state / 'sources'
        self.sources.mkdir()
        self.key = self.state / 'key.gpg'
        self.key.write_text('key')
        self.env.update(SPACED_UPDATE_TEST_SOURCES_DIR=str(self.sources),
                        SPACED_UPDATE_TEST_KEYRING=str(self.key),
                        SPACED_UPDATE_TEST_BUNDLED_KEY=str(self.key))

    def gui_state(self):
        return spaced_update.spaced_source_status(str(self.sources), str(self.key))

    @unittest.skipIf(spaced_update is None, 'requires GTK')
    def test_a_customised_source_is_healthy_and_survives(self):
        target = self.sources / 'spaced-apt.list'
        for line in self.MIRROR:
            with self.subTest(line=line):
                target.write_text(line.format(key=self.key))
                self.assertEqual(self.gui_state(), 'healthy')
                result = self.run_helper('restore-source')
                self.assertEqual(result.returncode, 0, result.stdout)
                self.assertIn('already in place', result.stdout)
                self.assertIn('mirror.example', target.read_text())

    def test_a_replaced_file_is_kept_as_a_copy(self):
        target = self.sources / 'spaced-apt.list'
        target.write_text('# deb https://mirror.example/spaced-apt spaced main\n')
        self.assertEqual(self.run_helper('restore-source').returncode, 0)
        self.assertIn('crhy.github.io', target.read_text())
        self.assertIn('mirror.example', (self.sources / 'spaced-apt.list.save').read_text())

    @unittest.skipIf(spaced_update is None, 'requires GTK')
    def test_every_word_apt_reads_as_off_counts_as_disabled(self):
        target = self.sources / 'spaced-apt.sources'
        for word in ('no', 'false', 'off', 'without', 'disable', '0', 'False'):
            with self.subTest(word=word):
                target.write_text(f'Types: deb\nURIs: https://x\nSuites: spaced\n'
                                  f'Signed-By: {self.key}\nEnabled: {word}\n')
                self.assertEqual(self.gui_state(), 'disabled')
                self.assertNotIn('already in place', self.run_helper('restore-source').stdout)
                (self.sources / 'spaced-apt.list').unlink()


class GuardTests(unittest.TestCase):
    def guard(self, *lines):
        return subprocess.run(['bash', str(GUARD)], input='\n'.join(
            ('VERSION 2', 'APT::Architecture=amd64', '', *lines)) + '\n',
            capture_output=True, text=True, timeout=30)

    def test_the_guard_uses_the_same_list(self):
        for name in ('elogind', 'sudo', 'grub-pc', 'linux-image-amd64', 'mate-panel'):
            with self.subTest(name=name):
                result = self.guard(f'{name}:amd64 1.0 > - **REMOVE**')
                self.assertEqual(result.returncode, 1)
                self.assertIn(name, result.stderr)
        self.assertEqual(self.guard('eom 1.0 > - **REMOVE**').returncode, 0)

    def test_a_listed_replacement_makes_the_removal_a_swap(self):
        result = self.guard('grub-pc 1.0 > - **REMOVE**',
                            'grub-efi-amd64 - < 1.0 /var/cache/apt/archives/g.deb')
        self.assertEqual(result.returncode, 0, result.stderr)


@unittest.skipIf(spaced_update is None, 'requires GTK')
class WindowTests(unittest.TestCase):
    def test_an_extra_installation_is_addressed_by_its_name(self):
        self.assertEqual(spaced_update.flatpak_scope('system (extra)'), '--installation=extra')
        with self.assertRaises(ValueError):
            spaced_update.flatpak_scope('system (a b)')

    def test_held_packages_are_marked(self):
        original = spaced_update.run_capture
        spaced_update.run_capture = lambda command, **_: (
            'mesa\n' if command[0] == 'apt-mark' else
            'curl/ceres 2 amd64 [upgradable from: 1]\nmesa/ceres 2 amd64 [upgradable from: 1]\n')
        self.addCleanup(setattr, spaced_update, 'run_capture', original)
        self.assertEqual([(i['name'], i['held']) for i in spaced_update.enumerate_apt()],
                         [('curl', False), ('mesa', True)])

    def test_apt_progress_stays_inside_its_step_and_never_goes_back(self):
        output = ('SPACED_STEP:20:Downloading\nSTATUS dlstatus:1:0.0:Retrieving file 1 of 2\n'
                  'STATUS dlstatus:1:100.0:Retrieving file 2 of 2\nSPACED_STEP:35:Installing\n'
                  'STATUS pmstatus:a:0.0:Unpacking a\nSTATUS pmstatus:a:50.0:Unpacking a\n'
                  'SPACED_STEP:50:Finalizing\n')
        seen = []
        original = spaced_update.GLib.idle_add
        spaced_update.GLib.idle_add = lambda function, *args: function(*args)
        self.addCleanup(setattr, spaced_update.GLib, 'idle_add', original)
        app = type('App', (), {})()
        app._cancel = spaced_update.OperationStop()
        app._update_warnings = []
        status = spaced_update.App.run_cmd(
            app, ['printf', '%s', output], lambda _line: None,
            lambda percent, _message: seen.append(percent))
        self.assertEqual(status, 0)
        self.assertEqual(seen, [20, 20, 35, 35, 35, 42, 50])


if __name__ == '__main__':
    unittest.main()
