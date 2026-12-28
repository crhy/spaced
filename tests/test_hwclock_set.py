"""Issue #610: setting the clock at startup never waits for the clock's tick."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'overlays/usr/lib/spaced-linux/spaced-hwclock-set'
RULE = ROOT / 'overlays/etc/udev/rules.d/85-hwclock.rules'


class HwclockSet(unittest.TestCase):
    def calls(self, hctosys):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            log = base / 'log'
            fake = base / 'hwclock'
            fake.write_text(f'#!/bin/sh\necho "$@" >> {log}\n')
            fake.chmod(0o755)
            rtc = base / 'sys/class/rtc/rtc0'
            rtc.mkdir(parents=True)
            if hctosys is not None:
                (rtc / 'hctosys').write_text(f'{hctosys}\n')
            env = dict(os.environ, SPACED_HWCLOCK=str(fake), SPACED_SYS_DIR=str(base / 'sys'))
            # Keep the common boot path independent of an external file reader.
            reader = base / 'cat'
            reader.write_text('#!/bin/sh\nexit 1\n')
            reader.chmod(0o755)
            env['PATH'] = str(base) + os.pathsep + env['PATH']
            subprocess.run([str(SCRIPT), '/dev/rtc0'], env=env, check=True)
            return log.read_text().split('\n')[:-1]

    def test_the_clock_is_not_read_again_when_the_kernel_has_done_it(self):
        self.assertEqual(self.calls(1), ['--rtc=/dev/rtc0 --systz'])

    def test_the_clock_is_read_when_the_kernel_has_not(self):
        for state in (0, None, '', 'unknown'):
            with self.subTest(state=state):
                self.assertEqual(self.calls(state),
                                 ['--rtc=/dev/rtc0 --systz', '--rtc=/dev/rtc0 --hctosys'])

    def test_only_device_addition_can_set_the_clock(self):
        rules = [line for line in RULE.read_text().splitlines()
                 if line.strip() and not line.startswith("#")]
        self.assertEqual(len(rules), 1)
        self.assertTrue(rules[0].startswith('ACTION=="add", KERNEL=="rtc0",'))

    def test_the_rule_replaces_the_one_from_initscripts(self):
        self.assertIn('/usr/lib/spaced-linux/spaced-hwclock-set $root/$name', RULE.read_text())


if __name__ == '__main__':
    unittest.main()
