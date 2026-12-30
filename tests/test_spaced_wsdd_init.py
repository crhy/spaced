"""#424: the boot-time start and the NetworkManager dispatcher must not
race into two wsdd daemons.

The rc runlevel link (S07spaced-wsdd) and the dispatcher both call
`spaced-wsdd start` from the same DHCP event.  The shipped init script
resets PATH and hardcodes the daemon path, so each case runs a copy with
those two lines redirected at a fake bin directory; the locking, the
running check and the 8>&- hand-off are the shipped logic unchanged.
The fake start-stop-daemon spawns a real `sleep` as the daemon, writes
the pidfile like ssd --make-pidfile does, and records whether it
inherited the lock descriptor -- a backgrounded daemon must never hold
it (AGENTS.md).
"""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
INIT = ROOT / 'overlays/etc/init.d/spaced-wsdd'
PATH_LINE = 'PATH=/sbin:/usr/sbin:/bin:/usr/bin'
DAEMON_LINE = 'DAEMON=/usr/lib/spaced-linux/wsdd2'

FAKE_SSD = """#!/bin/sh
printf 'ssd %s\\n' "$*" >> "$SPACED_WSDD_TEST_CALLS"
pidfile=
prev=
for arg in "$@"; do
    if [ "$prev" = --pidfile ]; then
        pidfile=$arg
    fi
    prev=$arg
done
case "$1" in
    --start)
        if [ -e /proc/self/fd/8 ]; then
            printf 'fd8 leaked\\n' >> "$SPACED_WSDD_TEST_CALLS"
        else
            printf 'fd8 closed\\n' >> "$SPACED_WSDD_TEST_CALLS"
        fi
        sleep 300 >/dev/null 2>&1 &
        daemon=$!
        printf '%s\\n' "$daemon" >> "$SPACED_WSDD_TEST_SLEEPERS"
        printf '%s\\n' "$daemon" > "$pidfile"
        ;;
    --stop)
        if [ -n "$pidfile" ] && [ -s "$pidfile" ]; then
            kill "$(cat "$pidfile")" 2>/dev/null
        fi
        ;;
    --status)
        if [ -n "$pidfile" ] && [ -s "$pidfile" ] &&
           kill -0 "$(cat "$pidfile")" 2>/dev/null; then
            exit 0
        fi
        exit 1
        ;;
esac
exit 0
"""

FAKE_PGREP = """#!/bin/sh
printf 'pgrep %s\\n' "$*" >> "$SPACED_WSDD_TEST_CALLS"
if [ -f "$SPACED_WSDD_TEST_PGREP_HIT" ]; then
    exit 0
fi
exit 1
"""

FAKE_TESTPARM = """#!/bin/sh
printf 'WORKGROUP\\n'
"""

# wsdd2 serving on TCP 3702, unless the test says it is not (#650).
FAKE_SS = """#!/bin/sh
printf 'ss %s\\n' "$*" >> "$SPACED_WSDD_TEST_CALLS"
[ -f "$SPACED_WSDD_TEST_NOT_SERVING" ] && exit 0
printf 'LISTEN 0 5 0.0.0.0:3702 0.0.0.0:*\\n'
"""

FAKE_LOGGER = """#!/bin/sh
printf 'logger %s\\n' "$*" >> "$SPACED_WSDD_TEST_CALLS"
"""

# No test process holds this pid, so kill -0 reports it dead.
STALE_PID = 999999


class SpacedWsddInitTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.calls = self.base / 'calls'
        self.sleepers = self.base / 'sleepers'
        self.sleepers.write_text('')
        self.pgrephit = self.base / 'pgrep-hit'
        self.pidfile = self.base / 'spaced-wsdd.pid'
        self.lock = self.base / 'lock' / 'spaced-wsdd.lock'
        self.procs = []

        bindir = self.base / 'bin'
        bindir.mkdir()
        for name, body in (('start-stop-daemon', FAKE_SSD), ('pgrep', FAKE_PGREP),
                           ('testparm', FAKE_TESTPARM), ('ss', FAKE_SS), ('logger', FAKE_LOGGER),
                           ('sleep', '#!/bin/sh\nexec /bin/sleep 0.01\n')):
            script = bindir / name
            script.write_text(body, encoding='utf-8')
            script.chmod(0o755)
        daemon = bindir / 'wsdd2'
        daemon.write_text('#!/bin/sh\nexit 0\n', encoding='utf-8')
        daemon.chmod(0o755)
        self.not_serving = self.base / 'not-serving'
        text = INIT.read_text(encoding='utf-8')
        self.assertIn(PATH_LINE, text, 'the init script no longer sets the expected PATH')
        self.assertIn(DAEMON_LINE, text, 'the init script no longer sets the expected DAEMON')
        self.script = self.base / 'spaced-wsdd'
        self.script.write_text(
            text.replace(PATH_LINE, f'PATH={bindir}:/sbin:/usr/sbin:/bin:/usr/bin')
                .replace(DAEMON_LINE, f'DAEMON={daemon}'),
            encoding='utf-8')
        self.script.chmod(0o755)
        self.daemon_path = str(daemon)

        self.env = os.environ | {
            'SPACED_WSDD_TEST_CALLS': str(self.calls),
            'SPACED_WSDD_TEST_SLEEPERS': str(self.sleepers),
            'SPACED_WSDD_TEST_PGREP_HIT': str(self.pgrephit),
            'SPACED_WSDD_PIDFILE': str(self.pidfile),
            'SPACED_WSDD_LOCK': str(self.lock),
            'SPACED_WSDD_TEST_NOT_SERVING': str(self.not_serving),
        }

    def tearDown(self):
        for pid in self.sleepers.read_text().split():
            try:
                os.kill(int(pid), 9)
            except (ProcessLookupError, ValueError):
                pass
        for proc in self.procs:
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()

    def run_init(self, *args, timeout=30):
        return subprocess.run([str(self.script), *args], env=self.env,
                              text=True, capture_output=True, timeout=timeout)

    def call_lines(self):
        return self.calls.read_text().splitlines() if self.calls.exists() else []

    def start_calls(self):
        return [line for line in self.call_lines() if line.startswith('ssd --start')]

    def sleeper_pids(self):
        return self.sleepers.read_text().split()

    def with_live_pidfile(self):
        proc = subprocess.Popen(['sleep', '300'])
        self.procs.append(proc)
        with self.sleepers.open('a') as handle:
            handle.write(f'{proc.pid}\n')
        self.pidfile.write_text(f'{proc.pid}\n')
        return proc

    def test_two_concurrent_starts_end_with_one_daemon(self):
        # The rc start and the dispatcher's recovery fire from the same DHCP
        # event; the lock serialises them and the loser sees a running daemon.
        first = subprocess.Popen([str(self.script), 'start'], env=self.env,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        second = subprocess.Popen([str(self.script), 'start'], env=self.env,
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.assertEqual(first.wait(timeout=40), 0)
        self.assertEqual(second.wait(timeout=40), 0)
        self.assertEqual(len(self.start_calls()), 1)
        self.assertEqual(len(self.sleeper_pids()), 1)
        self.assertIn('fd8 closed', self.call_lines())
        self.assertTrue(self.pidfile.exists())

    def test_start_skips_when_the_pidfile_is_live(self):
        self.with_live_pidfile()
        result = self.run_init('start')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.start_calls(), [])
        self.assertEqual([line for line in self.call_lines()
                          if line.startswith('pgrep')], [])

    def test_start_skips_when_the_pidfile_is_stale_but_the_daemon_runs(self):
        self.pidfile.write_text(f'{STALE_PID}\n')
        self.pgrephit.touch()
        result = self.run_init('start')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.start_calls(), [])
        self.assertIn('pgrep -x wsdd2', self.call_lines())

    def test_start_launches_the_daemon_without_holding_the_lock(self):
        result = self.run_init('start')
        self.assertEqual(result.returncode, 0, result.stderr)
        starts = self.start_calls()
        self.assertEqual(len(starts), 1)
        self.assertIn(f'--exec {self.daemon_path} -- -w -G WORKGROUP', starts[0])
        self.assertIn('fd8 closed', self.call_lines())
        self.assertEqual(len(self.sleeper_pids()), 1)
        self.assertEqual(self.pidfile.read_text().strip(), self.sleeper_pids()[0])

    def test_wsdd2_keeps_workgroup_and_unprivileged_wsd_only(self):
        self.assertEqual(self.run_init('start').returncode, 0)
        self.assertEqual(self.run_init('start').returncode, 0)
        start, = self.start_calls()
        self.assertIn(f'--chuid nobody:nogroup --exec {self.daemon_path} -- -w -G WORKGROUP', start)
        self.assertIn('fd8 closed', self.call_lines())
        self.assertNotIn('python3', '\n'.join(self.call_lines()))
        self.assertEqual(self.run_init('status').returncode, 0)
        self.assertEqual(self.run_init('stop').returncode, 0)

    def test_a_start_that_is_not_serving_fails_loudly(self):
        # #650: no Python fallback; a wsdd2 that does not listen on TCP 3702
        # is a failed start in the log, never a quiet success.
        self.not_serving.touch()
        result = self.run_init('start')
        self.assertNotEqual(result.returncode, 0)
        self.assertTrue(any(line.startswith('logger ') and 'not serving' in line
                            for line in self.call_lines()))
        self.assertTrue(any(line.startswith("ss -Hltn sport = :3702") for line in self.call_lines()))

    def test_the_lock_directory_is_created_when_missing(self):
        result = self.run_init('start')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(self.lock.exists())
        self.assertEqual(len(self.start_calls()), 1)

    def test_stop_stops_the_daemon_and_clears_the_pidfile(self):
        self.with_live_pidfile()
        result = self.run_init('stop')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(any(line.startswith('ssd --stop') for line in self.call_lines()))
        self.assertFalse(self.pidfile.exists())

    def test_status_reports_the_pidfile_state(self):
        self.with_live_pidfile()
        running = self.run_init('status')
        self.assertEqual(running.returncode, 0, running.stderr)
        self.assertIn('running', running.stdout)
        self.pidfile.write_text(f'{STALE_PID}\n')
        stopped = self.run_init('status')
        self.assertEqual(stopped.returncode, 3)
        self.assertIn('not running', stopped.stdout)


if __name__ == '__main__':
    unittest.main()