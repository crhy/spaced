"""The driver installer repairs NVIDIA's idle power-off on Linux 7.3 (#598).

The real functions of spaced-nvidia-helper and the real patch run with a stub
dkms. The driver source is rebuilt from the lines the patch expects."""
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

from test_nvidia_module_names import HELPER, function

PATCH = HELPER.parents[2] / 'share/spaced-linux/nvidia/rtd3-linux-7.3.patch'


def original_sources():
    files, name = {}, None
    for line in PATCH.read_text().splitlines():
        if line.startswith('--- a/'):
            name = line[6:]
            files[name] = []
        elif line.startswith('@@'):
            start = int(re.match(r'@@ -(\d+)', line).group(1))
            files[name] += [''] * (start - 1 - len(files[name]))
        elif name and not line.startswith('+'):
            files[name].append(line[1:])
    return {name: '\n'.join(lines) + '\n' for name, lines in files.items()}


class RuntimeD3Tests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def install(self, version='620.70.10', kernel='7.3.11+deb14-amd64', dkms='true', change=None):
        self.source = self.root / f'src/nvidia-{version}'
        self.before = original_sources()
        if change:
            self.before = {name: change(text) for name, text in self.before.items()}
        for name, text in self.before.items():
            path = self.source / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        body = ''.join(map(function, ('fix_runtime_d3', 'rebuild_driver')))
        body = body.replace('/usr/src/', f'{self.root}/src/').replace(
            '/usr/share/spaced-linux/nvidia/', f'{PATCH.parent}/')
        return subprocess.run(['bash', '-c', f'''set -Eeuo pipefail
KERNEL={kernel}
status() {{ :; }}
warning() {{ echo "WARNING $*"; }}
dkms() {{ echo "dkms $*"; {dkms}; }}
{body}
fix_runtime_d3; echo finished'''], text=True, capture_output=True, timeout=30)

    def text(self, name='kernel-open/nvidia/nv-pci.c'):
        return (self.source / name).read_text()

    def assertUntouched(self):
        for name, text in self.before.items():
            self.assertEqual(self.text(name), text)

    def test_the_fix_is_applied_and_built(self):
        result = self.install()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('scoped_with_init_fs()', self.text())
        self.assertIn('userspace_init_fs', self.text('kernel-open/nvidia/nvidia.Kbuild'))
        self.assertEqual(result.stdout.splitlines(), [
            'dkms build nvidia/620.70.10 -k 7.3.11+deb14-amd64 --force',
            'dkms install nvidia/620.70.10 -k 7.3.11+deb14-amd64 --force', 'finished'])

    def test_a_driver_that_has_the_fix_is_left_alone(self):
        for arguments in ({'version': '620.85.02'},
                          {'change': lambda text: text + '/* userspace_init_fs */\n'}):
            result = self.install(**arguments)
            self.assertEqual(result.stdout, 'finished\n', result.stderr)
            self.assertUntouched()

    def test_a_failed_build_restores_the_driver_and_says_so(self):
        result = self.install(dkms='! grep -q userspace_init_fs "$source/kernel-open/nvidia/nv-pci.c"')
        self.assertIn('WARNING', result.stdout)
        self.assertIn('finished', result.stdout, 'the installation must go on')
        self.assertIn('dkms install', result.stdout, 'the original driver was not built again')
        self.assertUntouched()

    def test_a_version_the_fix_does_not_fit_is_reported(self):
        other = {'change': lambda text: text.replace('filp_open', 'other_open').replace('dma_iova', 'x')}
        result = self.install(**other)
        self.assertIn('WARNING', result.stdout)
        self.assertNotIn('dkms', result.stdout)
        self.assertUntouched()
        # Older kernels do not have the problem: nothing to report.
        self.assertEqual(self.install(kernel='7.2.9-amd64', **other).stdout, 'finished\n')

    def test_the_installer_runs_it_before_it_verifies_the_modules(self):
        steps = function('install_system')
        self.assertRegex(steps, r'install_driver_packages\n\s+fix_runtime_d3\n\s+verify_modules_on_disk')


if __name__ == '__main__':
    unittest.main()
