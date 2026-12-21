"""Issue #440 packaging: the statereason.py override must survive dpkg.

/usr/share/system-config-printer/statereason.py is a file owned by Debian's
system-config-printer-common, so the Spaced package that ships the corrected
copy can not simply take the path: dpkg would reject the install or a Debian
upgrade would silently restore the buggy file.  spaced-mate-default-settings
therefore diverts the Debian file to statereason.py.distrib in preinst and
removes the diversion in postrm.  This builds the package in a scratch
directory and checks the maintainer script pair, the staged wrapper, and
that no script mentions systemd.

Issue #441 uses the same mechanism for the Spaced-branded printer test
page: /usr/share/cups/data/default-testpage.pdf is owned by Debian's
cups-filters, so preinst diverts it to default-testpage.pdf.distrib and
postrm undiverts it.

Issue #495 uses it for the test-print banner too: /usr/share/cups/data/
testprint is owned by Debian's cups-filters and its Show line stamps a
text block over the Spaced page, so preinst diverts it to testprint.distrib
and the package ships a template-only banner; postrm undiverts it.

Issue #495 also uses the mechanism for the printer dialog module:
/usr/share/system-config-printer/printerproperties.py is owned by Debian's
system-config-printer-common, so preinst diverts it to
printerproperties.py.distrib and the Spaced thin override (which starts the
stall-watching helper on the "Print Test Page" click) owns the real path.
Issue #495 also uses it for the cups-browsed init script: /etc/init.d/cups-browsed
is owned by Debian's cups-browsed, and the memory-growth fix (glibc per-thread
arena heaps under the discovery churn) is an environment variable the init
script has to export, so preinst diverts it to cups-browsed.init.distrib and
the Spaced wrapper - which exports MALLOC_ARENA_MAX=1 and then execs the
diverted script - owns the real path. All five diverts ship in
spaced-mate-default-settings, so one package build checks all five pairs.
"""
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PKG = ROOT / 'packages/spaced-mate-default-settings'
WRAPPER = 'usr/share/system-config-printer/statereason.py'
DIVERTED = WRAPPER + '.distrib'
PRINTERPROPS = 'usr/share/system-config-printer/printerproperties.py'
PRINTERPROPS_DIVERTED = PRINTERPROPS + '.distrib'
TESTPAGE = 'usr/share/cups/data/default-testpage.pdf'
TESTPAGE_DIVERTED = TESTPAGE + '.distrib'
TESTPRINT = 'usr/share/cups/data/testprint'
TESTPRINT_DIVERTED = TESTPRINT + '.distrib'
CUPS_BROWSED_INIT = 'etc/init.d/cups-browsed'
CUPS_BROWSED_INIT_DIVERTED = 'usr/lib/spaced-linux/cups-browsed.init.distrib'


class PrinterStateReasonDiversionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if shutil.which('dpkg-deb') is None:
            raise unittest.SkipTest('dpkg-deb is not installed')
        cls._tmp = tempfile.TemporaryDirectory(prefix='divert-',
                                               dir=str(ROOT / 'build'))
        tmp = Path(cls._tmp.name)
        stage = tmp / 'pkg'
        shutil.copytree(PKG, stage)
        # The wrappers, test page and banner are staged from overlays/ by
        # build-local-packages.sh; stage them the same way so the scratch
        # build holds real package bytes. Every path DEBIAN/conffiles declares
        # must also be in the payload or dpkg-deb rejects the build, so stage
        # each declared conffile from overlays/ too (build-local-packages.sh
        # does the same via SETTINGS_PATHS).
        for staged in (WRAPPER, PRINTERPROPS, TESTPAGE, TESTPRINT, CUPS_BROWSED_INIT):
            subprocess.run(['cp', '-a', '--parents', staged, str(stage)],
                           cwd=ROOT / 'overlays', check=True)
        conffiles = PKG / 'DEBIAN' / 'conffiles'
        if conffiles.is_file():
            for line in conffiles.read_text().splitlines():
                entry = line.strip()
                if not entry or entry.startswith('#'):
                    continue
                subprocess.run(['cp', '-a', '--parents', entry.lstrip('/'), str(stage)],
                               cwd=ROOT / 'overlays', check=True)
        cls.deb = str(tmp / 'pkg.deb')
        subprocess.run(['dpkg-deb', '--build', str(stage), cls.deb],
                       check=True, capture_output=True)

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def assert_divert_pair(self, script, action, path=WRAPPER, diverted=DIVERTED):
        self.assertIn('dpkg-divert', script)
        self.assertIn('--package spaced-mate-default-settings', script)
        self.assertIn(f'--divert /{diverted}', script)
        self.assertIn(path, script)
        self.assertIn('--rename', script)
        self.assertIn(action, script)
        # Spaced is sysvinit-only (docs/notes/spaced-no-systemd.md).
        self.assertNotIn('systemd', script)

    def test_preinst_diverts_and_postrm_undiverts(self):
        self.assert_divert_pair((PKG / 'DEBIAN/preinst').read_text(), '--add')
        self.assert_divert_pair((PKG / 'DEBIAN/postrm').read_text(), '--remove')

    def test_preinst_diverts_testpage_and_postrm_undiverts(self):
        preinst = (PKG / 'DEBIAN/preinst').read_text()
        postrm = (PKG / 'DEBIAN/postrm').read_text()
        self.assert_divert_pair(preinst, '--add', TESTPAGE, TESTPAGE_DIVERTED)
        self.assert_divert_pair(postrm, '--remove', TESTPAGE, TESTPAGE_DIVERTED)

    def test_preinst_diverts_banner_and_postrm_undiverts(self):
        preinst = (PKG / 'DEBIAN/preinst').read_text()
        postrm = (PKG / 'DEBIAN/postrm').read_text()
        self.assert_divert_pair(preinst, '--add', TESTPRINT, TESTPRINT_DIVERTED)
        self.assert_divert_pair(postrm, '--remove', TESTPRINT, TESTPRINT_DIVERTED)

    def test_preinst_diverts_printerproperties_and_postrm_undiverts(self):
        # Issue #495: the printer dialog module the stall watcher hooks into.
        preinst = (PKG / 'DEBIAN/preinst').read_text()
        postrm = (PKG / 'DEBIAN/postrm').read_text()
        self.assert_divert_pair(preinst, '--add', PRINTERPROPS,
                                PRINTERPROPS_DIVERTED)
        self.assert_divert_pair(postrm, '--remove', PRINTERPROPS,
                                PRINTERPROPS_DIVERTED)

    def test_preinst_diverts_cups_browsed_init_and_postrm_undiverts(self):
        # Issue #495: the init script the arena-cap wrapper replaces.
        preinst = (PKG / 'DEBIAN/preinst').read_text()
        postrm = (PKG / 'DEBIAN/postrm').read_text()
        self.assert_divert_pair(preinst, '--add', CUPS_BROWSED_INIT,
                                CUPS_BROWSED_INIT_DIVERTED)
        self.assert_divert_pair(postrm, '--remove', CUPS_BROWSED_INIT,
                                CUPS_BROWSED_INIT_DIVERTED)

    def test_maintainer_scripts_are_executable(self):
        for script in ('preinst', 'postrm'):
            mode = (PKG / 'DEBIAN' / script).stat().st_mode
            self.assertTrue(mode & 0o100, f'DEBIAN/{script} must be executable')

    def test_build_settings_paths_stage_the_diverted_paths(self):
        script = (ROOT / 'scripts/iso/build-local-packages.sh').read_text()
        # The array is closed by a ')' at the start of a line; comments inside
        # it contain parentheses, so a [^)]* match would stop at the first one.
        paths = re.search(r'SETTINGS_PATHS=\((.*?)^\)', script, re.S | re.M).group(1)
        self.assertIn(WRAPPER, paths)
        self.assertIn(PRINTERPROPS, paths)
        self.assertIn(TESTPAGE, paths)
        self.assertIn(TESTPRINT, paths)
        self.assertIn(CUPS_BROWSED_INIT, paths)

    def test_built_package_ships_wrapper_and_scripts(self):
        listing = subprocess.run(['dpkg-deb', '-c', self.deb],
                                 check=True, capture_output=True,
                                 text=True).stdout
        self.assertIn('/' + WRAPPER, listing)
        self.assertIn('/' + PRINTERPROPS, listing)
        self.assertIn('/' + TESTPAGE, listing)
        self.assertIn('/' + TESTPRINT, listing)
        self.assertIn('/' + CUPS_BROWSED_INIT, listing)
        self.assertNotIn(DIVERTED, listing)  # the .distrib name is dpkg's job
        self.assertNotIn(PRINTERPROPS_DIVERTED, listing)
        self.assertNotIn(TESTPAGE_DIVERTED, listing)
        self.assertNotIn(TESTPRINT_DIVERTED, listing)
        self.assertNotIn(CUPS_BROWSED_INIT_DIVERTED, listing)
        ctrl = Path(self.deb).parent / 'ctrl'
        subprocess.run(['dpkg-deb', '-e', self.deb, str(ctrl)],
                       check=True, capture_output=True)
        self.assert_divert_pair((ctrl / 'preinst').read_text(), '--add')
        self.assert_divert_pair((ctrl / 'postrm').read_text(), '--remove')

    def test_wrapper_is_a_thin_override_not_a_full_copy(self):
        wrapper = (ROOT / 'overlays' / WRAPPER).read_text()
        # The diverted module is loaded, not duplicated: the wrapper keeps
        # Debian's future changes by importing it and replacing only the
        # classification and the printing wordings.
        self.assertIn('statereason.py.distrib', wrapper)
        self.assertIn('exec_module', wrapper)
        self.assertIn('StateReason.get_level =', wrapper)
        self.assertLess(len(wrapper.splitlines()), 130)

    def test_printerproperties_override_is_a_thin_override_not_a_full_copy(self):
        override = (ROOT / 'overlays' / PRINTERPROPS).read_text()
        # Same mechanism as statereason.py: the diverted Debian module is
        # loaded and only the Print Test Page handler is replaced, so the
        # stall watcher (issue #495) starts and Debian's future changes keep
        # applying.
        self.assertIn('printerproperties.py.distrib', override)
        self.assertIn('exec_module', override)
        self.assertIn('PrinterPropertiesDialog.on_btnPrintTestPage_clicked =',
                      override)
        self.assertLess(len(override.splitlines()), 130)

    def test_cups_browsed_init_wrapper_caps_the_arenas_and_delegates(self):
        wrapper = (ROOT / 'overlays' / CUPS_BROWSED_INIT).read_text()
        # Issue #495: the wrapper is not a copy of Debian's init script. It
        # keeps the LSB header so insserv still registers the service, caps
        # the glibc thread arenas (the daemon's memory growth under discovery
        # churn is per-thread arena heaps), and then execs the diverted
        # Debian script so future package updates keep working.
        self.assertIn('### BEGIN INIT INFO', wrapper)
        self.assertIn('# Provides:          cups-browsed', wrapper)
        self.assertIn('MALLOC_ARENA_MAX=1', wrapper)
        self.assertIn('export MALLOC_ARENA_MAX', wrapper)
        self.assertIn(CUPS_BROWSED_INIT_DIVERTED, wrapper)
        self.assertIn('exec "$REAL" "$@"', wrapper)
        self.assertLess(len(wrapper.splitlines()), 60)


if __name__ == '__main__':
    unittest.main()
