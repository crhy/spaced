"""Exercise the supervisor with six immediate failures and no real desktop."""
from pathlib import Path
import subprocess
import unittest

MONITOR = Path(__file__).resolve().parents[1] / 'overlays/usr/local/bin/spaced-theme-monitor'


class ThemeRestarts(unittest.TestCase):
    def run_loop(self, jump=False):
        source = MONITOR.read_text()
        supervisor = source[source.index('supervise() {'):source.index('# Singleton guard. A child')]
        script = supervisor + r'''
setsid() { echo "launch $*"; return 1; }
logger() { :; }
date() { echo clock >&2; echo 12345; }
count=0
sleep() {
    echo "delay $1"
    (( ++count < 6 )) || exit 0
}
supervise
'''
        if jump:
            script = script.replace("< /proc/uptime", '<<< "$((1000 + (count == 5 ? 601 : 0))).25 0"')
        return subprocess.run(['bash', '-uc', script], capture_output=True, text=True,
                              check=True, timeout=5)

    def test_restart_flag_is_passed_only_once(self):
        launches = [line for line in self.run_loop().stdout.splitlines()
                    if line.startswith('launch ')]
        self.assertEqual([line.split().count('SPACED_THEME_MONITOR_RESTART=1')
                          for line in launches], [0, 1, 1, 1, 1, 1])

    def test_backoff_without_external_clock_reads(self):
        result = self.run_loop()
        delays = [int(line.split()[1]) for line in result.stdout.splitlines()
                  if line.startswith('delay ')]
        self.assertEqual(delays, [2, 2, 2, 2, 30, 30])
        self.assertNotIn('clock', result.stderr)

    def test_failures_expire_after_ten_minutes(self):
        result = self.run_loop(jump=True)
        delays = [line for line in result.stdout.splitlines() if line.startswith('delay ')]
        self.assertEqual(delays[-2:], ['delay 30', 'delay 2'])
