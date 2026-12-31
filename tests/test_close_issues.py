"""Issue closure on real evidence, with no text taken from GitHub (task rel4b).

scripts/close-issues.sh used to take the newest fenced code block of ANY issue
comment and run every line with `bash -c`. crhy/spaced is public, so a stranger's
comment ran as rhY on this machine. The acceptance check now comes only from
config/issue-acceptance.txt read from the merged tree
(`git show origin/main:config/issue-acceptance.txt`), and "shipped, awaiting
confirmation" is commented only when a merged commit references the issue.

Every test drives the committed script from a scratch repository with a stub gh
that records its calls, so nothing here touches GitHub, and the comment fence
creates a marker file that proves whether comment text was executed.
"""
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CLOSE = ROOT / 'scripts' / 'close-issues.sh'
GATE = ROOT / 'scripts' / 'release-gate.sh'

GH_STUB = '''#!/bin/bash
printf '%s\\n' "$*" >> "$GH_CALL_LOG"
case "$*" in
    *--json\\ comments*--jq*)
        python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["comments"][-1]["body"])' \\
            "$GH_COMMENTS_JSON" ;;
    *--json\\ comments*) cat "$GH_COMMENTS_JSON" ;;
    *--json\\ state*) printf '%s\\n' "${GH_STATE:-OPEN}" ;;
esac
exit 0
'''

# The step scripts release-gate.sh runs; stubbed so the gate is fast here.
GATE_STEPS = (
    'scripts/check.sh',
    'scripts/printing-gate.sh',
    'scripts/screen-fit-gate.sh',
    'scripts/tests/panel-logins.sh',
    'scripts/vm/soak-gate.sh',
    'scripts/vm/qemu/install-encrypted.sh',
    'scripts/vm/qemu/published-upgrade-network-gate.sh',
    'scripts/vm/qemu/smoke-iso.sh',
    'scripts/vm/qemu/live-checks.sh',
    'scripts/vm/qemu/install-reuse-home.sh',
    'scripts/vm/qemu/reboot-loop.sh',
    'scripts/vm/qemu/idle-duplicates-gate.sh',
    'scripts/vm/qemu/undo-update-gate.sh',
    'scripts/vm/qemu/boot-fallback-gate.sh',
    'scripts/vm/qemu/multiuser-gate.sh',
    'scripts/vm/qemu/installed-boot-streak.sh',
)


def git(repo, *args):
    subprocess.run(('git',) + args, cwd=repo, check=True,
                   capture_output=True, text=True, timeout=60)


class CloseIssuesTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo = Path(self.tmp.name) / 'repo'
        (self.repo / 'scripts').mkdir(parents=True)
        (self.repo / 'bin').mkdir()
        shutil.copy(CLOSE, self.repo / 'scripts' / 'close-issues.sh')
        stub = self.repo / 'bin' / 'gh'
        stub.write_text(GH_STUB, encoding='utf-8')
        stub.chmod(0o755)
        git(self.repo, 'init', '-q')
        git(self.repo, 'config', 'user.email', 'test@spaced.invalid')
        git(self.repo, 'config', 'user.name', 'Spaced test')
        git(self.repo, 'commit', '-q', '--allow-empty', '-m', 'init')
        self.calls = Path(self.tmp.name) / 'gh-calls.log'
        self.comments = Path(self.tmp.name) / 'gh-comments.json'
        self.write_comments([])

    def write_comments(self, bodies):
        self.comments.write_text(
            json.dumps({'comments': [{'body': body} for body in bodies]}),
            encoding='utf-8')

    def merge(self, *subjects):
        """Commit each subject on main and make origin/main point at it."""
        for subject in subjects:
            git(self.repo, 'commit', '-q', '--allow-empty', '-m', subject)
        git(self.repo, 'update-ref', 'refs/remotes/origin/main', 'HEAD')

    def acceptance(self, *lines, commit=True):
        """config/issue-acceptance.txt in the working copy, and in origin/main."""
        text = '\n'.join(lines) + '\n'
        (self.repo / 'config').mkdir(exist_ok=True)
        (self.repo / 'config' / 'issue-acceptance.txt').write_text(text, encoding='utf-8')
        if commit:
            git(self.repo, 'add', 'config/issue-acceptance.txt')
            git(self.repo, 'commit', '-q', '-m', 'acceptance')
            git(self.repo, 'update-ref', 'refs/remotes/origin/main', 'HEAD')

    def run_close(self, *issues, dry=False, env=None):
        environment = dict(os.environ)
        environment['PATH'] = f"{self.repo / 'bin'}:{os.environ['PATH']}"
        environment['GH_CALL_LOG'] = str(self.calls)
        environment['GH_COMMENTS_JSON'] = str(self.comments)
        environment['SPACED_ISSUE_REPO'] = 'crhy/spaced'
        if dry:
            environment['DRY_RUN'] = '1'
        if env:
            environment.update(env)
        return subprocess.run(
            ('bash', str(self.repo / 'scripts' / 'close-issues.sh')) + issues,
            cwd=self.repo, env=environment, capture_output=True, text=True, timeout=120)

    def calls_text(self):
        return self.calls.read_text(encoding='utf-8') if self.calls.exists() else ''

    def marker(self):
        return Path(self.tmp.name) / 'marker'

    def fence(self, command):
        return 'fixed in 12.26.4\n```sh\n' + command + '\n```\n'

    def test_comment_fence_is_never_run(self):
        self.merge('fix #42: the panel')
        self.write_comments([self.fence(f'touch {self.marker()}')])
        result = self.run_close('42')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(self.marker().exists(),
                         'a comment fence ran as a shell command')
        self.assertIn('#42: OPEN', result.stdout)
        self.assertIn('issue comment 42', self.calls_text())
        self.assertNotIn('issue close', self.calls_text())

    def test_entry_closes_when_its_command_passes_and_a_commit_is_merged(self):
        self.merge('fix #42: the panel')
        self.acceptance('42|touch ' + str(self.marker()))
        result = self.run_close('42')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(self.marker().exists())
        self.assertIn('#42: CLOSE', result.stdout)
        self.assertIn('issue close 42', self.calls_text())

    def test_entry_with_a_failing_command_keeps_the_issue_open(self):
        self.merge('fix #42: the panel')
        self.acceptance('42|false')
        result = self.run_close('42')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('#42: OPEN', result.stdout)
        self.assertIn('issue comment 42', self.calls_text())
        self.assertNotIn('issue close', self.calls_text())

    def test_an_issue_with_no_entry_stays_open(self):
        self.merge('fix #42: the panel')
        self.acceptance('43|true')
        result = self.run_close('42')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('#42: OPEN', result.stdout)
        self.assertNotIn('issue close', self.calls_text())

    def test_no_merged_commit_does_not_comment(self):
        self.acceptance('42|touch ' + str(self.marker()))
        result = self.run_close('42')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('#42: OPEN', result.stdout)
        self.assertIn('no merged commit', result.stdout)
        self.assertFalse(self.marker().exists())
        self.assertNotIn('issue comment', self.calls_text())
        self.assertNotIn('issue close', self.calls_text())

    def test_issue_49_does_not_match_issue_495(self):
        self.merge('fix #495: the panel')
        self.acceptance('49|touch ' + str(self.marker()))
        result = self.run_close('49')
        self.assertIn('#49: OPEN', result.stdout)
        self.assertIn('no merged commit', result.stdout)
        self.assertFalse(self.marker().exists())

    def test_acceptance_is_read_from_the_merged_version(self):
        self.merge('fix #42: the panel')
        self.acceptance('42|touch ' + str(self.marker()))
        # An uncommitted edit in the working copy must not change the verdict.
        (self.repo / 'config' / 'issue-acceptance.txt').write_text(
            '42|false\n', encoding='utf-8')
        result = self.run_close('42')
        self.assertIn('#42: CLOSE', result.stdout)
        self.assertTrue(self.marker().exists())

    def test_the_comment_is_not_repeated(self):
        self.merge('fix #42: the panel')
        self.write_comments(['shipped, awaiting confirmation'])
        result = self.run_close('42')
        self.assertIn('#42: OPEN', result.stdout)
        self.assertNotIn('issue comment', self.calls_text())

    def test_dry_run_runs_nothing_and_writes_nothing(self):
        self.merge('fix #42: the panel')
        self.acceptance('42|touch ' + str(self.marker()))
        result = self.run_close('42', dry=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(self.marker().exists())
        self.assertIn('touch ' + str(self.marker()), result.stdout)
        self.assertNotIn('issue close', self.calls_text())
        self.assertNotIn('issue comment', self.calls_text())

    def test_comments_and_state_are_still_read(self):
        self.merge('fix #42: the panel')
        self.acceptance('42|true')
        self.run_close('42')
        self.assertIn('issue view 42', self.calls_text())


class ReleaseGateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo = Path(self.tmp.name) / 'rel'
        (self.repo / 'scripts').mkdir(parents=True)
        shutil.copy(GATE, self.repo / 'scripts' / 'release-gate.sh')
        shutil.copy(ROOT / 'scripts' / 'calendar-version.sh', self.repo / 'scripts')
        for step in GATE_STEPS:
            path = self.repo / step
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text('#!/bin/bash\nexit 0\n', encoding='utf-8')
            path.chmod(0o755)
        (self.repo / 'Makefile').write_text(
            'iso-smoke-kvm iso-smoke-kvm-efi network-services-gate:\n\t@true\n')
        (self.repo / '.gitignore').write_text('build/\nspaced-apt/\n')
        git(self.repo, 'init', '-q')
        git(self.repo, 'config', 'user.email', 'test@spaced.invalid')
        git(self.repo, 'config', 'user.name', 'Spaced test')

    def prepare(self, version, tags):
        (self.repo / 'VERSION').write_text(version + '\n', encoding='utf-8')
        (self.repo / 'build' / 'iso').mkdir(parents=True, exist_ok=True)
        (self.repo / 'build' / 'iso' / f'spaced-linux-{version}-amd64.iso').write_bytes(b'iso')
        (self.repo / 'spaced-apt' / 'dists' / 'spaced').mkdir(parents=True, exist_ok=True)
        (self.repo / 'spaced-apt' / 'dists' / 'spaced' / 'InRelease').write_text('signed', encoding='utf-8')
        packages = self.repo / 'spaced-apt/dists/spaced/main/binary-amd64/Packages'
        packages.parent.mkdir(parents=True, exist_ok=True)
        packages.write_text('Package: a\n')
        git(self.repo, 'add', '-A')
        git(self.repo, 'commit', '-q', '-m', 'release candidate')
        for tag in tags:
            git(self.repo, 'tag', tag)
        self.commit = subprocess.run(('git', '-C', str(self.repo), 'rev-parse', 'HEAD'),
                                     capture_output=True, text=True).stdout
        self.iso = self.repo / 'build/iso' / f'spaced-linux-{version}-amd64.iso'
        Path(f'{self.iso}.commit').write_text(self.commit)
        (self.repo / 'build/apt-repo.commit').write_text(self.commit)

    def run_gate(self):
        return subprocess.run(('bash', str(self.repo / 'scripts' / 'release-gate.sh')),
                              cwd=self.repo, capture_output=True, text=True, timeout=300)

    def test_a_dirty_tree_refuses_to_start(self):
        self.prepare('12.26.4', ['v12.26.3'])
        (self.repo / 'VERSION').write_text('12.26.5\n', encoding='utf-8')
        result = self.run_gate()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('not clean', result.stderr + result.stdout)
        self.assertFalse((self.repo / 'build' / 'release-gate' / '12.26.4' / 'report.md').exists())

    def test_the_candidate_tag_is_not_the_previous_release(self):
        self.prepare('12.26.4', ['v12.26.4', 'v12.26.3'])
        result = self.run_gate()
        self.assertEqual(result.returncode, 0, result.stderr)
        report = (self.repo / 'build' / 'release-gate' / '12.26.4' / 'report.md').read_text(encoding='utf-8')
        self.assertIn('previous release: 12.26.3', report)
        self.assertIn('verdict: PASS', report)

    def check_report(self):
        shutil.copy(GATE.with_name('release-gate-check-report.sh'), self.repo / 'scripts')
        return subprocess.run(('bash', str(self.repo / 'scripts/release-gate-check-report.sh')),
                              cwd=self.repo, capture_output=True, text=True)

    def test_an_image_built_from_another_commit_is_refused(self):
        # issue #551
        self.prepare('12.26.4', ['v12.26.3'])
        Path(f'{self.iso}.commit').write_text('0' * 40 + '\n')
        result = self.run_gate()
        self.assertEqual(result.returncode, 2, result.stdout)
        self.assertIn('build the ISO and the APT repository', result.stderr)

    def test_a_pass_counts_only_for_the_tested_files(self):
        self.prepare('12.26.4', ['v12.26.3'])
        self.assertEqual(self.run_gate().returncode, 0)
        self.assertEqual(self.check_report().returncode, 0, self.check_report().stderr)
        self.iso.write_bytes(b'rebuilt')
        self.assertIn('not the one the release gate has tested', self.check_report().stderr)

    def test_an_old_pass_disappears_when_a_new_run_starts(self):
        self.prepare('12.26.4', ['v12.26.3'])
        self.assertEqual(self.run_gate().returncode, 0)
        Path(f'{self.iso}.commit').write_text('other\n')
        self.run_gate()
        self.assertFalse((self.repo / 'build/release-gate/12.26.4/report.md').exists())

    def test_keep_going_reports_every_step_and_still_fails(self):
        self.prepare('12.26.4', ['v12.26.3'])
        (self.repo / 'scripts/vm/qemu/live-checks.sh').write_text('#!/bin/bash\nexit 3\n')
        git(self.repo, 'commit', '-qam', 'broken gate')
        commit = subprocess.run(('git', '-C', str(self.repo), 'rev-parse', 'HEAD'),
                                capture_output=True, text=True).stdout
        for name in (f'{self.iso}.commit', self.repo / 'build/apt-repo.commit'):
            Path(name).write_text(commit)
        # One step at a time (SPACED_GATE_LANES=0) stops at the first failure
        # unless KEEP_GOING=1; side-by-side lanes always run every step.
        for lanes, keep, last in (('0', '0', 'not run'), ('0', '1', 'PASS'),
                                  ('1', '0', 'PASS'), ('1', '1', 'PASS')):
            result = subprocess.run(('bash', 'scripts/release-gate.sh'), cwd=self.repo, text=True,
                                    capture_output=True,
                                    env={**os.environ, 'KEEP_GOING': keep, 'SPACED_GATE_LANES': lanes})
            self.assertEqual(result.returncode, 1)
            report = (self.repo / 'build/release-gate/12.26.4/report.md').read_text()
            self.assertIn('| live-checks | FAIL (exit 3) |', report)
            self.assertIn(f'| soak-gate (20 min, desktop in use) | {last} |', report)
            self.assertIn('verdict: FAIL', report)


if __name__ == '__main__':
    unittest.main()