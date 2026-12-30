"""Boot, storage and login findings of the 2026-12-22 audit:
#545, #546, #547, #555, #557, #565, #574, #575, #576, #527 and #556."""
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

import test_boot_fallback as boot

ROOT = Path(__file__).resolve().parents[1]
LIB = ROOT / 'overlays/usr/lib/spaced-linux'


class Harness(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.bin = self.root / 'bin'
        self.bin.mkdir()
        self.env = dict(os.environ, PATH=f'{self.bin}:/usr/bin:/bin:/usr/sbin:/sbin',
                        LOG=str(self.root / 'log'))

    def command(self, name, body):
        path = self.bin / name
        path.write_text('#!/bin/sh\n' + body + '\n')
        path.chmod(0o755)

    def run_script(self, *args, **env):
        return subprocess.run([str(a) for a in args], env=dict(self.env, **env),
                              capture_output=True, text=True, timeout=60)

    def log(self):
        path = self.root / 'log'
        return path.read_text() if path.exists() else ''


class KernelTests(Harness):
    def setUp(self):
        super().setUp()
        self.state = self.root / 'state'
        self.state.mkdir()
        (self.state / 'pending').write_text('9.9-new\n')
        for name in ('grub-set-default', 'grub-reboot'):
            self.command(name, f'echo "{name} $*" >> "$LOG"')
        self.command('grub-editenv', 'exit 0')
        self.command('uname', 'echo "${KERNEL:-9.9-new}"')
        self.command('entry-id', 'echo "gnulinux-$1-advanced-uuid"')
        self.command('check', 'exit "${DISPLAY_RESULT:-0}"')
        self.env.update(SPACED_BOOT_FALLBACK_DIR=str(self.state),
                        SPACED_GRUB_ENTRY_ID=str(self.bin / 'entry-id'),
                        SPACED_BOOT_DISPLAY_CHECK=str(self.bin / 'check'))

    def start(self, **env):
        self.assertEqual(self.run_script('sh', boot.INIT, 'start', **env).returncode, 0)

    def test_a_working_screen_confirms_the_kernel(self):
        self.start()
        self.assertIn('grub-set-default gnulinux-9.9-new-advanced-uuid', self.log())
        self.assertFalse((self.state / 'pending').exists())

    def test_a_missing_nvidia_module_keeps_the_old_kernel(self):
        self.start(DISPLAY_RESULT='10')
        self.assertNotIn('grub-set-default', self.log())
        self.assertEqual((self.state / 'notice').read_text(), 'nvidia\n')
        self.assertFalse((self.state / 'pending').exists())

    def test_no_login_screen_keeps_the_old_kernel(self):
        script = self.root / 'spaced-boot-good'
        script.write_text(boot.INIT.read_text())
        script.chmod(0o755)
        self.assertEqual(self.run_script(script, 'start', DISPLAY_RESULT='11').returncode, 0)
        deadline = time.monotonic() + 10
        while not (self.state / 'notice').exists() and time.monotonic() < deadline:
            time.sleep(0.05)
        self.assertEqual((self.state / 'notice').read_text(), 'display\n')
        self.assertNotIn('grub-set-default', self.log())

    def arm(self, filesystem, abstraction=''):
        grub = self.root / 'grub'
        grub.write_text('GRUB_DEFAULT=saved\n')
        self.command('grub-probe', f'case $1 in --target=fs) echo {filesystem};; '
                                   f'*) echo "{abstraction}";; esac')
        result = self.run_script('sh', boot.HOOK, '9.9-new', KERNEL='9.8-old',
                                 SPACED_GRUB_DEFAULTS=str(grub))
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_a_disk_grub_cannot_write_to_gets_no_one_time_start(self):
        for filesystem, abstraction in (('btrfs', ''), ('ext2', 'lvm'), ('ext2', 'diskfilter mdraid1x')):
            with self.subTest(filesystem=filesystem, abstraction=abstraction):
                (self.root / 'log').unlink(missing_ok=True)
                self.arm(filesystem, abstraction)
                self.assertNotIn('grub-reboot', self.log())
                self.assertIn('grub-set-default gnulinux-9.8-old-advanced-uuid', self.log())
        self.start(KERNEL='9.8-old')
        self.assertEqual((self.state / 'notice').read_text(), 'manual\n')
        self.assertTrue((self.state / 'pending').exists(), 'the later choice is never confirmed')
        (self.state / 'notice').unlink()
        self.start(KERNEL='9.8-old')
        self.assertFalse((self.state / 'notice').exists(), 'the notice repeats at every start')
        self.start()
        self.assertIn('grub-set-default gnulinux-9.9-new-advanced-uuid', self.log())

    def test_an_ordinary_disk_still_gets_the_one_time_start(self):
        self.arm('ext2')
        self.assertIn('grub-reboot gnulinux-9.9-new-advanced-uuid', self.log())

    def test_the_display_check_reads_dkms_for_the_running_kernel(self):
        self.command('dkms', 'echo "$DKMS"')
        check = LIB / 'spaced-boot-display-ok'
        built = 'nvidia-current/580.1, 9.8-old, x86_64: installed'
        self.assertEqual(self.run_script('sh', check, DKMS=built).returncode, 10)
        self.assertNotEqual(self.run_script(
            'sh', check, DKMS=built + '\nnvidia-current/580.1, 9.9-new, x86_64: installed'
        ).returncode, 10)


class FirmwareTests(Harness):
    def setUp(self):
        super().setUp()
        self.firmware = self.root / 'firmware'
        for name in ('nvidia', 'amdgpu', 'radeon', 'i915', 'xe', 'intel'):
            (self.firmware / name).mkdir(parents=True)
        self.exclusions = self.root / 'cfg/absent'
        self.sys = self.root / 'sys'
        self.card('00:02.0', '0x8086')
        self.command('apt-get', 'echo "$*" >> "$LOG"')
        self.command('logger', 'exit 0')
        self.env.update(SPACED_FIRMWARE_DIR=str(self.firmware), SPACED_SYS_DIR=str(self.sys),
                        SPACED_FIRMWARE_EXCLUSIONS=str(self.exclusions),
                        SPACED_FIRMWARE_LOG=str(self.root / 'prune.log'))

    def card(self, address, vendor):
        device = self.sys / 'bus/pci/devices' / address
        device.mkdir(parents=True)
        (device / 'vendor').write_text(vendor + '\n')
        (device / 'class').write_text('0x030000\n')

    def test_boot_detects_multiple_gpus_without_external_pci_readers(self):
        self.card('01:00.0', '0x10de')
        self.card('02:00.0', '0x1002')
        devices = self.sys / 'bus/pci/devices'
        (devices / '02:00.0/class').write_text('0x040300\n')  # audio
        self.card('03:00.0', '0x1002')
        (devices / '03:00.0/vendor').unlink()  # removed during discovery
        for name in ('nvidia', 'i915', 'amdgpu'):
            (self.firmware / name).rmdir()
        self.command('cat', 'echo external-reader >> "$LOG"; exec /bin/cat "$@"')
        result = self.run_script('sh', LIB / 'spaced-firmware-restore')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, '')
        self.assertIn('firmware-nvidia-graphics', self.log())
        self.assertIn('firmware-intel-graphics', self.log())
        self.assertNotIn('firmware-amd-graphics', self.log())
        self.assertNotIn('external-reader', self.log())

    def test_boot_leaves_unrelated_firmware_exclusions_untouched(self):
        self.exclusions.parent.mkdir()
        self.exclusions.write_text('path-exclude=/usr/lib/firmware/nvidia/*\n')
        os.utime(self.exclusions, (1, 1))
        result = self.run_script('sh', LIB / 'spaced-firmware-restore')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.exclusions.stat().st_mtime, 1)
        self.assertEqual(self.log(), '')

    def test_a_card_added_later_gets_its_firmware_back(self):
        result = self.run_script('sh', LIB / 'spaced-firmware-prune')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse((self.firmware / 'amdgpu').exists())
        self.assertIn('path-exclude=/usr/lib/firmware/amdgpu/*', self.exclusions.read_text())
        self.assertNotIn('i915', self.exclusions.read_text())
        restore = LIB / 'spaced-firmware-restore'
        self.assertEqual(self.run_script('sh', restore).returncode, 0)
        self.assertEqual(self.log(), '', 'nothing was added, but packages were fetched')
        self.card('03:00.0', '0x1002')
        self.assertEqual(self.run_script('sh', restore).returncode, 0)
        self.assertIn('install --reinstall firmware-amd-graphics', self.log())
        self.assertNotIn('amdgpu', self.exclusions.read_text())
        self.assertIn('nvidia', self.exclusions.read_text())


