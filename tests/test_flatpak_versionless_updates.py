"""Flatpak refs with no version must still receive updates (12.26).

Many Flatpak runtimes carry no version at all - Locale, Codecs and GL
extension runtimes (org.blender.Blender.Codecs, org.freedesktop.Platform.GL.*,
*.Locale) - so the version comparison of crhy/spacedupdate#16 can never decide
them, and after q11 they were never offered: 34 of 72 runtimes on bigboy carry
no version, security fixes included. Spaced Update must fall back to flatpak's
own commit-based update query (``flatpak remote-ls --updates``) for refs whose
version is unknown on either side, while keeping #16's guarantee: an equal or
older build is never offered.

No network and no real flatpak: run_capture is mocked with this machine's
exact answers - one system installation with flathub, a versionless runtime
that flatpak lists as updatable (flatpak 1.18.6 prints two fields, no version
column), a versioned app whose remote version is equal, and a versioned app
whose remote version is newer.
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
        'spaced_update_fp_versionless',
        ROOT / 'overlays/usr/lib/spaced-linux/spaced-update.py')
    spaced_update = importlib.util.module_from_spec(_spec)
    _spec.loader.exec_module(spaced_update)
except Exception:
    # Only a missing PyGObject skips these tests; any other error in
    # spaced-update.py (even a typo) must fail them, never hide them.
    if importlib.util.find_spec('gi') is not None:
        raise
    spaced_update = None


DISPLAY = (
    'org.blender.Blender.Codecs\tsystem\torg.blender.Blender.Codecs/x86_64/stable\tCodecs\n'
    'io.github.crhy.SpacedBazaar\tsystem\tapp/io.github.crhy.SpacedBazaar/x86_64/master\tSpacedBazaar\n'
    'io.github.crhy.NewerApp\tsystem\tapp/io.github.crhy.NewerApp/x86_64/master\tNewerApp\n'
)

# `flatpak list --columns=application,branch,version`: a versionless runtime
# has no version column at all.
INSTALLED = (
    'org.blender.Blender.Codecs\tstable\n'
    'io.github.crhy.SpacedBazaar\tmaster\t0.1.15\n'
    'io.github.crhy.NewerApp\tmaster\t0.1.14\n'
)

REMOTE_VERSIONS = (
    'io.github.crhy.SpacedBazaar\tmaster\t0.1.15\n'
    'io.github.crhy.NewerApp\tmaster\t0.1.15\n'
)

# `flatpak remote-ls --updates --columns=ref`: flatpak's own commit-based
# answer. NewerApp is deliberately absent - its offer must come from the
# version comparison, not from this listing.
UPDATE_REFS = (
    'runtime/org.blender.Blender.Codecs/x86_64/stable\n'
)

ALL_VERSIONED_DISPLAY = (
    'io.github.crhy.SpacedBazaar\tsystem\tapp/io.github.crhy.SpacedBazaar/x86_64/master\tSpacedBazaar\n'
    'io.github.crhy.NewerApp\tsystem\tapp/io.github.crhy.NewerApp/x86_64/master\tNewerApp\n'
)

ALL_VERSIONED_INSTALLED = (
    'io.github.crhy.SpacedBazaar\tmaster\t0.1.15\n'
    'io.github.crhy.NewerApp\tmaster\t0.1.14\n'
)


@unittest.skipIf(spaced_update is None, 'needs PyGObject/GTK')
class FlatpakVersionlessUpdatesTests(unittest.TestCase):
    def fake(self, display=DISPLAY, installed=INSTALLED, updates_fail=False):
        calls = []

        def run_capture(command, timeout=60):
            calls.append(command)
            if command[:2] == ['flatpak', 'list'] and '--columns=application,installation,ref,name,origin' in command:
                return display
            if command[:2] == ['flatpak', 'list'] and '--columns=application,branch,version' in command:
                return installed
            if command[:2] == ['flatpak', 'remotes']:
                return 'flathub\tenabled\n'
            if command[:3] == ['flatpak', 'update', '--appstream']:
                return ''
            if command[2:3] == ['--updates']:
                if updates_fail:
                    raise RuntimeError('offline')
                return UPDATE_REFS
            if command[:2] == ['flatpak', 'remote-ls']:
                return REMOTE_VERSIONS
            raise AssertionError(command)
        return calls, run_capture

    def enumerate_with(self, display=DISPLAY, installed=INSTALLED,
                       updates_fail=False, warnings=None):
        calls, fake = self.fake(display, installed, updates_fail)
        with mock.patch.object(spaced_update, 'run_capture', fake), \
                mock.patch.object(spaced_update, 'flatpak_available', return_value=True):
            items = spaced_update.enumerate_flatpak(warnings=warnings)
        return calls, items

    def test_versionless_runtime_listed_by_flatpak_is_offered(self):
        # The versionless runtime cannot be compared; flatpak's own --updates
        # listing is the signal, and its ref is offered with the installed ref
        # handed to the helper unchanged.
        calls, items = self.enumerate_with()
        self.assertEqual({(i['scope'], i['name']) for i in items},
                         {('system', 'org.blender.Blender.Codecs'),
                          ('system', 'io.github.crhy.NewerApp')})
        codecs = next(i for i in items if i['name'] == 'org.blender.Blender.Codecs')
        self.assertEqual(codecs['ref'], 'org.blender.Blender.Codecs/x86_64/stable')
        self.assertIn(['flatpak', 'remote-ls', '--updates', '--all',
                       '--system', '--columns=ref'], calls)

    def test_equal_version_is_not_offered(self):
        # crhy/spacedupdate#16 kept: an equal remote version is not an update,
        # even in an installation where flatpak's --updates query ran.
        _calls, items = self.enumerate_with()
        self.assertNotIn('io.github.crhy.SpacedBazaar', [i['name'] for i in items])

    def test_newer_version_is_offered_without_the_updates_listing(self):
        # crhy/spacedupdate#16 kept: the newer remote version is offered by the
        # version comparison alone; NewerApp is absent from UPDATE_REFS.
        _calls, items = self.enumerate_with()
        self.assertIn('io.github.crhy.NewerApp', [i['name'] for i in items])

    def test_failing_updates_query_warns_but_versioned_update_still_offered(self):
        warnings = []
        _calls, items = self.enumerate_with(updates_fail=True, warnings=warnings)
        self.assertEqual({(i['scope'], i['name']) for i in items},
                         {('system', 'io.github.crhy.NewerApp')})
        self.assertTrue(any('system' in w for w in warnings))

    def test_no_updates_query_when_every_version_is_known(self):
        # With every installed ref and remote ref versioned, the comparison
        # decides everything: flatpak's --updates query is not issued at all,
        # so the call sequence the q11 tests assert is unchanged.
        calls, items = self.enumerate_with(display=ALL_VERSIONED_DISPLAY,
                                           installed=ALL_VERSIONED_INSTALLED)
        self.assertFalse(any('--updates' in c for c in calls))
        self.assertEqual({(i['scope'], i['name']) for i in items},
                         {('system', 'io.github.crhy.NewerApp')})


if __name__ == '__main__':
    unittest.main()