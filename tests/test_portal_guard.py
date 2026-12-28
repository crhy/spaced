"""dp01: the session must notice and repair a lost document portal mount."""
import os
from pathlib import Path
import subprocess
import tempfile
import time
import unittest

REPO = Path(__file__).resolve().parents[1]
GUARD = REPO / 'overlays/usr/lib/spaced-linux/spaced-portal-guard'
XSESSION = REPO / 'overlays/etc/X11/Xsession.d/80spaced-portal-guard'

FAKE_PKILL = """#!/bin/sh
printf 'pkill %s\\n' "$*" >> "$SPACED_TEST_CALLS"
"""

FAKE_FUSERMOUNT3 = """#!/bin/sh
printf 'fusermount3 %s\\n' "$*" >> "$SPACED_TEST_CALLS"
"""

FAKE_PORTAL = """#!/bin/sh
printf 'portal\\n' >> "$SPACED_TEST_CALLS"
mkdir -p "$SPACED_TEST_DOC"
printf 'portal %s fuse.portal rw 0 0\\n' "$SPACED_TEST_DOC" >> "$SPACED_MOUNTS"
"""


class PortalGuardTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.base = Path(self.temp.name)
        self.rt = self.base / 'run'
        self.doc = self.rt / 'doc'
        self.mounts = self.base / 'mounts'
        self.mounts.write_text('')
        self.calls = self.base / 'calls'
        self.cache = self.base / 'cache'
        bindir = self.base / 'bin'
        bindir.mkdir()
        for name, body in (('pkill', FAKE_PKILL), ('fusermount3', FAKE_FUSERMOUNT3),
                           ('fusermount', FAKE_FUSERMOUNT3.replace('fusermount3', 'fusermount'))):
            script = bindir / name
            script.write_text(body)
            script.chmod(0o755)
        self.portal = bindir / 'fake-portal'
        self.portal.write_text(FAKE_PORTAL)
        self.portal.chmod(0o755)
        env = {
            'PATH': f'{bindir}:' + os.environ['PATH'],
            'HOME': str(self.base),
            'XDG_RUNTIME_DIR': str(self.rt),
            'XDG_CACHE_HOME': str(self.cache),
            'SPACED_MOUNTS': str(self.mounts),
            'SPACED_PORTAL_BINARY': str(self.portal),
            'SPACED_TEST_CALLS': str(self.calls),
            'SPACED_TEST_DOC': str(self.doc),
            'SPACED_GUARD_INTERVAL': '0.2',
        }
        self.env = {k: v for k, v in env.items() if v is not None}
        self.rt.mkdir()

    def tearDown(self):
        self.temp.cleanup()

    def calls_text(self):
        return self.calls.read_text() if self.calls.exists() else ''

    def log_text(self):
        log = self.cache / 'spaced/portal-guard.log'
        return log.read_text() if log.exists() else ''

    def run_repair(self):
        return subprocess.run(['sh', str(GUARD), '--repair'], env=self.env,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def healthy_mounts(self):
        self.doc.mkdir()
        self.mounts.write_text(f'portal {self.doc} fuse.portal rw 0 0\n')

    def test_healthy_mount_needs_no_action(self):
        self.healthy_mounts()
        self.assertEqual(self.run_repair().returncode, 0)
        self.assertEqual(self.calls_text(), '')
        self.assertEqual(self.log_text(), '')

    def test_mount_check_does_not_fork_awk(self):
        # The watcher re-checks the mount every interval, so it must not spawn
        # awk per cycle. A fake awk that records its use and fails would force
        # a repair under a fork-based reader; the shell reader never calls it.
        self.healthy_mounts()
        called = self.base / 'awk-called'
        awk = self.base / 'bin' / 'awk'
        awk.write_text(f'#!/bin/sh\ntouch {called}\nexit 1\n')
        awk.chmod(0o755)
        self.assertEqual(self.run_repair().returncode, 0)
        self.assertFalse(called.exists())
        self.assertEqual(self.calls_text(), '')

    def test_healthy_check_does_not_list_shared_documents(self):
        self.healthy_mounts()
        ls = self.base / 'bin' / 'ls'
        ls.write_text('#!/bin/sh\necho ls >> "$SPACED_TEST_CALLS"\n')
        ls.chmod(0o755)
        self.assertEqual(self.run_repair().returncode, 0)
        self.assertEqual(self.calls_text(), '')

    def test_missing_mount_restarts_portal_and_logs(self):
        self.doc.mkdir()  # the plain empty directory a lost mount leaves
        self.assertEqual(self.run_repair().returncode, 0)
        calls = self.calls_text()
        self.assertIn(f'pkill -x -u {os.getuid()} xdg-document-po', calls)
        self.assertIn('portal', calls)
        self.assertEqual(self.log_text().count('repaired document portal mount'), 1)

    def test_stale_endpoint_is_unmounted_before_restart(self):
        # A fuse.portal line whose directory is gone is the stale-endpoint
        # case: the mount must be dropped (lazy) before a fresh start.
        self.mounts.write_text(f'portal {self.doc} fuse.portal rw 0 0\n')
        self.assertEqual(self.run_repair().returncode, 0)
        calls = self.calls_text()
        self.assertIn('fusermount3 -uz', calls)
        self.assertLess(calls.index('fusermount3'), calls.index('portal'))
        self.assertIn('portal', calls)
        self.assertEqual(self.log_text().count('repaired document portal mount'), 1)

    def test_pkill_never_touches_another_user(self):
        self.assertEqual(self.run_repair().returncode, 0)
        for line in self.calls_text().splitlines():
            if line.startswith('pkill'):
                self.assertEqual(line, f'pkill -x -u {os.getuid()} xdg-document-po')

    def test_second_instance_exits_on_the_lock(self):
        self.healthy_mounts()
        first = subprocess.Popen(['sh', str(GUARD)], env=self.env,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            deadline = time.monotonic() + 5
            lock = self.rt / 'spaced-portal-guard.lock'
            while time.monotonic() < deadline:
                if lock.exists() and lock.read_text().strip().isdigit():
                    break
                time.sleep(0.1)
            else:
                self.fail('first instance never wrote its lock pid')
            second = subprocess.run(['sh', str(GUARD)], env=self.env, timeout=5,
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            self.assertEqual(second.returncode, 0)
        finally:
            first.terminate()
            first.wait(timeout=5)

    def test_loop_exits_when_its_parent_session_is_gone(self):
        self.healthy_mounts()
        # Launch the guard from a wrapper that exits at once: the guard's
        # recorded session pid dies, exactly as at logout, and the guard must
        # notice and leave instead of outliving the login forever.
        subprocess.run(['sh', '-c', f'SPACED_SESSION_PID=$$ setsid sh {GUARD} & exit 0'],
                       env=self.env, check=True)
        lock = self.rt / 'spaced-portal-guard.lock'
        deadline = time.monotonic() + 10
        pid = None
        while time.monotonic() < deadline:
            if lock.exists() and lock.read_text().strip().isdigit():
                pid = int(lock.read_text().strip())
                break
            time.sleep(0.1)
        self.assertIsNotNone(pid)
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            try:
                os.kill(pid, 0)
                if Path(f"/proc/{pid}/stat").read_text().split(") ")[1].startswith("Z "):
                    return  # exited, waiting for the host subreaper
            except (ProcessLookupError, FileNotFoundError):
                return
            time.sleep(0.2)
        self.fail('guard outlived the end of its parent session')

    def test_xsession_fragment_repairs_in_background_then_keeps_watching(self):
        self.doc.mkdir()  # mount missing at login: Brave-style, repaired once
        script = XSESSION.read_text(encoding='utf-8').replace(
            '/usr/lib/spaced-linux/spaced-portal-guard', str(GUARD))
        # Keep the fake session (the guard's parent) alive the way an X
        # session lives on after login, and mark where the fragment ends so
        # the blocking behaviour can be measured.
        script += '\necho FRAGMENT_DONE\nsleep 10\n'
        proc = subprocess.Popen(['sh', '-ec', script], env=self.env,
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                text=True)
        try:
            line = proc.stdout.readline()
            self.assertEqual(line.strip(), 'FRAGMENT_DONE')
            # The repair must not sit on the login path: the fragment returns
            # before the watcher's first repair cycle can log (the repair
            # waits at least a second for the mount), so at this point the
            # log must still be empty. A synchronous fragment would have
            # already logged here.
            self.assertNotIn('repaired', self.log_text(),
                             'the fragment blocked the login on the portal repair')
            deadline = time.monotonic() + 15
            while time.monotonic() < deadline:
                if 'repaired document portal mount' in self.log_text():
                    break
                time.sleep(0.2)
            self.assertIn('portal', self.calls_text())
            self.assertEqual(self.log_text().count('repaired document portal mount'), 1)
        finally:
            proc.stdout.close()
            proc.terminate()
            proc.wait(timeout=15)
        # The background watcher must be shut down after the test.
        lock = self.rt / 'spaced-portal-guard.lock'
        deadline = time.monotonic() + 5
        pid = None
        while time.monotonic() < deadline:
            if lock.exists() and lock.read_text().strip().isdigit():
                pid = int(lock.read_text().strip())
                break
            time.sleep(0.1)
        self.assertIsNotNone(pid)
        try:
            os.kill(pid, 15)
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline:
                try:
                    os.kill(pid, 0)
                except (ProcessLookupError, FileNotFoundError):
                    break
                time.sleep(0.1)
        except (ProcessLookupError, FileNotFoundError):
            pass  # the guard already noticed the fake session ending and left

    def test_the_guard_runs_after_the_session_bus_fragment(self):
        # #424: at position 27 the guard started the document portal before
        # 75dbus_dbus-launch set DBUS_SESSION_BUS_ADDRESS, and GLib answered
        # the address-less portal with a second, autolaunched session bus.
        # The fragment name must sort after the Debian dbus fragment and
        # before 99x11-common_start, which execs the session itself.
        name = XSESSION.name
        self.assertGreater(name, '75dbus_dbus-launch')
        self.assertLess(name, '99x11-common_start')


if __name__ == '__main__':
    unittest.main()
