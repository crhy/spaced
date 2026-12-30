"""The build chroot installs every tool the package builds it runs check for.

The Brhysk build clones its fork with git; the chroot had no git, and the
release stopped in `make marco` (2026-12-30).
"""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHROOT = ROOT / "scripts/iso/build-marco-chroot.sh"
# Tools that come with the packages the chroot always installs or with every
# build-dep: build-essential, dpkg-dev, pkg-config, and the build systems.
BASE = {"dpkg-deb", "dpkg-shlibdeps", "dpkg-source", "dpkg-architecture",
        "dpkg-buildpackage", "pkg-config", "meson", "ninja", "make", "gcc",
        "cc", "autoreconf", "debuild", "fakeroot", "patch", "tar", "xz", "curl",
        "sha256sum", "python3"}


class ChrootToolsTests(unittest.TestCase):
    def test_every_checked_tool_is_installed_in_the_chroot(self):
        chroot = CHROOT.read_text(encoding="utf-8")
        install = re.search(r"apt-get install -y --no-install-recommends ([^\n]*\n[^\n]*)", chroot).group(1)
        for script in sorted(set(re.findall(r"/workspace/scripts/iso/(build-[\w-]+\.sh)", chroot))):
            text = (ROOT / "scripts/iso" / script).read_text(encoding="utf-8")
            match = re.search(r"for tool in ([^;]+); do", text)
            if not match:
                continue
            for tool in match.group(1).split():
                if tool in BASE:
                    continue
                with self.subTest(script=script, tool=tool):
                    self.assertIn(tool, install.split(), f"{script} needs {tool}")


if __name__ == "__main__":
    unittest.main()
