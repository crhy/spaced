"""Static checks for the tryout VirtualBox disk image build script.

These cases never start QEMU: every invocation below exits during argument
handling, so no VM, network, root, display or hardware is needed. The text
checks pin the parts of the build that the release depends on: the sysvinit
first-boot script (no systemd anywhere), the demo account password reset and
the machine identity / ssh host key reset that every downloaded copy must
redo on its first boot.
"""
from pathlib import Path
import re
import shutil
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'scripts/vm/build-tryout-vdi.sh'


class TryoutVdiScriptTests(unittest.TestCase):
    def run_script(self, *args):
        return subprocess.run(['bash', str(SCRIPT), *args], text=True,
                              capture_output=True, timeout=30)

    def test_script_exists_and_parses(self):
        self.assertTrue(SCRIPT.is_file(), f'missing {SCRIPT}')
        result = subprocess.run(['bash', '-n', str(SCRIPT)], text=True,
                                capture_output=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_usage_without_arguments(self):
        result = self.run_script()
        self.assertEqual(result.returncode, 2)
        self.assertIn('Usage: build-tryout-vdi.sh ISO', result.stdout + result.stderr)

    def test_missing_iso_is_rejected_without_booting(self):
        result = self.run_script('does-not-exist.iso')
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn('ISO not found', result.stdout + result.stderr)
        self.assertNotIn('QEMU PID', result.stdout)

    def test_shellcheck_is_clean(self):
        shellcheck = shutil.which('shellcheck')
        if shellcheck is None:
            self.skipTest('shellcheck is not installed')
        # The scripts are kept clean against shellcheck 0.10+; older releases
        # (for example 0.9 on CI runners) report differently.
        version = subprocess.run([shellcheck, '--version'], text=True,
                                 capture_output=True, timeout=30).stdout
        found = re.search(r'version: (\d+)\.(\d+)', version)
        if not found or (int(found[1]), int(found[2])) < (0, 10):
            self.skipTest('shellcheck 0.10 or newer is required')
        result = subprocess.run([shellcheck, str(SCRIPT)], text=True,
                                 capture_output=True, timeout=120)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_headless_vm_stopped_by_recorded_pid(self):
        text = SCRIPT.read_text(encoding='utf-8')
        self.assertNotIn('pkill -f', text)
        self.assertNotIn('-display gtk', text)
        self.assertIn('-display none', text)
        self.assertIn('trap cleanup EXIT', text)
        self.assertIn('QEMU_PID=$!', text)

    def test_no_systemd_anywhere(self):
        # The image is sysvinit-only; not even a comment may name systemd,
        # because the first-boot script is embedded in this file.
        text = SCRIPT.read_text(encoding='utf-8')
        self.assertNotIn('systemctl', text)
        self.assertNotIn('systemd', text)
        self.assertIn('sysvinit', text)

    def test_demo_password_change_is_forced(self):
        text = SCRIPT.read_text(encoding='utf-8')
        self.assertIn('chage -d 0 "$demo"', text)

    def test_machine_id_and_ssh_host_keys_are_reset(self):
        text = SCRIPT.read_text(encoding='utf-8')
        # The build empties both machine-id files ...
        self.assertIn(': > /mnt/tryout/etc/machine-id', text)
        self.assertIn(': > /mnt/tryout/var/lib/dbus/machine-id', text)
        # ... drops the ssh host keys the openssh-server reinstall created ...
        self.assertIn('rm -f /mnt/tryout/etc/ssh/ssh_host_*', text)
        # ... and the embedded first-boot script regenerates both and the
        # host keys on the first boot of every downloaded copy.
        self.assertIn('### BEGIN INIT INFO', text)
        self.assertIn('ssh-keygen -q -A', text)
        self.assertIn("printf '%s' \"$id\" >/etc/machine-id", text)
        self.assertIn("printf '%s' \"$id\" >/var/lib/dbus/machine-id", text)
        # The first-boot script removes itself so it never runs twice.
        self.assertIn('rm -f /etc/init.d/spaced-tryout-first-boot', text)
        self.assertIn('rm -f /etc/rc?.d/*spaced-tryout-first-boot', text)

    def test_disk_image_is_compacted_before_conversion(self):
        text = SCRIPT.read_text(encoding='utf-8')
        # detect-zeroes=unmap makes the zero-fill unmap its clusters ...
        self.assertIn('detect-zeroes=unmap', text)
        # ... and the zero-fill itself runs before the conversion.
        self.assertIn('tryout-zero-fill', text)
        self.assertIn('qemu-img convert -f qcow2 -O vdi', text)
        self.assertLess(text.index('tryout-zero-fill'),
                        text.index('qemu-img convert -f qcow2 -O vdi'))
        # An oversized .xz is split for the 2 GiB release-asset limit.
        self.assertIn('split -b 1900M', text)


if __name__ == '__main__':
    unittest.main()