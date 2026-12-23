"""Offline guards for the never-tested planning functions of
overlays/usr/lib/spaced-linux/spaced-update-helper: update_failed,
cleanup_protected_reason, cleanup_candidate_version, cleanup_parse_simulation,
cleanup_compute_plan, apt_run, verify_package_health and apt_run_status.

The existing tests (test_update_cleanup.py, test_update_elogind_set.py,
test_update_recovery.py) drive the helper end-to-end through fakebin but never
name a function, so none of these eight was ever guarded.

This test extracts the script's prelude (everything before the mode
dispatcher plus the APT_OPTIONS/apt_run/verify_package_health/apt_run_status
block) with sed, sources it in a fresh `bash -c`, and pins each function's
measured contract with fakebin `apt-get`/`uname`/`dpkg`/`dpkg-query` stubs
first on PATH. SPACED_UPDATE_TEST=1 marks test mode and
SPACED_UPDATE_TEST_CACHE_DIR points cleanup_compute_plan at a scratch cache
directory. The sourced prelude keeps the script's `set -Eeuo pipefail` and
`trap update_failed ERR`, so every failing case is taken with `|| rc=$?` or in
a subshell. No pkexec, no sudo, no real APT or dpkg state, no /run/lock.
"""
from pathlib import Path
import os
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
HELPER = ROOT / 'overlays/usr/lib/spaced-linux/spaced-update-helper'
BUILD = ROOT / 'build'
RUNNING_KERNEL = '6.1.0-99-amd64'

# The measured prelude recipe: the functions before the mode dispatcher, then
# the APT_OPTIONS array with apt_run and verify_package_health, then
# apt_run_status.
PRELUDE = (
    "{ sed '/^MODE=${1:-all}/,$d' \"$1\";"
    " sed -n '/^APT_OPTIONS=(/,/^}$/p' \"$1\";"
    " sed -n '/^apt_run_status()/,/^}$/p' \"$1\";"
    ' } > \"$2\"'
)

GUARDED_FUNCTIONS = (
    'update_failed', 'cleanup_protected_reason', 'cleanup_candidate_version',
    'cleanup_parse_simulation', 'cleanup_compute_plan', 'apt_run',
    'verify_package_health', 'apt_run_status',
)

APT_OPTIONS = (
    '-o DPkg::Lock::Timeout=120 -o Acquire::Retries=3'
    ' -o Acquire::http::Timeout=30 -o Acquire::https::Timeout=30'
    ' -o APT::Update::Error-Mode=any -o Dpkg::Use-Pty=0'
    ' -o Dpkg::Options::=--force-confdef -o Dpkg::Options::=--force-confold'
)

# Behaves like the real apt-get for the calls these functions make: it records
# every invocation, produces an autoremove simulation, writes progress lines
# to APT's status descriptor 3, and can fail `check` on demand.
APT_GET = """#!/bin/bash
echo "$*" >> "$FAKE_APT_LOG"
if [[ " $* " == *" check "* ]]; then exit "${FAKE_APT_CHECK_STATUS:-0}"; fi
if [[ " $* " == *" -s "* && " $* " == *" autoremove"* ]]; then
    printf 'Reading package lists... Done\\n'
    printf 'Building dependency tree... Done\\n'
    printf 'The following packages will be REMOVED:\\n'
    if [[ -n "${FAKE_APT_REMOVE:-}" ]]; then
        # Like apt, "NAME+" keeps that package.
        for word in ${FAKE_APT_REMOVE}; do
            [[ " $* " == *" $word+ "* ]] || printf '  %s\\n' "$word"
        done
    fi
    printf '0 upgraded, 0 newly installed, 0 to remove and 0 not upgraded.\\n'
fi
if [[ "${FAKE_APT_EMIT_STATUS:-}" == 1 ]]; then
    printf 'dlstatus:foo 50%%\\npmstatus:bar done\\nplain\\n' >&3
fi
exit 0
"""

UNAME = ("#!/bin/bash\n"
         "if [[ \"${1:-}\" == -r ]]; then\n"
         "    printf '%s\\n' \"${FAKE_UNAME_R:-" + RUNNING_KERNEL + "}\"\n"
         "    exit 0\n"
         "fi\n"
         "exit 0\n")

