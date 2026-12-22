"""Package copyright checks for roadmap row a11 row 29.

An installed system had no copy of the licence the README states covers this
code, so the licence existed only in the source repository. Every Spaced
package now ships a DEP-5 copyright file under DEBIAN/copyright: the rhY
License 1.0 with its GPL-3-or-later fallback, and upstream artwork keeping
its own licence. Upstream artwork bytes are not touched by this row.

sysvinit-only project: nothing systemd here.
"""
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACKAGES = ROOT / "packages"


class PackageCopyrightTests(unittest.TestCase):
    def package_names(self):
        return sorted(p.parent.parent.name for p in PACKAGES.glob("*/DEBIAN/control"))

    def test_every_package_ships_a_copyright_file(self):
        names = self.package_names()
        self.assertTrue(names, "no packages found")
        for name in names:
            with self.subTest(package=name):
                copyright = PACKAGES / name / "DEBIAN/copyright"
                self.assertTrue(copyright.is_file(),
                                f"{name} ships no DEBIAN/copyright")

    def test_copyright_files_use_dep5_and_state_the_licence(self):
        for name in self.package_names():
            copyright = PACKAGES / name / "DEBIAN/copyright"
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


if __name__ == "__main__":
    unittest.main()