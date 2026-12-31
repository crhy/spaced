"""Offline checks for the #449 installed-system VM gates.

Nothing here starts QEMU, needs a release image, a network, root or a display:
the scripts are syntax-checked, their argument handling is exercised with a
placeholder ISO, and the host-side helpers they ship (the probe package
builder, the flat APT repository and the GRUB menu parser) run against
throwaway directories. The regression checks below lock in the bugs an earlier
attempt of these gates had: a package list captured before the probe package
was installed (which can never diff clean after an undo), a restore-point log
line the shipped helper never prints, and an SSH restore of the installed
system that left out the packages sshd needs but the installer autoremoves.
"""
from pathlib import Path
import atexit
import os
import re
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
QEMU_DIR = ROOT / 'scripts/vm/qemu'
GATES = (QEMU_DIR / 'undo-update-gate.sh', QEMU_DIR / 'boot-fallback-gate.sh')
LIBRARY = QEMU_DIR / 'installed-system.sh'
COMMON = QEMU_DIR / 'common.sh'

_ISO_DIR = tempfile.mkdtemp(prefix='spaced-undo-gate-iso-')
ISO = str(Path(_ISO_DIR) / 'placeholder.iso')
Path(ISO).write_bytes(b'')
atexit.register(shutil.rmtree, _ISO_DIR, ignore_errors=True)


def read(path):
    return path.read_text(encoding='utf-8')


def run(script, *arguments, **kwargs):
    return subprocess.run(['bash', str(script), *arguments],
                          capture_output=True, text=True, timeout=60, **kwargs)


def helper_source(gate, begin, end):
    """The lines between the BEGIN/END markers a test extracts from a gate."""
    lines = read(gate).splitlines()
    start = next(index for index, line in enumerate(lines)
                 if line.startswith(begin))
    finish = next(index for index, line in enumerate(lines)
                  if line.startswith(end))
    return '\n'.join(lines[start + 1:finish]) + '\n'


def grub_parser():
    """The python program the boot fallback gate pipes to the guest."""
    source = read(GATES[1])
    return source.split("guest_ssh 'python3 -' <<'PY'\n", 1)[1].split('\nPY\n', 1)[0] + '\n'


class SyntaxTests(unittest.TestCase):
    def test_every_script_parses(self):
        for path in (COMMON, LIBRARY, *GATES):
            with self.subTest(path=path.name):
                result = subprocess.run(['bash', '-n', str(path)],
                                        capture_output=True, text=True, timeout=30)
                self.assertEqual(result.returncode, 0, result.stderr)


class ArgumentTests(unittest.TestCase):
    def test_usage_and_exit_two_without_an_iso(self):
        for gate in GATES:
            with self.subTest(gate=gate.name):
                result = run(gate)
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertIn('Usage:', result.stderr)
                self.assertIn(gate.stem, result.stderr)

    def test_missing_iso_is_refused(self):
        for gate in GATES:
            with self.subTest(gate=gate.name):
                result = run(gate, str(Path(_ISO_DIR) / 'absent.iso'))
                self.assertIn(result.returncode, (1, 2), result.stderr)
                self.assertNotIn('QEMU', result.stdout)

    def test_gates_reuse_the_shared_common_helpers(self):
        for gate in GATES:
            with self.subTest(gate=gate.name):
                source = read(gate)
                self.assertIn('common.sh', source)
                self.assertIn('require_file "$ISO"', source)
                self.assertIn('$PROJECT_ROOT', source)

    def test_gates_share_the_installed_system_skeleton(self):
        for gate in GATES:
            with self.subTest(gate=gate.name):
                source = read(gate)
                self.assertIn('installed-system.sh', source)
                self.assertIn('prepare_installed_ssh', source)
                self.assertIn('wait_for_first_boot_snapshot', source)


