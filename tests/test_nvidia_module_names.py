"""crhy/spaced#507: Devuan's own driver (GTX 10-series, 550.163.01) names its
modules nvidia-current*.ko and redirects the usual names with modprobe rules.
The installer took both for a broken driver and always rolled back.

The real functions of spaced-nvidia-helper run with stub tools. RULES is
/etc/nvidia/current/nvidia-modprobe.conf from nvidia-kernel-support 550.163.01-7,
as `modprobe --showconfig` prints it.
"""
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

HELPER = Path(__file__).resolve().parents[1] / 'overlays/usr/lib/spaced-linux/spaced-nvidia-helper'
PLAIN = ('nvidia', 'nvidia-modeset', 'nvidia-uvm', 'nvidia-drm')
DEVUAN = ('nvidia-current', 'nvidia-current-modeset', 'nvidia-current-uvm', 'nvidia-current-drm')
RULES = '''blacklist nouveau
install nvidia modprobe -i nvidia-current $CMDLINE_OPTS
install nvidia_modeset modprobe nvidia ; modprobe -i nvidia-current-modeset $CMDLINE_OPTS
install nvidia_drm modprobe nvidia-modeset ; modprobe -i nvidia-current-drm $CMDLINE_OPTS
install nvidia_uvm modprobe nvidia ; modprobe -i nvidia-current-uvm $CMDLINE_OPTS
install nvidia_peermem modprobe nvidia ; modprobe -i nvidia-current-peermem $CMDLINE_OPTS
'''
STUBS = '''set -Eeuo pipefail
status() { :; }
fatal() { printf 'FATAL %s %s\\n' "$1" "$2"; exit "$1"; }
modinfo() { grep -qx "$(printf '%s' "${@: -1}" | tr _ -)" "$RUN_DIR/built"; }
modprobe() { if [ "$1" = --showconfig ]; then cat "$RUN_DIR/rules"; fi; }
dkms() { :; }
update-initramfs() { :; }
lsinitramfs() { sed 's#.*#usr/lib/modules/7/updates/dkms/&.ko.xz#' "$RUN_DIR/built"; }
KERNEL=7
'''


def function(name):
    match = re.search(rf'^{name}\(\) \{{\n.*?^\}}\n', HELPER.read_text(encoding='utf-8'), re.M | re.S)
    assert match, f'{name} is missing from spaced-nvidia-helper'
    return match.group(0)


class ModuleNameTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.run_dir = Path(temp.name)

    def run_check(self, check, built=PLAIN, rules='blacklist nouveau\n'):
        (self.run_dir / 'built').write_text('\n'.join(built) + '\n')
        (self.run_dir / 'rules').write_text(rules)
        (self.run_dir / 'initrd.img-7').write_text('x')
        body = ''.join(map(function, ('nvidia_module_names', check))).replace(
            '/boot/', f'{self.run_dir}/').replace('/etc/', f'{self.run_dir}/etc/')
        return subprocess.run(['bash', '-c', f'RUN_DIR={self.run_dir}\n{STUBS}{body}\n{check}'],
                              text=True, capture_output=True, timeout=30)

    def test_both_namings_pass_every_check(self):
        for built, rules in ((PLAIN, 'blacklist nouveau\n'), (DEVUAN, RULES)):
            for check in ('verify_modules_on_disk', 'verify_modprobe_policy', 'verify_initramfs'):
                result = self.run_check(check, built, rules)
                self.assertEqual(result.returncode, 0, f'{built[0]}: {check}: {result.stdout}{result.stderr}')

    def test_a_missing_module_still_fails(self):
        for built in (PLAIN, DEVUAN):
            for missing in built:
                left = [name for name in built if name != missing]
                self.assertEqual(self.run_check('verify_modules_on_disk', left).returncode, 40, missing)
                self.assertEqual(self.run_check('verify_initramfs', left).returncode, 44, missing)

    def test_a_real_block_still_fails(self):
        for line in ('blacklist nvidia', 'install nvidia /bin/false', 'install nvidia_drm /usr/bin/true',
                     'install nvidia-uvm false', 'blacklist nvidia_current'):
            result = self.run_check('verify_modprobe_policy', DEVUAN, RULES + line + '\n')
            self.assertEqual(result.returncode, 42, line)

    def test_early_startup_lists_the_modules_that_exist(self):
        for built in (PLAIN, DEVUAN):
            (self.run_dir / 'etc/modprobe.d').mkdir(parents=True, exist_ok=True)
            for _ in range(2):
                result = self.run_check('write_nvidia_policy', built)
                self.assertEqual(result.returncode, 0, result.stderr)
            listed = [line for line in (self.run_dir / 'etc/initramfs-tools/modules').read_text().splitlines()
                      if not line.startswith('#')]
            self.assertEqual(listed, list(built))
        policy = (self.run_dir / 'etc/modprobe.d/zz-spaced-nvidia.conf').read_text()
        self.assertIn('options nvidia_drm modeset=1\n', policy)
        self.assertIn('options nvidia_current_drm modeset=1\n', policy)


if __name__ == '__main__':
    unittest.main()
