"""crhy/spaced#458: a local Flatpak remote without a summary file is not a
failed check.

Three local remotes on rhY's machine (brutal-local, brutalchess1-origin with
`no-enumerate,no-gpg-verify`, voxa2-origin - one of their folders was removed)
each fail with `Unable to load summary from remote <name>: Remote listing ...
not available; server has no summary file.`, so Spaced Update reported "60
updates found; check incomplete" although updates exist. The remotes query now
carries `url` as well, so a `file://` remote or a `no-enumerate` one is known
to be local: its failure is not counted, while a real online remote still is.

No network and no real flatpak: run_capture is mocked with this machine's
exact answers (flatpak 1.18.6 prints `name<TAB>options<TAB>url`; older rows
carry only two fields and must keep working).
"""
from pathlib import Path
import importlib.util
import sys
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.dont_write_bytecode = True

try:
    _spec = importlib.util.spec_from_file_location(
        'spaced_update_local_remotes',
        ROOT / 'overlays/usr/lib/spaced-linux/spaced-update.py')
    spaced_update = importlib.util.module_from_spec(_spec)
    _spec.loader.exec_module(spaced_update)
except Exception:
    # Only a missing PyGObject skips these tests; any other error in
    # spaced-update.py (even a typo) must fail them, never hide them.
    if importlib.util.find_spec('gi') is not None:
        raise
    spaced_update = None


DISPLAY_USER = (
    'io.github.crhy.SpacedBazaar\tuser\tapp/io.github.crhy.SpacedBazaar/x86_64/master\tSpacedBazaar\n'
)

DISPLAY_BOTH = DISPLAY_USER + (
    'io.github.crhy.SpacedBazaar\tsystem\tapp/io.github.crhy.SpacedBazaar/x86_64/master\tSpacedBazaar\n'
)

# Installed 0.1.14, flathub carries 0.1.15: the user install has an update.
INSTALLED = 'io.github.crhy.SpacedBazaar\tmaster\t0.1.14\n'

REMOTE_VERSIONS = 'io.github.crhy.SpacedBazaar\tmaster\t0.1.15\n'

FLATHUB = ('flathub', 'enabled', 'https://dl.flathub.org/repo/flathub.flatpakrepo')


def summary_error(name, url):
    return (f'Unable to load summary from remote {name}: Remote listing at '
            f'{url} not available; server has no summary file.')


def scope_of(command):
    if '--user' in command:
        return 'user'
    if '--system' in command:
        return 'system'
    return None