class ProbeRepositoryTests(unittest.TestCase):
    """The probe packages and the flat repository the undo gate serves."""

    @classmethod
    def setUpClass(cls):
        cls.directory = tempfile.mkdtemp(prefix='spaced-probe-')
        cls.pool = Path(cls.directory) / 'pool'
        cls.repo = Path(cls.directory) / 'repo'
        cls.pool.mkdir()
        source = helper_source(GATES[0], '# BEGIN PROBE BUILDER',
                               '# END PROBE BUILDER')
        cls.source = source

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.directory, ignore_errors=True)

    def build(self):
        script = (
            'PROBE_PACKAGE=spaced-gate-probe\n' + self.source + '\n'
            'build_probe_deb "$1" "$2" "$4"\n'
            'build_probe_deb "$1" "$2" "$5"\n'
            'build_probe_repo "$1" "$2" "$3"\n'
        )
        return subprocess.run(
            ['bash', '-c', script, 'probe', self.directory, str(self.pool),
             str(self.repo), '1.0', '1.1'], capture_output=True, text=True, timeout=60)

    def test_the_probe_packages_are_valid_debs(self):
        result = self.build()
        self.assertEqual(result.returncode, 0, result.stderr)
        for version in ('1.0', '1.1'):
            deb = self.pool / f'spaced-gate-probe_{version}_amd64.deb'
            with self.subTest(version=version):
                self.assertTrue(deb.is_file(), f'{deb} was not built')
                info = subprocess.run(['dpkg-deb', '--info', str(deb)],
                                      capture_output=True, text=True, timeout=30)
                self.assertEqual(info.returncode, 0, info.stderr)
                self.assertIn('Package: spaced-gate-probe', info.stdout)
                self.assertIn(f'Version: {version}', info.stdout)
                self.assertIn('Architecture: amd64', info.stdout)

    def test_the_repository_indexes_both_versions(self):
        result = self.build()
        self.assertEqual(result.returncode, 0, result.stderr)
        packages = self.repo / 'Packages'
        self.assertTrue(packages.is_file(), 'dpkg-scanpackages wrote no Packages')
        versions = re.findall(r'^Version: (.+)$', packages.read_text(), re.MULTILINE)
        self.assertEqual(sorted(versions), ['1.0', '1.1'])
        self.assertTrue((self.repo / 'Packages.gz').is_file())

    def test_the_repository_line_is_a_flat_untrusted_source(self):
        source = read(GATES[0])
        self.assertIn('deb [trusted=yes] file://$GUEST_REPO ./', source)
        self.assertNotIn('apt-ftparchive', source)

    def test_the_probe_postinst_is_executable_and_gated_on_the_trigger(self):
        # The interrupted-update case is only possible if the probe ships an
        # executable postinst that stalls while its trigger file exists: dpkg
        # runs maintainer scripts directly, and the gate kills the update while
        # dpkg is configuring. An ordinary update leaves the trigger absent, so
        # this never delays the clean update path. The stall path must also match
        # the trigger file the gate arms, or the interrupt would never happen.
        result = self.build()
        self.assertEqual(result.returncode, 0, result.stderr)
        trigger = re.search(r'^SLOW_POSTINST_TRIGGER=(\S+)$',
                            read(GATES[0]), re.MULTILINE).group(1)
        deb = self.pool / 'spaced-gate-probe_1.1_amd64.deb'
        ctrl = Path(self.directory) / 'ctrl-1.1'
        extract = subprocess.run(['dpkg-deb', '-e', str(deb), str(ctrl)],
                                 capture_output=True, text=True, timeout=30)
        self.assertEqual(extract.returncode, 0, extract.stderr)
        postinst = ctrl / 'postinst'
        self.assertTrue(postinst.is_file(), 'the probe ships no postinst')
        self.assertTrue(postinst.stat().st_mode & 0o111,
                        'the probe postinst is not executable, dpkg could not run it')
        body = postinst.read_text(encoding='utf-8')
        self.assertIn(trigger, body)
        self.assertIn('sleep', body)