class StorageTests(Harness):
    def test_the_installer_asks_for_more_than_the_system_takes(self):
        text = (ROOT / 'overlays/etc/calamares/modules/welcome.conf').read_text()
        required = int(text.split('requiredStorage:')[1].split()[0])
        sizes = [int(n) for f in ROOT.glob('**/footprint.json') if 'build' not in f.parts
                 for n in __import__('re').findall(r'\b\d{10}\b', f.read_text())]
        self.assertTrue(sizes, 'no measured size found')
        self.assertGreaterEqual(required * 10**9, 2 * max(sizes))

    def test_crash_files_stay_below_the_limit_and_the_newest_survive(self):
        crashes = self.root / 'crash'
        crashes.mkdir()
        for number in range(5):
            path = crashes / f'core.p{number}.1000'
            path.write_bytes(b'x' * 100_000)
            os.utime(path, (time.time() - 100 + number,) * 2)
        script = ROOT / 'overlays/etc/cron.daily/spaced-prune-crashes'
        self.run_script('sh', script, SPACED_CRASH_DIR=str(crashes), SPACED_CRASH_LIMIT_KB='250')
        self.assertEqual(sorted(p.name for p in crashes.iterdir()), ['core.p3.1000', 'core.p4.1000'])
        pattern = (ROOT / 'overlays/etc/sysctl.d/60-spaced-coredump.conf').read_text()
        self.assertIn('core_pattern = /var/crash/core.%e.%u\n', pattern)

    def test_the_first_restore_point_survives_a_leftover_lock(self):
        script = (ROOT / 'overlays/usr/local/sbin/spaced-first-boot-snapshot').read_text()
        self.assertNotIn('mkdir "$STATE_DIR/lock"', script)
        self.assertIn('/run/spaced-first-boot-snapshot.lock', script)

    def test_lvm2_stays_only_on_an_lvm_system(self):
        self.command('findmnt', 'echo /dev/sda2')
        self.command('apt-get', 'echo "$*" >> "$LOG"')
        for kind, removed in (('part', True), ('lvm', False)):
            (self.root / 'log').unlink(missing_ok=True)
            self.command('lsblk', f'printf "{kind}\\ndisk\\n"')
            self.assertEqual(self.run_script('sh', LIB / 'spaced-remove-lvm2').returncode, 0)
            self.assertEqual('purge lvm2' in self.log(), removed, kind)

    def test_log_rotation_and_desktop_messages_are_installed(self):
        packages = (ROOT / 'config/packages.yaml').read_text()
        self.assertIn('  - logrotate\n', packages)
        self.assertIn('  - libnotify-bin\n', packages)
        # The package list installs it. debootstrap must leave it out: it needs cron, whose own dependency on
        # sysusers is not configured yet at that point, and the ISO build stops (12.26.4).
        excluded = (ROOT / 'live-build/auto/config').read_text().split('--exclude=', 1)[1].split('"', 1)[0].split(',')
        self.assertLessEqual({'logrotate', 'cron', 'cron-daemon-common'}, set(excluded))