@unittest.skipIf(spaced_update is None, 'needs PyGObject/GTK')
class LocalRemoteCheckTests(unittest.TestCase):
    def fake(self, remotes_map, missing=(), versions=None, display=DISPLAY_USER):
        calls = []

        def run_capture(command, timeout=60):
            calls.append(command)
            scope = scope_of(command)
            if command[:2] == ['flatpak', 'list'] and '--columns=application,installation,ref,name' in command:
                return display
            if command[:2] == ['flatpak', 'list'] and '--columns=application,branch,version' in command:
                return INSTALLED
            if command[:2] == ['flatpak', 'remotes']:
                return '\n'.join(
                    f'{name}\t{options}\t{url}' for name, options, url in remotes_map[scope])
            if command[:3] == ['flatpak', 'update', '--appstream']:
                return ''
            if command[:2] == ['flatpak', 'remote-ls']:
                remote = command[2]
                if remote == '--updates':
                    return ''
                if (scope, remote) in missing:
                    url = next(u for n, _o, u in remotes_map[scope] if n == remote)
                    raise RuntimeError(summary_error(remote, url))
                if versions:
                    return versions.get((scope, remote), REMOTE_VERSIONS)
                return REMOTE_VERSIONS
            raise AssertionError(command)
        return calls, run_capture

    def enumerate_with(self, remotes_map, missing=(), versions=None,
                       display=DISPLAY_USER, stats=None):
        calls, fake = self.fake(remotes_map, missing, versions, display)
        warnings = []
        with mock.patch.object(spaced_update, 'run_capture', fake), \
                mock.patch.object(spaced_update, 'flatpak_available', return_value=True):
            items = spaced_update.enumerate_flatpak(warnings=warnings, stats=stats)
        return calls, items, warnings

    def test_local_remote_failures_do_not_fail_the_check(self):
        # brutal-local is a file:// bundle; brutalchess1-origin is an online
        # URL flagged no-enumerate. Both lost their summary file; flathub
        # answers, so its update is offered and nothing counts as failed.
        remotes_map = {'user': [
            FLATHUB,
            ('brutal-local', 'no-enumerate', 'file:///home/rhy/bazaar-export'),
            ('brutalchess1-origin', 'no-enumerate,no-gpg-verify',
             'https://example.invalid/brutalchess1.flatpakrepo'),
        ]}
        stats = {'remotes_total': 0, 'remotes_failed': 0}
        calls, items, warnings = self.enumerate_with(
            remotes_map, missing={('user', 'brutal-local'), ('user', 'brutalchess1-origin')},
            stats=stats)
        self.assertEqual([(i['scope'], i['name']) for i in items],
                         [('user', 'io.github.crhy.SpacedBazaar')])
        self.assertFalse([w for w in warnings if 'brutal-local' in w])
        self.assertFalse([w for w in warnings if 'brutalchess1-origin' in w])
        self.assertEqual(stats['remotes_failed'], 0)
        self.assertEqual(stats['remotes_total'], 3)
        # The local remotes are still consulted for the updates they carry.
        self.assertIn(['flatpak', 'remote-ls', 'brutal-local', '--user',
                       '--columns=application,branch,version'], calls)

    def test_online_remote_failure_still_fails_the_check(self):
        # Regression guard: no file:// URL and no no-enumerate option, so the
        # failure is reported and counted.
        remotes_map = {'user': [
            FLATHUB,
            ('dead-origin', 'enabled', 'https://dead.example/spaced.flatpakrepo'),
        ]}
        stats = {'remotes_total': 0, 'remotes_failed': 0}
        _calls, items, warnings = self.enumerate_with(
            remotes_map, missing={('user', 'dead-origin')}, stats=stats)
        self.assertEqual([(i['scope'], i['name']) for i in items],
                         [('user', 'io.github.crhy.SpacedBazaar')])
        self.assertTrue(any('dead-origin' in w for w in warnings))
        self.assertEqual(stats['remotes_failed'], 1)
        self.assertEqual(stats['remotes_total'], 2)

    def test_disabled_remote_is_never_consulted(self):
        remotes_map = {'user': [
            FLATHUB,
            ('dead-origin', 'disabled', 'https://dead.example/spaced.flatpakrepo'),
        ]}
        stats = {'remotes_total': 0, 'remotes_failed': 0}
        calls, _items, _warnings = self.enumerate_with(remotes_map, stats=stats)
        self.assertFalse([c for c in calls if c[:3] == ['flatpak', 'remote-ls', 'dead-origin']])
        self.assertEqual(stats['remotes_total'], 1)

    def test_local_remote_that_answers_still_offers_its_update(self):
        # Only failures are demoted: a reachable local bundle is checked like
        # any other remote.
        remotes_map = {'user': [
            FLATHUB,
            ('brutal-local', 'no-enumerate', 'file:///home/rhy/bazaar-export'),
        ]}
        stats = {'remotes_total': 0, 'remotes_failed': 0}
        _calls, items, warnings = self.enumerate_with(
            remotes_map,
            versions={('user', 'brutal-local'): 'io.github.crhy.SpacedBazaar\tmaster\t0.1.16\n'},
            stats=stats)
        self.assertEqual([(i['scope'], i['name']) for i in items],
                         [('user', 'io.github.crhy.SpacedBazaar')])
        self.assertEqual(warnings, [])
        self.assertEqual(stats['remotes_failed'], 0)

    def test_system_scope_local_failure_is_demoted_too(self):
        remotes_map = {
            'user': [FLATHUB],
            'system': [FLATHUB, ('voxa2-origin', 'enabled', 'file:///home/rhy/voxa2')],
        }
        stats = {'remotes_total': 0, 'remotes_failed': 0}
        _calls, _items, warnings = self.enumerate_with(
            remotes_map, missing={('system', 'voxa2-origin')},
            display=DISPLAY_BOTH, stats=stats)
        self.assertEqual(warnings, [])
        self.assertEqual(stats['remotes_failed'], 0)
        self.assertEqual(stats['remotes_total'], 3)

    def test_two_column_remote_rows_are_treated_as_online(self):
        # An older flatpak (or a fake) printing only name and options leaves no
        # URL: the remote is treated as non-local and behaves exactly as before.
        def run_capture(command, timeout=60):
            if command[:2] == ['flatpak', 'list'] and '--columns=application,installation,ref,name' in command:
                return DISPLAY_USER
            if command[:2] == ['flatpak', 'list'] and '--columns=application,branch,version' in command:
                return INSTALLED
            if command[:2] == ['flatpak', 'remotes']:
                return 'flathub\tenabled\n'
            if command[:3] == ['flatpak', 'update', '--appstream']:
                return ''
            if command[:2] == ['flatpak', 'remote-ls']:
                raise RuntimeError(summary_error('flathub', 'unknown'))
            raise AssertionError(command)

        stats = {'remotes_total': 0, 'remotes_failed': 0}
        with mock.patch.object(spaced_update, 'run_capture', run_capture), \
                mock.patch.object(spaced_update, 'flatpak_available', return_value=True):
            warnings = []
            spaced_update.enumerate_flatpak(warnings=warnings, stats=stats)
        self.assertTrue(any('flathub' in w for w in warnings))
        self.assertEqual(stats['remotes_failed'], 1)
        self.assertEqual(stats['remotes_total'], 1)


if __name__ == '__main__':
    unittest.main()