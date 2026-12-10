"""Offline checks for the #449 installed-system VM gates.

Nothing here starts QEMU, needs a release image, a network, root or a display:
the scripts are syntax-checked, their argument handling is exercised with a
placeholder ISO, and the host-side helpers they ship (the probe package
builder, the flat APT repository and the GRUB menu parser) run against
throwaway directories. The two regression checks below lock in the two bugs
an earlier attempt of these gates had: a package list captured before the
probe package was installed (which can never diff clean after an undo), and a
restore-point log line the shipped helper never prints.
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


class UndoGateRegressionTests(unittest.TestCase):
    """The two ordering bugs an earlier attempt of the undo gate had."""

    def test_the_package_list_is_captured_after_the_probe_install(self):
        # The restore point the update takes covers the system as it is when
        # the helper runs; the comparison list must be that state, not the
        # pre-probe state (which lacks the probe package itself).
        source = read(GATES[0])
        serve = source.index('run_guest_job serve')
        capture = source.index('packages_list > "$OUT/packages-before.txt"')
        update = source.index('run_guest_job update')
        self.assertLess(serve, capture)
        self.assertLess(capture, update)

    def test_the_restore_point_line_is_the_one_the_helper_prints(self):
        source = read(GATES[0])
        # overlays/usr/lib/spaced-linux/spaced-update-helper logs exactly
        # 'A restore point was taken before the update.' on success.
        self.assertIn('A restore point was taken before the update.', source)
        self.assertIn('grep -qF "$RESTORE_POINT_LINE"', source)
        self.assertNotIn('Restore point created', source)


class BootGateDesignTests(unittest.TestCase):
    """The adaptations the substituted kernel image forces."""

    def test_the_one_shot_boot_is_armed_with_the_uname_version(self):
        # A copied vmlinuz reports the source kernel's version via 'uname -r',
        # so the hook is armed with that version or spaced-boot-good would take
        # its notice branch on a boot that actually worked.
        source = read(GATES[1])
        self.assertIn('/etc/kernel/postinst.d/zz-spaced-boot-once', source)
        self.assertIn("RUNNING=$(guest_ssh 'uname -r'", source)
        self.assertIn("\"$HOOK '$RUNNING'\"", source)

    def test_the_saved_default_uses_the_parent_child_id_form(self):
        # GRUB resolves saved_entry against top-level ids only; a submenu
        # entry needs the "parent>child" form (grub-reboot/grub-set-default
        # usage and 10_linux's own warning both say so).
        source = read(GATES[1])
        self.assertRegex(source, r'AIM="\$\{SUBMENU_ID\}>\$\{GOOD_ID\}"')
        self.assertIn("grub-set-default '$AIM'", source)
        parser = grub_parser()
        self.assertIn("'SUBMENU %s'", parser)
        self.assertIn("'TOP %s %s'", parser)

    def test_the_fake_versions_sort_above_the_running_kernel(self):
        source = read(GATES[1])
        good = re.search(r'^GOOD_VERSION=(.+)$', source, re.MULTILINE).group(1)
        broken = re.search(r'^BROKEN_VERSION=(.+)$', source, re.MULTILINE).group(1)
        result = subprocess.run(
            ['bash', '-c', 'printf "%s\\n" 7.3.6+deb14-amd64 "$1" "$2" | sort -V | tail -1',
             'sort', good, broken], capture_output=True, text=True, timeout=30)
        self.assertEqual(result.stdout.strip(), broken)


class GrubMenuParserTests(unittest.TestCase):
    """The parser that tells the top-level entry from the submenu entries."""

    CONFIG = """\
menuentry 'Spaced Linux' --id 'gnulinux-simple-vda1' {
\tload_video
\tlinux\t/boot/vmlinuz-99999.0-spaced-good root=UUID=abc ro quiet
\tinitrd\t/boot/initrd.img-99999.0-spaced-good
}
submenu 'Advanced options for Spaced Linux' --id 'gnulinux-advanced-vda1' {
\tmenuentry 'Spaced Linux, with Linux 99999.0-spaced-good' --id 'gnulinux-99999.0-spaced-good-advanced-vda1' {
\t\tlinux\t/boot/vmlinuz-99999.0-spaced-good root=UUID=abc ro quiet
\t}
\tmenuentry 'Spaced Linux, with Linux 99999.0-spaced-good (recovery mode)' --id 'gnulinux-99999.0-spaced-good-recovery-vda1' {
\t\tlinux\t/boot/vmlinuz-99999.0-spaced-good root=UUID=abc ro recovery
\t}
\tmenuentry 'Spaced Linux, with Linux 7.3.6+deb14-amd64' --id 'gnulinux-7.3.6+deb14-amd64-advanced-vda1' {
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