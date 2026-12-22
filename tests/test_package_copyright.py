"""Package copyright checks for roadmap row a11 row 29.

An installed system had no copy of the licence the README states covers this
code, so the licence existed only in the source repository. Every Spaced
package now ships a DEP-5 copyright file inside its package directory at
usr/share/doc/<package>/copyright, the path dpkg installs as
/usr/share/doc/<package>/copyright: the rhY License 1.0 with its
GPL-3-or-later fallback, and upstream artwork keeping its own licence. A file
under DEBIAN/ is a control-area file dpkg never installs. Upstream artwork
bytes are not touched by this row.

sysvinit-only project: nothing systemd here.
"""
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACKAGES = ROOT / "packages"


class PackageCopyrightTests(unittest.TestCase):
    def package_names(self):
        return sorted(p.parent.parent.name for p in PACKAGES.glob("*/DEBIAN/control"))

    def installed_copyright(self, name):
        return PACKAGES / name / "usr" / "share" / "doc" / name / "copyright"

    def test_every_package_ships_an_installed_copyright_file(self):
        names = self.package_names()
        self.assertTrue(names, "no packages found")
        installed = set()
        for name in names:
            with self.subTest(package=name):
                copyright = self.installed_copyright(name)
                self.assertTrue(copyright.is_file(),
                                f"{name} ships no usr/share/doc/{name}/copyright")
                self.assertFalse((PACKAGES / name / "DEBIAN" / "copyright").exists(),
                                 f"{name} keeps DEBIAN/copyright, a control file dpkg never installs")
                installed.add(f"/usr/share/doc/{name}/copyright")
        self.assertEqual(len(installed), len(names),
                         "two packages own the same installed copyright path")

    def test_copyright_files_use_dep5_and_state_the_licence(self):
        for name in self.package_names():
            copyright = self.installed_copyright(name)
            if not copyright.is_file():
                continue
            text = copyright.read_text(encoding="utf-8")
            with self.subTest(package=name):
                self.assertTrue(text.startswith("Format:"),
                                f"{name}: copyright is not DEP-5")
                self.assertIn("rhY License 1.0", text,
                              f"{name}: copyright does not state the rhY License 1.0")
                self.assertIn("rhY Thornton", text,
                              f"{name}: copyright holder is missing")
                self.assertIn("GNU General Public", text,
                              f"{name}: the GPL fallback is missing")
                self.assertIn("version 3", text,
                              f"{name}: the GPL fallback version is missing")

    def test_built_package_installs_the_copyright_file(self):
        # spaced-nm-focus is a plain package: build-local-packages.sh stages it
        # straight from packages/<name>, so the directory itself is what dpkg
        # packages. A DEBIAN/copyright would vanish from the .deb; the payload
        # path must appear in the built archive.
        with tempfile.TemporaryDirectory() as tmp:
            deb = Path(tmp) / "spaced-nm-focus.deb"
            subprocess.run(["dpkg-deb", "--root-owner-group", "-b",
                            str(PACKAGES / "spaced-nm-focus"), str(deb)],
                           check=True, capture_output=True, text=True)
            listing = subprocess.run(["dpkg-deb", "-c", str(deb)],
                                     check=True, capture_output=True, text=True).stdout
            self.assertIn("./usr/share/doc/spaced-nm-focus/copyright", listing,
                          "the built spaced-nm-focus deb does not install its copyright")


if __name__ == "__main__":
    unittest.main()