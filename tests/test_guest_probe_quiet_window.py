"""The idle benchmark window must be quiet: no observer forks inside it.

guest-probe.sh polls /proc every second to find settle_time_s, but once the
idle window opens it must stop forking: every process it runs there is counted
as the guest's own context switches and interrupts (issue #424). These cases
run the probe's --selftest with a fakebin dir first on PATH holding wrappers
for `sleep` and `awk` that log every call, then assert the window holds
exactly one `sleep <IDLE>` and no other sleep/awk call between its start and
its end. They never start QEMU and never boot another operating system.
"""
from pathlib import Path
import os
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
PROBE = ROOT / 'scripts/vm/bench' / 'guest-probe.sh'

# A raw template so the printf `\n` and the bash `$'\n'` reach the file as the
# two characters they are. Newlines in an awk program are folded to spaces so
# one logged call stays one line; ${EPOCHREALTIME} is a bash builtin, so the
# wrapper itself adds no extra process beyond the exec below.
WRAPPER_TEMPLATE = r'''#!/bin/bash
printf '%s %s %s\n' '@NAME@' "${*//$'\n'/ }" "${EPOCHREALTIME}" >> '@LOG@'
exec '@REAL@' "$@"
'''


def parse_entries(log_path):
    entries = []
    if not log_path.is_file():
        return entries
    for line in log_path.read_text(encoding='utf-8').splitlines():
        parts = line.split(' ')
        if len(parts) < 2:
            continue
        try:
            stamp = float(parts[-1])
        except ValueError:
            continue
        entries.append((parts[0], ' '.join(parts[1:-1]), stamp))
    return entries


class GuestProbeQuietWindowTests(unittest.TestCase):
    def run_selftest_with_fakebin(self, idle):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            fakebin = tmp / 'fakebin'
            fakebin.mkdir()
            log = tmp / 'calls.log'
            original_path = os.environ.get('PATH', '/usr/bin:/bin')
            for name in ('sleep', 'awk'):
                real = shutil.which(name, path=original_path)
                self.assertIsNotNone(real, f'{name} is not on PATH')
                wrapper = fakebin / name
                wrapper.write_text(
                    WRAPPER_TEMPLATE
                    .replace('@NAME@', name)
                    .replace('@LOG@', str(log))
                    .replace('@REAL@', real),
                    encoding='utf-8')
                wrapper.chmod(0o755)
            env = {'PATH': f'{fakebin}:{original_path}'}
            result = subprocess.run(
                ['bash', str(PROBE), '--selftest', '--idle', str(idle)],
                text=True, capture_output=True, timeout=120, env=env)
            return result, parse_entries(log)

    def test_idle_window_has_one_sleep_and_no_observer_forks(self):
        idle = 3
        result, entries = self.run_selftest_with_fakebin(idle)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        # The window must actually have been measured, or "nothing forked
        # inside it" would be true of a probe that never opened one.
        self.assertIn('INFO: idle_window_seconds=', result.stdout,
                      'the idle window was not measured')
        sleeps = [(args, stamp) for (name, args, stamp) in entries
                  if name == 'sleep']
        self.assertEqual(len(sleeps), 1,
                         f'exactly one sleep call is expected, got {sleeps}')
        self.assertEqual(sleeps[0][0], str(idle),
                         f'the window sleep must be `sleep {idle}`, '
                         f'got `sleep {sleeps[0][0]}`')
        start = sleeps[0][1]
        # Nothing may be invoked while that sleep runs. Its end is `idle`
        # seconds after its start; the small margin keeps the end readings
        # (which land just after the sleep returns) out of the range.
        window_end = start + idle - 0.05
        inside = [(name, args, stamp) for (name, args, stamp) in entries
                  if name in ('sleep', 'awk') and start < stamp < window_end]
        self.assertEqual(inside, [],
                         f'the probe forked inside its own idle window: {inside}')


if __name__ == '__main__':
    unittest.main()