class LoginTests(Harness):
    def test_one_damaged_file_does_not_stop_the_other_migrations(self):
        config = self.root / 'config'
        (config / 'compiz/compizconfig').mkdir(parents=True)
        (config / 'compiz/compizconfig/Default.ini').write_text('broken line\n')
        (config / 'mimeapps.list').write_text('text/plain=pluma.desktop\n')
        self.command('gsettings', 'exit 1')
        result = self.run_script(sys.executable, LIB / 'migrate-desktop.py',
                                 XDG_CONFIG_HOME=str(config), HOME=str(self.root))
        self.assertEqual(result.returncode, 1)
        self.assertIn("'window focus' will retry", result.stderr)
        self.assertTrue((config / 'spaced/desktop-migration-12.26.2-removed-wallpapers-v1').exists())
        (config / 'compiz/compizconfig/Default.ini').write_text('[core]\n')
        result = self.run_script(sys.executable, LIB / 'migrate-desktop.py',
                                 XDG_CONFIG_HOME=str(config), HOME=str(self.root))
        self.assertEqual(result.returncode, 0, result.stderr)
        mime = (config / 'mimeapps.list').read_text()
        self.assertTrue(mime.startswith('[Default Applications]'), mime)

    def test_root_gets_no_music_folder(self):
        script = next(ROOT.glob('overlays/etc/**/spaced-xdg-user-dirs.sh'))
        self.command('xdg-user-dirs-update', 'echo ran >> "$LOG"')
        for uid, expected in (('0', ''), ('115', ''), ('1000', 'ran\n')):
            self.command('id', f'echo {uid}')
            self.run_script('sh', script, HOME=str(self.root))
            self.assertEqual(self.log(), expected, uid)


if __name__ == '__main__':
    unittest.main()