class UndoGateRegressionTests(unittest.TestCase):
    """The bugs an earlier attempt of these gates had."""

    def test_the_installed_system_restore_rebuilds_what_sshd_needs(self):
        # The installer's APT backend autoremoves openssh-server's dependency
        # closure along with the server itself, and sshd-session links against
        # libwtmpdb.so.0. Restoring only openssh-server's own files leaves a
        # listener that starts and then kills every connection before the
        # version banner, which both gates would report only as an SSH timeout
        # minutes later. Pin the closure, the loader refresh and the check that
        # proves sshd-session can load before the gate reboots into the disk.
        source = read(LIBRARY)
        restore = source[source.index('for package in openssh-server'):]
        restore = restore[:restore.index('chpasswd')]
        for package in ('openssh-server', 'openssh-sftp-server', 'libwtmpdb0'):
            self.assertIn(package, restore)
        self.assertIn('ldconfig', restore)
        self.assertIn('ldd /usr/lib/openssh/sshd-session', source)

    def test_the_package_list_is_captured_after_the_probe_install(self):
        # The restore point the update takes covers the system as it is when
        # the helper runs; the comparison list must be that state, not the
        # pre-probe state (which lacks the probe package itself).
        source = read(GATES[0])
        serve = source.index('run_guest_job serve')
        capture = source.index('packages_list > "$OUT/packages-before.txt"')
        update = source.index('run_guest_job "update$C"')
        self.assertLess(serve, capture)
        self.assertLess(capture, update)

    def test_the_restore_point_line_is_the_one_the_helper_prints(self):
        source = read(GATES[0])
        # overlays/usr/lib/spaced-linux/spaced-update-helper logs exactly
        # 'A restore point was taken before the update.' on success.
        self.assertIn('A restore point was taken before the update.', source)
        self.assertIn('grep -qF "$RESTORE_POINT_LINE"', source)
        self.assertNotIn('Restore point created', source)

    def test_the_interrupted_update_is_undone_after_its_restore_point(self):
        # Issue #449 item 2 requires an interrupted-update case in the VM
        # acceptance. The gate must arm the slow postinst BEFORE it launches the
        # update it will interrupt, require the restore point that update took
        # before its undo, and report that undo's snapshot -- otherwise the undo
        # could race the kill or restore a snapshot that predates the update.
        source = read(GATES[0])
        arm = source.index('touch $SLOW_POSTINST_TRIGGER')
        launch = source.index('apt-install $PROBE_PACKAGE > /root/spaced-gate-interrupt.log')
        kill = source.index('kill -KILL -$INTERRUPT_PGID')
        undo = source.index('run_undo_apply_job undo-apply-int')
        self.assertLess(arm, launch)
        self.assertLess(kill, undo)
        # The interrupted update's restore point is checked from its own log, and
        # the final result must name the snapshot that undo actually restored.
        self.assertIn('grep -qF "$RESTORE_POINT_LINE" "$OUT/interrupt.log"', source)
        self.assertIn('interrupted_snapshot=', source)

    def test_the_undo_apply_wait_accepts_timeshifts_reboot(self):
        # Timeshift 26.11.1's scripted restore ends in a reboot ("System will
        # reboot after files are restored"), so a successful undo kills the
        # helper before its wrapper can record a status file: the undo-apply
        # wait must treat a changed boot_id as success, or the gate burns its
        # whole timeout on a restore that already finished.
        source = read(GATES[0])
        wait = source.index('run_undo_apply_job()')
        self.assertLess(wait, source.index('run_undo_apply_job "undo-apply$C" '))
        self.assertIn('wait_for_reboot "$boot_before" "$DISK_BOOT_TIMEOUT"', source)
        # The probe's version marker is 4 bytes in both versions and dpkg keeps
        # the archive mtime, so identical mtimes make rsync's quick check skip
        # the file and the undo would leave the newer version's marker in place.
        self.assertIn('touch -d "@$((1767225600 + 10#${version##*.} * 86400))"',
                      source)