# Behaves like the real dpkg: prints the audit output and exit status asked
# for by the test.
DPKG = """#!/bin/bash
if [[ "${1:-}" == --audit ]]; then
    if [[ -n "${FAKE_DPKG_AUDIT:-}" ]]; then printf '%s\\n' "$FAKE_DPKG_AUDIT"; fi
    exit "${FAKE_DPKG_AUDIT_RC:-0}"
fi
exit 0
"""

# Behaves like the real dpkg-query: a known package prints its Version, a
# missing package errors on stderr with a non-zero status and no stdout.
DPKG_QUERY = """#!/bin/bash
package="${@: -1}"
if [[ "$package" == no-such-spaced-package ]]; then
    printf 'dpkg-query: no packages found matching %s\\n' "$package" >&2
    exit 1
fi
printf '%s\\n' "${FAKE_DPKG_QUERY_VERSION:-5.2.1-2}"
"""


class HelperCleanupFunctionsGuardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        BUILD.mkdir(exist_ok=True)
        cls.temp = tempfile.TemporaryDirectory(dir=BUILD)
        cls.tmp = Path(cls.temp.name)
        cls.head = cls.tmp / 'head.sh'
        subprocess.run(['bash', '-c', PRELUDE, 'prelude', str(HELPER), str(cls.head)],
                       check=True, timeout=30)
        subprocess.run(['bash', '-n', str(cls.head)], check=True, timeout=30)
        head_text = cls.head.read_text()
        for name in GUARDED_FUNCTIONS:
            assert name + '() {' in head_text or name + "() {" in head_text, \
                'prelude extraction lost ' + name
        cls.fakebin = cls.tmp / 'bin'
        cls.fakebin.mkdir()
        for name, body in (('apt-get', APT_GET), ('uname', UNAME),
                           ('dpkg', DPKG), ('dpkg-query', DPKG_QUERY)):
            script = cls.fakebin / name
            script.write_text(body)
            script.chmod(0o755)
        cls.log = cls.tmp / 'apt.log'
        cls.cache = cls.tmp / 'archives'
        cls.env = dict(os.environ,
                       PATH=str(cls.fakebin) + os.pathsep + os.environ['PATH'],
                       SPACED_UPDATE_TEST='1',
                       SPACED_UPDATE_TEST_PROTECTED=str(HELPER.parent / 'protected-packages'),
                       SPACED_UPDATE_TEST_CACHE_DIR=str(cls.cache),
                       FAKE_APT_LOG=str(cls.log),
                       FAKE_UNAME_R=RUNNING_KERNEL)

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def setUp(self):
        self.log.unlink(missing_ok=True)
        shutil.rmtree(self.cache, ignore_errors=True)
        self.cache.mkdir()

    def bash(self, code, env=None, stdin=None):
        # The sourced prelude re-enables set -Eeuo pipefail and the ERR trap
        # for the rest of this shell; failing cases use || rc=$? or subshells.
        script = ". '%s'\n%s\n" % (self.head, code)
        return subprocess.run(['bash', '-c', script],
                              env=dict(self.env, **(env or {})),
                              input=stdin, capture_output=True, text=True,
                              timeout=30)

    def apt_invocations(self):
        return self.log.read_text().splitlines()

    # ---- update_failed (ERR trap) ------------------------------------------

    def test_update_failed_err_trap_reports_status_and_exits_with_it(self):
        # command-not-found under set -e stops through the ERR trap with 127.
        result = self.bash('a_command_that_does_not_exist')
        self.assertEqual(result.returncode, 127)
        self.assertEqual(
            result.stdout,
            'Update stopped (status 127). Review the preceding error and '
            'retry; completed package transactions are preserved.\n')

    # ---- cleanup_protected_reason ------------------------------------------

    def test_cleanup_protected_reason_prefix_match_prints_without_newline(self):
        for package, pattern in (('spaced-meta', 'spaced-meta'),
                                 ('compiz-core', 'compiz*'),
                                 ('sudo', 'sudo')):
            result = self.bash('cleanup_protected_reason %s' % package)
            self.assertEqual(result.returncode, 0)
            self.assertEqual(result.stdout,
                             'matches protected pattern %s' % pattern)
            self.assertEqual(result.stderr, '')

    def test_cleanup_protected_reason_refuses_the_running_kernel_and_headers(self):
        for flavour in ('linux-image', 'linux-headers'):
            result = self.bash('cleanup_protected_reason "%s-$FAKE_UNAME_R"' % flavour)
            self.assertEqual(result.returncode, 0)
            self.assertEqual(
                result.stdout,
                'running kernel %s; refusing' % RUNNING_KERNEL)

    def test_cleanup_protected_reason_succeeds_silently_for_other_packages(self):
        for package in ('linux-image-6.1.0-old', 'vim', 'caja-something'):
            result = self.bash(
                'cleanup_protected_reason %s || printf "RC=%%s"$?' % package,
                stdin='')
            self.assertEqual(result.returncode, 0)
            self.assertEqual(result.stdout, 'RC=1')
            self.assertEqual(result.stderr, '')

    # ---- cleanup_candidate_version -----------------------------------------

    def test_cleanup_candidate_version_prints_the_dpkg_query_version(self):
        result = self.bash('printf "%s" "$(cleanup_candidate_version bash)"')
        self.assertEqual(result.returncode, 0)
        self.assertNotEqual(result.stdout, '')
        self.assertEqual(result.stdout, '5.2.1-2')

    def test_cleanup_candidate_version_is_unknown_for_a_missing_package(self):
        result = self.bash('printf "%s" "$(cleanup_candidate_version '
                           'no-such-spaced-package)"')
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout, 'unknown')

    # ---- cleanup_parse_simulation ------------------------------------------

    def test_cleanup_parse_simulation_both_sections_strip_and_dedup(self):
        stdin = ('will be REMOVED:\n'
                 '  foo bar: baz, foo\n'
                 '\n'
                 '  indented2\n'
                 'not indented\n'
                 '  tailpkg\n'
                 'Remv oldpkg [1.0]\n'
                 'Remv oldpkg [1.0]\n')
        result = self.bash('cleanup_parse_simulation', stdin=stdin)
        self.assertEqual(result.returncode, 0)
        # continuation words lose `:...` and trailing commas, the section ends
        # at the non-indented line, and duplicates keep first-seen order.
        self.assertEqual(result.stdout,
                         'foo\nbar\nbaz\nindented2\noldpkg\n')

    def test_cleanup_parse_simulation_remv_lines_lose_the_arch_suffix(self):
        result = self.bash('cleanup_parse_simulation',
                           stdin='Remv libfoo:amd64 [1:2.0]\n'
                                 'Remv libfoo:amd64 [1:2.0]\n')
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout, 'libfoo\n')

    def test_cleanup_parse_simulation_always_succeeds(self):
        for stdin in ('', 'no known lines at all\n'):
            result = self.bash('cleanup_parse_simulation', stdin=stdin)
            self.assertEqual(result.returncode, 0)
            self.assertEqual(result.stdout, '')

    # ---- cleanup_compute_plan ----------------------------------------------

    DUMP_PLAN = ('cleanup_compute_plan\n'
                 'printf "PKGS[%s]\\n" "${CLEANUP_PKGS[*]}"\n'
                 'printf "SAFE[%s]\\n" "${CLEANUP_SAFE[*]}"\n'
                 'printf "SAFECOUNT %s\\n" "${#CLEANUP_SAFE[@]}"\n'
                 'printf "BLOCKEDCOUNT %s\\n" "${#CLEANUP_BLOCKED[@]}"\n'
                 'if (( ${#CLEANUP_BLOCKED[@]} )); then '
                 'printf "BLOCKED{%s}\\n" "${CLEANUP_BLOCKED[@]}"; fi\n'
                 'printf "BYTES %s\\n" "$CLEANUP_CACHE_BYTES"')

    def plan(self, remove, env=None):
        result = self.bash(self.DUMP_PLAN,
                           env=dict(env or {}, FAKE_APT_REMOVE=remove))
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def test_cleanup_compute_plan_splits_safe_and_blocked_in_parse_order(self):
        out = self.plan('vim foo spaced-meta')
        self.assertIn('PKGS[vim foo spaced-meta]\n', out)
        self.assertIn('SAFE[vim foo]\n', out)
        self.assertIn('SAFECOUNT 2\n', out)
        self.assertIn('BLOCKEDCOUNT 1\n', out)
        self.assertIn('BLOCKED{spaced-meta|matches protected pattern '
                      'spaced-meta}\n', out)
        self.assertEqual(self.apt_invocations(),
                         ['%s -s autoremove' % APT_OPTIONS,
                          '%s -s autoremove spaced-meta+' % APT_OPTIONS])

    def test_cleanup_compute_plan_refuses_more_than_50_removals(self):
        remove = ' '.join('pkg%s' % i for i in range(1, 52))
        out = self.plan(remove)
        self.assertIn('SAFE[]\nSAFECOUNT 0\n', out)
        self.assertIn('BLOCKEDCOUNT 51\n', out)
        for i in range(1, 52):
            self.assertIn('BLOCKED{pkg%s|unusually large removal set; '
                          'refusing (51 packages)}\n' % i, out)

    def test_cleanup_compute_plan_splits_normally_at_exactly_50(self):
        remove = ' '.join('pkg%s' % i for i in range(1, 51))
        out = self.plan(remove)
        self.assertIn('SAFECOUNT 50\n', out)
        self.assertIn('BLOCKEDCOUNT 0\n', out)

    def test_cleanup_compute_plan_cache_bytes_count_partials_and_exclude_lock(self):
        (self.cache / 'one.deb').write_bytes(b'x' * 100)
        (self.cache / 'partial').mkdir()
        (self.cache / 'partial' / 'two.deb.dpkg-tmp').write_bytes(b'y' * 50)
        (self.cache / 'lock').write_bytes(b'z' * 777)
        out = self.plan('vim')
        self.assertIn('BYTES 150\n', out)

    def test_cleanup_compute_plan_cache_bytes_are_zero_without_a_cache_dir(self):
        out = self.plan('vim', {'SPACED_UPDATE_TEST_CACHE_DIR':
                                str(self.tmp / 'no-such-cache-dir')})
        self.assertIn('BYTES 0\n', out)

    # ---- apt_run and apt_run_status ----------------------------------------

    def test_apt_run_records_the_exact_option_list_then_arguments(self):
        result = self.bash('apt_run install foo')
        self.assertEqual(result.returncode, 0)
        self.assertEqual(self.apt_invocations(),
                         ['%s install foo' % APT_OPTIONS])

    def test_apt_run_status_pins_status_fd_3_and_renames_progress(self):
        result = self.bash('apt_run_status install foo',
                           env={'FAKE_APT_EMIT_STATUS': '1'})
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout,
                         'STATUS dlstatus:foo 50%\n'
                         'STATUS pmstatus:bar done\n'
                         'plain\n')
        self.assertEqual(self.apt_invocations(),
                         ['%s -o APT::Status-Fd=3 install foo' % APT_OPTIONS])

    # ---- verify_package_health ---------------------------------------------

    def test_verify_package_health_clean_audit_is_silent(self):
        result = self.bash("verify_package_health 'before the update'")
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout, '')
        self.assertEqual(self.apt_invocations(),
                         ['%s check' % APT_OPTIONS])

    def test_verify_package_health_non_empty_audit_fails(self):
        result = self.bash("verify_package_health 'before the update' "
                           "|| printf 'RC=%s\\n' $?",
                           env={'FAKE_DPKG_AUDIT': 'pkg x is broken'})
        self.assertEqual(result.returncode, 0)
        self.assertIn('RC=1\n', result.stdout)
        self.assertEqual(result.stdout,
                         'pkg x is broken\n'
                         'The package database is not healthy before the '
                         'update. No further update steps will run.\n'
                         'RC=1\n')

    def test_verify_package_health_failing_dpkg_audit_fails(self):
        result = self.bash("verify_package_health 'after the update' "
                           "|| printf 'RC=%s\\n' $?",
                           env={'FAKE_DPKG_AUDIT': 'audit failed',
                                'FAKE_DPKG_AUDIT_RC': '2'})
        self.assertEqual(result.stdout,
                         'audit failed\n'
                         'dpkg could not audit package health after the '
                         'update. No further update steps will run.\n'
                         'RC=1\n')

    def test_verify_package_health_failing_apt_check_trips_the_err_trap(self):
        result = self.bash("verify_package_health 'before the update'",
                           env={'FAKE_APT_CHECK_STATUS': '99'})
        self.assertEqual(result.returncode, 99)
        self.assertEqual(
            result.stdout,
            'Update stopped (status 99). Review the preceding error and '
            'retry; completed package transactions are preserved.\n')


if __name__ == '__main__':
    unittest.main()
