"""Issue #447 milestone 1: spaced-hibernation-setup decides and configures
hibernation from fake /sys, /proc and /etc trees with stubbed privileged tools.
No real swap, GRUB or initramfs is touched: SPACED_ROOT redirects everything."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / 'overlays/usr/local/bin/spaced-hibernation-setup'

SWAPS_HEADER = 'Filename\t\t\t\tType\t\tSize\t\tUsed\tPriority\n'
# filefrag: first physical extent starts at block 1048576, 4096-byte blocks.
FILEFRAG = ('Filesystem type is: 0xEF53\n'
            'File size of /swapfile is 8589934592 (2097152 blocks of 4096 bytes)\n'
            ' ext:     logical_offset:        physical_offset: length:   expected: flags:\n'
            '       0:        0.. 2097151:  1048576..3145727: 2097152:             last,eof\n')


class HibernationSetupTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.bin = Path(self.temp.name) / 'bin'
        self.bin.mkdir()
        self.machine(kernel='freeze mem disk', image_size='4294967296',
                     mem_sleep='s2idle [deep]', memtotal='2048',
                     cmdline='BOOT_IMAGE=/vmlinuz ro quiet',
                     swaps=SWAPS_HEADER, secure_boot='SecureBoot disabled',
                     root_src='/dev/sda1', root_fs='ext4',
                     root_uuid='rootfs-uuid', partition_uuid='swapfs-uuid')

    def write(self, relpath, content):
        path = self.root / relpath
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)

    def stub(self, name, body):
        path = self.bin / name
        path.write_text('#!/bin/sh\n' + body + '\n')
        path.chmod(0o755)

    def machine(self, *, kernel, image_size, mem_sleep, memtotal, cmdline,
                swaps, secure_boot, root_src, root_fs, root_uuid, partition_uuid,
                df_avail_kb='8388608', crypttab=''):
        self.write('sys/power/state', kernel + '\n')
        self.write('sys/power/mem_sleep', mem_sleep + '\n')
        if image_size:
            self.write('sys/power/image_size', image_size + '\n')
        self.write('proc/cmdline', cmdline + '\n')
        self.write('proc/meminfo', f'MemTotal: {memtotal} kB\n')
        self.write('proc/swaps', swaps)
        self.write('etc/default/grub', 'GRUB_CMDLINE_LINUX="quiet splash"\n')
        if crypttab:
            self.write('etc/crypttab', crypttab)
        self.stub('mokutil', f'echo "{secure_boot}"')
        self.stub('findmnt', (
            'case "$2" in\n'
            '  FSTYPE) echo ' + root_fs + ' ;;\n'
            '  *) echo ' + root_src + ' ;;\n'
            'esac'))
        self.stub('blkid', (
            'case "$5" in\n'
            f'  {root_src}) echo {root_uuid} ;;\n'
            f'  /dev/sda2) echo {partition_uuid} ;;\n'
            '  *) echo disk-uuid ;;\n'
            'esac'))
        self.stub('filefrag', 'cat <<EOF\n' + FILEFRAG + 'EOF')
        self.stub('getconf', 'echo 4096')
        self.stub('df', 'printf "Filesystem 1K-blocks Used Available Use%% Mounted on\\n'
                        f'/dev/sda1 16777216 0 {df_avail_kb} 0%% /\\n"')
        self.stub('mkswap', 'exit 0')
        self.stub('swapon', f'echo "swapon $*" >> "$CALLS"')
        self.stub('swapoff', f'echo "swapoff $*" >> "$CALLS"')
        self.stub('update-grub', 'exit 0')
        self.stub('update-initramfs', 'exit 0')
        self.stub('cryptsetup', 'exit 1')
        self.stub('btrfs', (
            'case "$1 $2" in\n'
            '  "filesystem mkswapfile") touch "$5"; echo "btrfs mkswapfile $5" >> "$CALLS" ;;\n'
            '  "inspect-internal map-swapfile") echo 10530816 ;;\n'
            'esac'))

    def run_tool(self, *args, privileged=True, root=None):
        env = dict(os.environ, SPACED_ROOT=root or str(self.root),
                   PATH=f'{self.bin}:{os.environ["PATH"]}',
                   CALLS=str(self.root / 'calls.log'))
        if privileged:
            env['SPACED_UNPRIVILEGED_SETUP'] = '1'
        else:
            env.pop('SPACED_UNPRIVILEGED_SETUP', None)
        return subprocess.run([str(TOOL), *args], env=env,
                              capture_output=True, text=True, timeout=60)

    def grub_text(self):
        return (self.root / 'etc/default/grub').read_text()

    def test_tool_is_executable(self):
        self.assertTrue(os.access(TOOL, os.X_OK), 'spaced-hibernation-setup must be executable')

    def test_explain_kernel_unsupported(self):
        self.machine(kernel='freeze mem', image_size='4294967296', mem_sleep='deep [s2idle]',
                     memtotal='2048', cmdline='ro quiet', swaps=SWAPS_HEADER,
                     secure_boot='SecureBoot disabled', root_src='/dev/sda1', root_fs='ext4',
                     root_uuid='rootfs-uuid', partition_uuid='swapfs-uuid')
        result = self.run_tool('--explain')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('Hibernation kernel: unsupported\n', result.stdout)
        self.assertIn('Hibernation ready: no\n', result.stdout)
        self.assertIn('lockdown or nohibernate', result.stdout)

    def test_explain_secure_boot_on(self):
        self.machine(kernel='freeze mem disk', image_size='4294967296', mem_sleep='deep [s2idle]',
                     memtotal='2048', cmdline='ro quiet resume=UUID=abcd',
                     swaps=SWAPS_HEADER + '/swapfile\tfile\t\t8388608\t0\t-1\n',
                     secure_boot='SecureBoot enabled', root_src='/dev/sda1', root_fs='ext4',
                     root_uuid='rootfs-uuid', partition_uuid='swapfs-uuid')
        result = self.run_tool('--explain')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('Secure Boot: on\n', result.stdout)
        self.assertIn('Hibernation ready: no\n', result.stdout)
        self.assertIn('Secure Boot is on', result.stdout)

    def test_explain_encrypted_swap_without_resume(self):
        self.machine(kernel='freeze mem disk', image_size='4294967296', mem_sleep='deep [s2idle]',
                     memtotal='2048', cmdline='ro quiet',
                     swaps=SWAPS_HEADER + '/dev/mapper/root_crypt\tpartition\t16777216\t0\t-2\n',
                     secure_boot='SecureBoot disabled', root_src='/dev/mapper/root', root_fs='ext4',
                     root_uuid='rootfs-uuid', partition_uuid='swapfs-uuid')
        result = self.run_tool('--explain')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('Encrypted swap: yes\n', result.stdout)
        self.assertIn('Resume: missing\n', result.stdout)
        self.assertIn('Encrypted swap has no resume configured', result.stdout)
        self.assertIn('Hibernation ready: no\n', result.stdout)

    def test_explain_ready(self):
        self.machine(kernel='freeze mem disk', image_size='4294967296', mem_sleep='deep [s2idle]',
                     memtotal='2048', cmdline='ro quiet resume=UUID=abcd resume_offset=4242',
                     swaps=SWAPS_HEADER + '/swapfile\tfile\t\t8388608\t0\t-1\n',
                     secure_boot='SecureBoot disabled', root_src='/dev/sda1', root_fs='ext4',
                     root_uuid='rootfs-uuid', partition_uuid='swapfs-uuid')
        result = self.run_tool('--explain')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('Hibernation ready: yes\n', result.stdout)
        self.assertIn('Everything needed is present.', result.stdout)

    def test_explain_swap_too_small(self):
        self.machine(kernel='freeze mem disk', image_size='8589934592', mem_sleep='deep [s2idle]',
                     memtotal='2048', cmdline='ro quiet resume=UUID=abcd',
                     swaps=SWAPS_HEADER + '/swapfile\tfile\t\t2097152\t0\t-1\n',
                     secure_boot='SecureBoot disabled', root_src='/dev/sda1', root_fs='ext4',
                     root_uuid='rootfs-uuid', partition_uuid='swapfs-uuid')
        result = self.run_tool('--explain')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('Swap fit: no\n', result.stdout)
        self.assertIn('Swap is smaller than the hibernation image', result.stdout)

    def test_explain_reports_rekeyed_swap(self):
        self.machine(kernel='freeze mem disk', image_size='4294967296', mem_sleep='deep [s2idle]',
                     memtotal='2048', cmdline='ro quiet resume=UUID=abcd',
                     swaps=SWAPS_HEADER + '/dev/mapper/root_crypt\tpartition\t16777216\t0\t-2\n',
                     secure_boot='SecureBoot disabled', root_src='/dev/mapper/root', root_fs='ext4',
                     root_uuid='rootfs-uuid', partition_uuid='swapfs-uuid',
                     crypttab='root_crypt\tUUID=abc\t/dev/urandom\n')
        result = self.run_tool('--explain')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('Swap re-key: random\n', result.stdout)
        self.assertIn('Hibernation ready: no\n', result.stdout)
        self.assertIn('re-keyed at every boot', result.stdout)

    def test_setup_refuses_rekeyed_swap(self):
        self.machine(kernel='freeze mem disk', image_size='4294967296', mem_sleep='deep [s2idle]',
                     memtotal='2048', cmdline='ro quiet',
                     swaps=SWAPS_HEADER + '/dev/mapper/root_crypt\tpartition\t16777216\t0\t-2\n',
                     secure_boot='SecureBoot disabled', root_src='/dev/mapper/root', root_fs='ext4',
                     root_uuid='rootfs-uuid', partition_uuid='swapfs-uuid',
                     crypttab='root_crypt\tUUID=abc\t/dev/random\n')
        result = self.run_tool()
        self.assertEqual(result.returncode, 1)
        self.assertIn('re-keyed at every boot', result.stderr)
        self.assertFalse((self.root / 'swapfile').exists())

    def test_setup_creates_swapfile_fstab_grub_and_initramfs(self):
        result = self.run_tool()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('Hibernation: configured\n', result.stdout)
        swapfile = self.root / 'swapfile'
        self.assertTrue(swapfile.is_file(), 'setup must create the swap file')
        self.assertEqual(swapfile.stat().st_mode & 0o777, 0o600)
        # The fstab line names the swap file itself, not the root UUID.
        self.assertIn('/swapfile\tnone\tswap\tsw,pri=0\t0\t0\n',
                      (self.root / 'etc/fstab').read_text())
        self.assertIn('swapon', (self.root / 'calls.log').read_text(),
                      'the new swap file must be activated')
        grub = self.grub_text()
        self.assertIn('resume=UUID=rootfs-uuid', grub)
        # resume_offset is in 4096-byte pages: filefrag's first physical block.
        self.assertIn('resume_offset=1048576', grub)
        self.assertIn('rtc_cmos.use_acpi_alarm=1', grub)
        self.assertIn('quiet splash', grub)
        self.assertEqual((self.root / 'etc/initramfs-tools/conf.d/resume').read_text(),
                         'RESUME=UUID=rootfs-uuid\n')

    def test_setup_does_not_duplicate_the_fstab_entry(self):
        self.write('etc/fstab', '/swapfile\tnone\tswap\tsw,pri=0\t0\t0\n')
        result = self.run_tool()
        self.assertEqual(result.returncode, 0, result.stderr)
        fstab = (self.root / 'etc/fstab').read_text()
        self.assertEqual(fstab.count('/swapfile'), 1, fstab)

    def test_setup_resumes_from_the_largest_swap(self):
        # A 2 GiB partition and a 4 GiB image: the RAM-sized swap file just
        # created (8 GiB) is the largest single swap and must be the resume
        # target, not the too-small partition.
        self.machine(kernel='freeze mem disk', image_size='4294967296', mem_sleep='deep [s2idle]',
                     memtotal='8388608', cmdline='ro quiet',
                     swaps=SWAPS_HEADER + '/dev/sda2\tpartition\t2097152\t0\t-2\n',
                     secure_boot='SecureBoot disabled', root_src='/dev/sda1', root_fs='ext4',
                     root_uuid='rootfs-uuid', partition_uuid='swapfs-uuid',
                     df_avail_kb='16777216')
        result = self.run_tool()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((self.root / 'swapfile').is_file())
        grub = self.grub_text()
        self.assertIn('resume=UUID=rootfs-uuid', grub)
        self.assertIn('resume_offset=1048576', grub)
        self.assertNotIn('resume=UUID=swapfs-uuid', grub)

    def test_setup_uses_btrfs_swapfile_offset(self):
        # btrfs root with an existing large-enough swap file: no new file is
        # made (it would block Timeshift snapshots), and the offset comes from
        # btrfs map-swapfile, which already prints pages.
        self.machine(kernel='freeze mem disk', image_size='4294967296', mem_sleep='deep [s2idle]',
                     memtotal='2048', cmdline='ro quiet',
                     swaps=SWAPS_HEADER + '/swapfile\tfile\t\t8388608\t0\t-1\n',
                     secure_boot='SecureBoot disabled', root_src='/dev/sda1', root_fs='btrfs',
                     root_uuid='rootfs-uuid', partition_uuid='swapfs-uuid')
        result = self.run_tool()
        self.assertEqual(result.returncode, 0, result.stderr)
        calls = self.root / 'calls.log'
        self.assertNotIn('btrfs mkswapfile', calls.read_text() if calls.exists() else '')
        self.assertIn('resume=UUID=rootfs-uuid', self.grub_text())
        self.assertIn('resume_offset=10530816', self.grub_text())

    def test_setup_btrfs_root_needs_a_swap_partition(self):
        self.machine(kernel='freeze mem disk', image_size='4294967296', mem_sleep='deep [s2idle]',
                     memtotal='2048', cmdline='ro quiet', swaps=SWAPS_HEADER,
                     secure_boot='SecureBoot disabled', root_src='/dev/sda1', root_fs='btrfs',
                     root_uuid='rootfs-uuid', partition_uuid='swapfs-uuid')
        result = self.run_tool()
        self.assertEqual(result.returncode, 1)
        self.assertIn('swap partition', result.stderr)
        self.assertIn('Timeshift', result.stderr)
        self.assertFalse((self.root / 'swapfile').exists())
        self.assertEqual(self.grub_text(), 'GRUB_CMDLINE_LINUX="quiet splash"\n')

    def test_setup_dd_fallback_makes_a_ram_sized_file(self):
        # bs=1M with a count in MiB: 2 GiB of RAM plus 1 MiB.
        self.machine(kernel='freeze mem disk', image_size='4294967296', mem_sleep='deep [s2idle]',
                     memtotal='2048', cmdline='ro quiet', swaps=SWAPS_HEADER,
                     secure_boot='SecureBoot disabled', root_src='/dev/sda1', root_fs='vfat',
                     root_uuid='rootfs-uuid', partition_uuid='swapfs-uuid')
        result = self.run_tool()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.root / 'swapfile').stat().st_size, 3 * 1024 * 1024)

    def test_setup_swapoffs_an_in_use_swap_file(self):
        in_use = f'{self.root / "swapfile"}\tfile\t\t2097152\t0\t-1\n'
        self.machine(kernel='freeze mem disk', image_size='4294967296', mem_sleep='deep [s2idle]',
                     memtotal='2048', cmdline='ro quiet',
                     swaps=SWAPS_HEADER + in_use,
                     secure_boot='SecureBoot disabled', root_src='/dev/sda1', root_fs='ext4',
                     root_uuid='rootfs-uuid', partition_uuid='swapfs-uuid')
        result = self.run_tool()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('swapoff', (self.root / 'calls.log').read_text())

    def test_setup_swapoffs_with_the_default_root(self):
        # The real run has ROOT=/ : "//swapfile" is not the name /proc/swaps uses.
        in_use = f'{self.root / "swapfile"}\tfile\t\t2097152\t0\t-1\n'
        self.write('proc/swaps', SWAPS_HEADER + in_use)
        result = self.run_tool(root=f'{self.root}/')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(f'swapoff {self.root}/swapfile\n', (self.root / 'calls.log').read_text())

    def dm_swap(self, crypttab):
        # /proc/swaps names device-mapper swap by its kernel name, not /dev/mapper/<name>.
        self.write('proc/swaps', SWAPS_HEADER + '/dev/dm-1\tpartition\t16777216\t0\t-2\n')
        self.write('sys/block/dm-1/dm/name', 'cryptswap\n')
        self.write('etc/crypttab', crypttab)

    def test_random_key_swap_is_refused_by_its_kernel_name(self):
        self.dm_swap('cryptswap /dev/sda3 /dev/urandom swap\n')
        self.assertIn('Swap re-key: random\n', self.run_tool('--explain').stdout)
        result = self.run_tool()
        self.assertEqual(result.returncode, 1)
        self.assertEqual(self.grub_text(), 'GRUB_CMDLINE_LINUX="quiet splash"\n')

    def test_encrypted_swap_by_its_kernel_name_resumes_from_the_mapper(self):
        self.dm_swap('cryptswap UUID=abcd none luks\n')
        self.assertIn('Encrypted swap: yes\n', self.run_tool('--explain').stdout)
        result = self.run_tool()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('resume=/dev/mapper/cryptswap', self.grub_text())

    def test_running_setup_twice_adds_nothing(self):
        self.assertEqual(self.run_tool().returncode, 0)
        first = self.grub_text()
        self.assertIn('rtc_cmos.use_acpi_alarm=1', first)
        self.assertEqual(self.run_tool().returncode, 0)
        self.assertEqual(self.grub_text(), first)

    def test_setup_dies_when_swapoff_fails(self):
        in_use = f'{self.root / "swapfile"}\tfile\t\t2097152\t0\t-1\n'
        self.machine(kernel='freeze mem disk', image_size='4294967296', mem_sleep='deep [s2idle]',
                     memtotal='2048', cmdline='ro quiet',
                     swaps=SWAPS_HEADER + in_use,
                     secure_boot='SecureBoot disabled', root_src='/dev/sda1', root_fs='ext4',
                     root_uuid='rootfs-uuid', partition_uuid='swapfs-uuid')
        self.stub('swapoff', 'exit 1')
        result = self.run_tool()
        self.assertEqual(result.returncode, 1)
        self.assertIn('swapoff', result.stderr)
        self.assertFalse((self.root / 'swapfile').exists())

    def test_setup_dies_when_space_is_short(self):
        # 1 GiB free, 2 GiB of RAM plus 2 GiB needed: die with both numbers and
        # change nothing.
        self.machine(kernel='freeze mem disk', image_size='4294967296', mem_sleep='deep [s2idle]',
                     memtotal='2048', cmdline='ro quiet', swaps=SWAPS_HEADER,
                     secure_boot='SecureBoot disabled', root_src='/dev/sda1', root_fs='ext4',
                     root_uuid='rootfs-uuid', partition_uuid='swapfs-uuid',
                     df_avail_kb='1048576')
        result = self.run_tool()
        self.assertEqual(result.returncode, 1)
        self.assertIn('1.0 GiB free', result.stderr)
        self.assertIn('2.0 GiB needed', result.stderr)
        self.assertFalse((self.root / 'swapfile').exists())
        self.assertFalse((self.root / 'etc/fstab').exists())
        self.assertEqual(self.grub_text(), 'GRUB_CMDLINE_LINUX="quiet splash"\n')

    def test_setup_replaces_existing_resume_tokens(self):
        self.write('etc/default/grub',
                   'GRUB_CMDLINE_LINUX="quiet splash resume=UUID=old resume_offset=999"\n')
        result = self.run_tool()
        self.assertEqual(result.returncode, 0, result.stderr)
        grub = self.grub_text()
        self.assertIn('resume=UUID=rootfs-uuid', grub)
        self.assertIn('resume_offset=1048576', grub)
        self.assertNotIn('UUID=old', grub)
        self.assertNotIn('resume_offset=999', grub)
        self.assertIn('quiet splash', grub)
        bak = (self.root / 'etc/default/grub.spaced-bak').read_text()
        self.assertIn('resume=UUID=old', bak)

    def test_setup_drops_stale_resume_offset_for_a_partition(self):
        self.write('etc/default/grub',
                   'GRUB_CMDLINE_LINUX="quiet splash resume=UUID=old resume_offset=999"\n')
        self.machine(kernel='freeze mem disk', image_size='4294967296', mem_sleep='deep [s2idle]',
                     memtotal='2048', cmdline='ro quiet',
                     swaps=SWAPS_HEADER + '/dev/sda2\tpartition\t16777216\t0\t-2\n',
                     secure_boot='SecureBoot disabled', root_src='/dev/sda1', root_fs='ext4',
                     root_uuid='rootfs-uuid', partition_uuid='swapfs-uuid')
        result = self.run_tool()
        self.assertEqual(result.returncode, 0, result.stderr)
        grub = self.grub_text()
        self.assertIn('resume=UUID=swapfs-uuid', grub)
        self.assertNotIn('resume_offset', grub)

    def test_setup_uses_existing_swap_partition_uuid(self):
        self.machine(kernel='freeze mem disk', image_size='4294967296', mem_sleep='deep [s2idle]',
                     memtotal='2048', cmdline='ro quiet',
                     swaps=SWAPS_HEADER + '/dev/sda2\tpartition\t16777216\t0\t-2\n',
                     secure_boot='SecureBoot disabled', root_src='/dev/sda1', root_fs='ext4',
                     root_uuid='rootfs-uuid', partition_uuid='swapfs-uuid')
        result = self.run_tool()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse((self.root / 'swapfile').exists(), 'an existing swap partition must be kept')
        self.assertIn('resume=UUID=swapfs-uuid', self.grub_text())
        self.assertNotIn('resume_offset', self.grub_text())

    def test_setup_keeps_mapper_name_for_encrypted_swap(self):
        self.machine(kernel='freeze mem disk', image_size='4294967296', mem_sleep='deep [s2idle]',
                     memtotal='2048', cmdline='ro quiet',
                     swaps=SWAPS_HEADER + '/dev/mapper/root_crypt\tpartition\t16777216\t0\t-2\n',
                     secure_boot='SecureBoot disabled', root_src='/dev/mapper/root', root_fs='ext4',
                     root_uuid='rootfs-uuid', partition_uuid='swapfs-uuid')
        result = self.run_tool()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('resume=/dev/mapper/root_crypt', self.grub_text())
        self.assertEqual((self.root / 'etc/initramfs-tools/conf.d/resume').read_text(),
                         'RESUME=/dev/mapper/root_crypt\n')

    def test_setup_is_idempotent_when_configured(self):
        self.machine(kernel='freeze mem disk', image_size='4294967296', mem_sleep='deep [s2idle]',
                     memtotal='2048', cmdline='ro quiet resume=UUID=abcd resume_offset=4242',
                     swaps=SWAPS_HEADER + '/swapfile\tfile\t\t8388608\t0\t-1\n',
                     secure_boot='SecureBoot disabled', root_src='/dev/sda1', root_fs='ext4',
                     root_uuid='rootfs-uuid', partition_uuid='swapfs-uuid')
        result = self.run_tool()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('already configured', result.stdout)
        self.assertEqual(self.grub_text(), 'GRUB_CMDLINE_LINUX="quiet splash"\n')

    def test_setup_refuses_secure_boot(self):
        self.machine(kernel='freeze mem disk', image_size='4294967296', mem_sleep='deep [s2idle]',
                     memtotal='2048', cmdline='ro quiet', swaps=SWAPS_HEADER,
                     secure_boot='SecureBoot enabled', root_src='/dev/sda1', root_fs='ext4',
                     root_uuid='rootfs-uuid', partition_uuid='swapfs-uuid')
        result = self.run_tool()
        self.assertEqual(result.returncode, 1)
        self.assertIn('Secure Boot is on', result.stderr)
        self.assertFalse((self.root / 'swapfile').exists())

    def test_setup_refuses_kernel_without_disk(self):
        self.machine(kernel='freeze mem', image_size='4294967296', mem_sleep='deep [s2idle]',
                     memtotal='2048', cmdline='ro quiet', swaps=SWAPS_HEADER,
                     secure_boot='SecureBoot disabled', root_src='/dev/sda1', root_fs='ext4',
                     root_uuid='rootfs-uuid', partition_uuid='swapfs-uuid')
        result = self.run_tool()
        self.assertEqual(result.returncode, 1)
        self.assertIn('lockdown or nohibernate', result.stderr)

    def test_setup_needs_root(self):
        # The hermetic suite runs as fake root, so the root check is proven by
        # a stubbed id that reports an ordinary user.
        self.stub('id', 'echo 1001')
        result = self.run_tool(privileged=False)
        self.assertEqual(result.returncode, 1)
        self.assertIn('Run as root', result.stderr)

    def test_zram_swap_is_not_counted(self):
        self.machine(kernel='freeze mem disk', image_size='4294967296', mem_sleep='deep [s2idle]',
                     memtotal='2048', cmdline='ro quiet',
                     swaps=SWAPS_HEADER + '/dev/zram0\tpartition\t4194304\t0\t-1\n',
                     secure_boot='SecureBoot disabled', root_src='/dev/sda1', root_fs='ext4',
                     root_uuid='rootfs-uuid', partition_uuid='swapfs-uuid')
        result = self.run_tool('--explain')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('Swap fit: no\n', result.stdout)


if __name__ == '__main__':
    unittest.main()