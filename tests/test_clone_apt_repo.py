"""Row a07-22: the apt repository clone is pinned, verified and recorded.

`make apt-repo` cloned crhy/spaced-apt with no branch, no commit check and no
record, unlike every artifact download in scripts/iso/. scripts/
clone-apt-repo.sh now clones at an explicit branch (SPACED_APT_BRANCH,
default main), refuses a checkout that sits on another branch or outside a
SPACED_APT_COMMIT pin, and records the resulting commit so the release log
can say what was published. The fake gh below plays the part of the GitHub
CLI; no network is touched.
"""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'scripts/clone-apt-repo.sh'

GH_SHIM = """#!/bin/bash
if [ "$1" = repo ] && [ "$2" = clone ]; then
    dir="$4"
    shift 4
    branch=main
    while [ $# -gt 0 ]; do
        case "$1" in
            --branch) branch="$2"; shift ;;
        esac
        shift
    done
    touch "$(dirname "$dir")/cloned.marker"
    mkdir -p "$dir"
    git -C "$dir" init -q -b "$branch"
    git -C "$dir" -c user.email=test@spaced.lan -c user.name=test \\
        commit -q --allow-empty -m "fake spaced-apt commit"
    exit 0
fi
exit 1
"""


def make_seed(temp, branch='main', marker=None):
    """A fake spaced-apt checkout the script can verify without cloning."""
    directory = Path(temp) / 'spaced-apt'
    directory.mkdir()
    subprocess.run(['git', '-C', str(directory), 'init', '-q', '-b', branch],
                   check=True, capture_output=True)
    subprocess.run(['git', '-C', str(directory), '-c', 'user.email=test@spaced.lan',
                    '-c', 'user.name=test', 'commit', '-q', '--allow-empty', '-m', 'seed'],
                   check=True, capture_output=True)
    if marker:
        (Path(temp) / marker).write_text('')
    return directory


def run_script(temp, directory, **env_extra):
    bin_dir = Path(temp) / 'bin'
    bin_dir.mkdir(exist_ok=True)
    gh = bin_dir / 'gh'
    gh.write_text(GH_SHIM)
    gh.chmod(0o755)
    env = dict(os.environ, PATH=f'{bin_dir}:/usr/bin:/bin')
    env.update(env_extra)
    return subprocess.run(['bash', str(SCRIPT), str(directory)], env=env,
                          capture_output=True, text=True, timeout=60)


class CloneAptRepoTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)

    def test_a_fresh_clone_records_the_commit_it_got(self):
        directory = Path(self._tmp.name) / 'spaced-apt'
        result = run_script(self._tmp.name, directory)
        self.assertEqual(result.returncode, 0, result.stderr)
        head = subprocess.run(['git', '-C', str(directory), 'rev-parse', 'HEAD'],
                              capture_output=True, text=True, check=True).stdout.strip()
        self.assertIn(head, result.stdout)
        self.assertIn('main', result.stdout)
        self.assertTrue((Path(self._tmp.name) / 'cloned.marker').exists())

    def test_the_branch_override_reaches_the_clone(self):
        directory = Path(self._tmp.name) / 'spaced-apt'
        result = run_script(self._tmp.name, directory, SPACED_APT_BRANCH='testing')
        self.assertEqual(result.returncode, 0, result.stderr)
        branch = subprocess.run(['git', '-C', str(directory), 'rev-parse', '--abbrev-ref', 'HEAD'],
                                capture_output=True, text=True, check=True).stdout.strip()
        self.assertEqual(branch, 'testing')

    def test_a_pinned_commit_must_match_the_checkout(self):
        directory = make_seed(self._tmp.name)
        head = subprocess.run(['git', '-C', str(directory), 'rev-parse', 'HEAD'],
                              capture_output=True, text=True, check=True).stdout.strip()
        result = run_script(self._tmp.name, directory, SPACED_APT_COMMIT=head)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(head, result.stdout)
        self.assertFalse((Path(self._tmp.name) / 'cloned.marker').exists(),
                         'an existing valid checkout must not be re-cloned')
        wrong = run_script(self._tmp.name, directory, SPACED_APT_COMMIT='0' * 40)
        self.assertNotEqual(wrong.returncode, 0)
        self.assertIn('0' * 40, wrong.stderr)

    def test_a_checkout_on_the_wrong_branch_is_refused(self):
        directory = make_seed(self._tmp.name, branch='master')
        result = run_script(self._tmp.name, directory)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('master', result.stderr)
        self.assertIn('main', result.stderr)

    def test_the_makefile_wires_the_script_before_the_repository_build(self):
        makefile = (ROOT / 'Makefile').read_text(encoding='utf-8')
        recipe = makefile.split('apt-repo: marco', 1)[1].split('\n\n', 1)[0]
        self.assertIn('scripts/clone-apt-repo.sh', recipe)
        self.assertLess(recipe.index('clone-apt-repo.sh'),
                        recipe.index('prune-apt-repo.sh'))
        self.assertLess(recipe.index('clone-apt-repo.sh'),
                        recipe.index('build-apt-repo.sh'))
        self.assertNotIn('gh repo clone', recipe)


if __name__ == '__main__':
    unittest.main()