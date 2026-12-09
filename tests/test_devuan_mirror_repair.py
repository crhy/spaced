"""Issue #451: rewrite the retired APT mirror URI to deb.devuan.org.

Runs the shipped helper against a scratch apt directory, so nothing on this
computer is changed.
"""
import os
from pathlib import Path
import stat
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
HELPER = ROOT / 'overlays' / 'usr' / 'lib' / 'spaced-linux' / 'spaced-repair-devuan-mirror'
OLD = 'http://mirror.hootsoftware.com/devuan/merged'
OLD_HTTPS = 'https://mirror.hootsoftware.com/devuan/merged'
NEW = 'http://deb.devuan.org/merged'


def run_helper(apt_dir):
    return subprocess.run([str(HELPER), '--apt-dir', str(apt_dir)],
                          capture_output=True, text=True)


class HelperTests(unittest.TestCase):
    def setUp(self):
        self._temp = tempfile.TemporaryDirectory()
        self.addCleanup(self._temp.cleanup)
        self.apt = Path(self._temp.name) / 'apt'
        self.apt.mkdir()

    def test_sources_list_deb_and_commented_lines_are_rewritten(self):
        sources = self.apt / 'sources.list'
        sources.write_text(
            '# Spaced Linux\n'
            f'# history: {OLD}\n'
            f'deb {OLD} ceres main contrib non-free non-free-firmware\n'
            f'#deb-src {OLD_HTTPS}/ ceres main\n'
            f'deb {NEW} ceres main\n', encoding='utf-8')
        os.chmod(sources, 0o640)
        result = run_helper(self.apt)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, f'rewrote {sources}\n')
        self.assertEqual(sources.read_text(encoding='utf-8'),
                         '# Spaced Linux\n'
                         f'# history: {OLD}\n'
                         f'deb {NEW} ceres main contrib non-free non-free-firmware\n'
                         f'#deb-src {NEW} ceres main\n'
                         f'deb {NEW} ceres main\n')
        self.assertEqual(stat.S_IMODE(os.stat(sources).st_mode), 0o640)
        self.assertEqual([p.name for p in self.apt.iterdir()], ['sources.list'])

    def test_deb822_uris_lines_are_rewritten(self):
        sources_dir = self.apt / 'sources.list.d'
        sources_dir.mkdir()
        single = sources_dir / 'devuan.sources'
        single.write_text(
            'Types: deb\n'
            f'URIs: {OLD}/\n'
            'Suites: ceres\n'
            'Components: main contrib\n'
            'Signed-By: /usr/share/keyrings/devuan-archive-keyring.pgp\n',
            encoding='utf-8')
        mixed = sources_dir / 'mixed.sources'
        mixed.write_text(
            'Types: deb\n'
            f'URIs: {OLD} http://deb.devuan.org/merged\n'
            'Suites: ceres\n', encoding='utf-8')
        result = run_helper(self.apt)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            result.stdout,
            f'rewrote {single}\n'
            f'rewrote {mixed}\n')
        self.assertEqual(single.read_text(encoding='utf-8'),
                         'Types: deb\n'
                         f'URIs: {NEW}\n'
                         'Suites: ceres\n'
                         'Components: main contrib\n'
                         'Signed-By: /usr/share/keyrings/devuan-archive-keyring.pgp\n')
        self.assertEqual(mixed.read_text(encoding='utf-8'),
                         'Types: deb\n'
                         f'URIs: {NEW} http://deb.devuan.org/merged\n'
                         'Suites: ceres\n')

    def test_another_repository_is_left_byte_identical(self):
        sources_dir = self.apt / 'sources.list.d'
        sources_dir.mkdir()
        steam = sources_dir / 'steam.list'
        original = b'deb https://repo.steampowered.com/steam stable steam\n'
        steam.write_bytes(original)
        result = run_helper(self.apt)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, '')
        self.assertEqual(steam.read_bytes(), original)

    def test_administrator_chosen_mirrors_are_left_untouched(self):
        sources = self.apt / 'sources.list'
        original = (
            f'deb {NEW} ceres main\n'
            'deb http://ftp.hydrogen5.uk/devuan/merged ceres main contrib\n'
            'deb http://mirror.hootsoftware.com/devuan/merged-backports ceres main\n'
            'deb https://mirror.hootsoftware.com/devuan ceres main\n'
        )
        sources.write_text(original, encoding='utf-8')
        result = run_helper(self.apt)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, '')
        self.assertEqual(sources.read_text(encoding='utf-8'), original)

    def test_no_old_uri_anywhere_writes_nothing(self):
        (self.apt / 'sources.list').write_text(
            f'deb {NEW} ceres main\n', encoding='utf-8')
        before = {p: p.read_bytes() for p in self.apt.rglob('*') if p.is_file()}
        result = run_helper(self.apt)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, '')
        after = {p: p.read_bytes() for p in self.apt.rglob('*') if p.is_file()}
        self.assertEqual(before, after)

    def test_running_twice_is_idempotent(self):
        sources = self.apt / 'sources.list'
        sources.write_text(f'deb {OLD} ceres main\n', encoding='utf-8')
        first = run_helper(self.apt)
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual(first.stdout, f'rewrote {sources}\n')
        once = sources.read_text(encoding='utf-8')
        second = run_helper(self.apt)
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertEqual(second.stdout, '')
        self.assertEqual(sources.read_text(encoding='utf-8'), once)
        self.assertEqual(once, f'deb {NEW} ceres main\n')

    def test_missing_trailing_newline_is_preserved(self):
        sources = self.apt / 'sources.list'
        sources.write_bytes(f'deb {OLD} ceres main'.encode('utf-8'))
        result = run_helper(self.apt)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(sources.read_bytes(),
                         f'deb {NEW} ceres main'.encode('utf-8'))

    def test_an_unknown_option_is_refused(self):
        result = subprocess.run([str(HELPER), '--sources-dir', '/nonexistent'],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)
        self.assertIn('Usage', result.stderr)


class RepositoryTests(unittest.TestCase):
    def test_live_build_config_has_no_retired_mirror(self):
        config = (ROOT / 'live-build' / 'auto' / 'config').read_text(encoding='utf-8')
        self.assertNotIn('hootsoftware', config)
        self.assertIn(NEW, config)

    def test_no_build_script_uses_the_retired_mirror(self):
        # Issue #451: the package-build chroot defaulted to the dead mirror too.
        for path in sorted(str(p.relative_to(ROOT)) for p in (ROOT / 'scripts').rglob('*.sh')) + ['live-build/auto/config']:
            self.assertNotIn('hootsoftware', (ROOT / path).read_text(encoding='utf-8'), path)

    def test_postinst_calls_the_repair_helper(self):
        postinst = (ROOT / 'packages' / 'spaced-mate-default-settings'
                    / 'DEBIAN' / 'postinst').read_text(encoding='utf-8')
        self.assertIn('spaced-repair-devuan-mirror', postinst)


if __name__ == '__main__':
    unittest.main()