class BootGateDesignTests(unittest.TestCase):
    """The adaptations the substituted kernel image forces."""

    def test_the_version_comes_from_the_file_grub_loaded(self):
        # A copied vmlinuz reports the source kernel's version, so spaced-boot-good
        # would take a new kernel that works for a failed one.
        source = read(GATES[1])
        script = re.search(r"<<'UNAME'\n(.*?)\nUNAME\n", source, re.DOTALL).group(1)
        with tempfile.NamedTemporaryFile('w') as cmdline:
            cmdline.write('BOOT_IMAGE=/boot/vmlinuz-99999.0-spaced-good root=UUID=abc ro quiet\n')
            cmdline.flush()
            result = subprocess.run(['sh', '-c', script.replace('/proc/cmdline', cmdline.name), 'uname', '-r'],
                                    capture_output=True, text=True, timeout=30)
        self.assertEqual(result.stdout.strip(), '99999.0-spaced-good')

    def test_the_kernel_package_passes_its_version_to_the_hooks(self):
        # dpkg calls a postinst with "configure" as $1, not with the version.
        source = read(GATES[1])
        self.assertIn('version=$version\n', source)
        self.assertIn('run-parts --arg="$version"', source)
        self.assertNotIn('version="$1"', source)

    def test_the_fake_versions_sort_above_the_running_kernel(self):
        source = read(GATES[1])
        good = re.search(r'^GOOD_VERSION=(.+)$', source, re.MULTILINE).group(1)
        broken = re.search(r'^BROKEN_VERSION=(.+)$', source, re.MULTILINE).group(1)
        result = subprocess.run(
            ['bash', '-c', 'printf "%s\\n" 7.3.6+deb14-amd64 "$1" "$2" | sort -V | tail -1',
             'sort', good, broken], capture_output=True, text=True, timeout=30)
        self.assertEqual(result.stdout.strip(), broken)


class GrubMenuParserTests(unittest.TestCase):
    """The parser that tells the top-level entry from the submenu entries (the ids as grub-mkconfig writes them)."""

    CONFIG = """\
menuentry 'Spaced Linux' $menuentry_id_option 'gnulinux-simple-vda1' {
\tload_video
\tlinux\t/boot/vmlinuz-99999.0-spaced-good root=UUID=abc ro quiet
\tinitrd\t/boot/initrd.img-99999.0-spaced-good
}
submenu 'Advanced options for Spaced Linux' $menuentry_id_option 'gnulinux-advanced-vda1' {
\tmenuentry 'Spaced Linux, with Linux 99999.0-spaced-good' $menuentry_id_option 'gnulinux-99999.0-spaced-good-advanced-vda1' {
\t\tlinux\t/boot/vmlinuz-99999.0-spaced-good root=UUID=abc ro quiet
\t}
\tmenuentry 'Spaced Linux, with Linux 99999.0-spaced-good (recovery mode)' $menuentry_id_option 'gnulinux-99999.0-spaced-good-recovery-vda1' {
\t\tlinux\t/boot/vmlinuz-99999.0-spaced-good root=UUID=abc ro recovery
\t}
\tmenuentry 'Spaced Linux, with Linux 7.3.6+deb14-amd64' $menuentry_id_option 'gnulinux-7.3.6+deb14-amd64-advanced-vda1' {
\t\tlinux\t/boot/vmlinuz-7.3.6+deb14-amd64 root=UUID=abc ro quiet
\t}
}
"""

    def parse(self, config):
        with tempfile.NamedTemporaryFile('w', suffix='.cfg', delete=False) as handle:
            handle.write(config)
            path = handle.name
        try:
            program = grub_parser().replace("'/boot/grub/grub.cfg'", repr(path))
            result = subprocess.run(['python3', '-c', program],
                                    capture_output=True, text=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stderr)
            return result.stdout
        finally:
            os.unlink(path)

    def test_the_top_entry_and_the_submenu_entries_are_told_apart(self):
        output = self.parse(self.CONFIG)
        self.assertIn('TOP gnulinux-simple-vda1 99999.0-spaced-good\n', output)
        self.assertIn('SUBMENU gnulinux-advanced-vda1\n', output)
        self.assertIn('ENTRY gnulinux-99999.0-spaced-good-advanced-vda1 '
                      '99999.0-spaced-good\n', output)
        self.assertIn('ENTRY gnulinux-7.3.6+deb14-amd64-advanced-vda1 '
                      '7.3.6+deb14-amd64\n', output)
        # The simple entry is the top one, so it is not repeated as a submenu
        # entry, and the recovery entry keeps its own id.
        self.assertNotIn('ENTRY gnulinux-simple-vda1', output)
        self.assertIn('ENTRY gnulinux-99999.0-spaced-good-recovery-vda1', output)


if __name__ == '__main__':
    unittest.main()