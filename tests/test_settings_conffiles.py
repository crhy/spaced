#!/usr/bin/env python3
"""Roadmap a08-06: the Spaced APT source file must be a declared conffile.

No Spaced package used to declare a conffile, so dpkg treated
``/etc/apt/sources.list.d/spaced-apt.list`` as an ordinary package file and the
next settings-package upgrade overwrote an administrator's mirror override (or
the testing-suite switch) without a word. The fix has two parts, asserted here:

1. ``packages/spaced-mate-default-settings/DEBIAN/conffiles`` declares the
   source file with an absolute path (dpkg-deb rejects a relative conffile
   name), so dpkg tracks it and keeps a locally edited copy on upgrade.
2. ``scripts/spaced-upgrade-testing.sh`` opts a machine into a testing
   repository through its OWN list file (``spaced-testing.list``) and never
   rewrites the package-owned ``spaced-apt.list``.

The upgrade behaviour is then exercised for real: a fixture package carrying the
repository's own conffiles declaration is installed into a throwaway dpkg root,
the conffile is edited, and a second version is installed with the same
``--force-confdef --force-confold`` the upgrade script uses. dpkg must keep the
administrator's copy (stashing the new one as ``.dpkg-dist``) rather than
clobbering it. dpkg runs inside a private user namespace so the test needs no
host root and touches no host state.

sysvinit-only project: nothing systemd here.
"""

import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PKG_DEBIAN = ROOT / "packages" / "spaced-mate-default-settings" / "DEBIAN"
CONFFILES = PKG_DEBIAN / "conffiles"
UPGRADE_SCRIPT = ROOT / "scripts" / "spaced-upgrade-testing.sh"
BUILD_SCRIPT = ROOT / "scripts" / "iso" / "build-local-packages.sh"

# The one APT client file an administrator is expected to edit.
SOURCE_CONFFILE = "/etc/apt/sources.list.d/spaced-apt.list"


def read(path):
    return path.read_text(encoding="utf-8")


class ConffilesDeclarationTests(unittest.TestCase):
    """The settings package must declare the source file a conffile."""

    def test_settings_package_ships_a_conffiles_file(self):
        self.assertTrue(CONFFILES.is_file(),
                        "spaced-mate-default-settings must declare DEBIAN/conffiles "
                        "so the APT source file survives an upgrade")

    def test_conffiles_declares_the_source_file_with_an_absolute_path(self):
        self.assertTrue(CONFFILES.is_file(), "DEBIAN/conffiles is missing")
        entries = [line.strip() for line in read(CONFFILES).splitlines()
                   if line.strip() and not line.lstrip().startswith("#")]
        self.assertIn(SOURCE_CONFFILE, entries,
                      "the APT source file must be listed as a conffile")
        for entry in entries:
            self.assertTrue(entry.startswith("/"),
                            f"dpkg-deb rejects a non-absolute conffile name: {entry}")

    def test_declared_conffile_is_actually_shipped_by_the_package(self):
        # The conffile only means something if the package ships the file, so
        # it must be one of the staged SETTINGS_PATHS overlay entries.
        self.assertTrue(CONFFILES.is_file(), "DEBIAN/conffiles is missing")
        shipped = {line.strip() for line in read(CONFFILES).splitlines()
                   if line.strip() and not line.lstrip().startswith("#")}
        settings_paths = set(re.findall(
            r"^\s+(etc/\S+|usr/\S+)", read(BUILD_SCRIPT), re.M))
        # SETTINGS_PATHS lists paths relative to the package root (no leading /).
        relative = {p.lstrip("/") for p in shipped}
        self.assertTrue(relative & settings_paths,
                        f"declared conffile(s) {sorted(shipped)} are not among "
                        "the SETTINGS_PATHS the settings package stages")


class UpgradeScriptUsesOwnListFileTests(unittest.TestCase):
    """spaced-upgrade-testing.sh must not rewrite the package-owned source."""

    def test_script_writes_its_own_list_file_not_the_owned_one(self):
        text = read(UPGRADE_SCRIPT)
        # The script must point its SOURCE at a dedicated testing list file.
        self.assertRegex(text, r"SOURCE=/etc/apt/sources\.list\.d/spaced-testing\.list",
                         "spaced-upgrade-testing.sh must write its own "
                         "spaced-testing.list, not overwrite the owned spaced-apt.list")
        # And it must no longer target the package-owned source file at all.
        self.assertNotIn("/etc/apt/sources.list.d/spaced-apt.list", text,
                         "the script must not write the package-owned spaced-apt.list")


SOURCE_REL = "etc/apt/sources.list.d/spaced-apt.list"


def _build_fixture_deb(deb_dir, version, source_line, conffiles_text):
    """Build a minimal .deb that ships the source conffile.

    The source conffile is always placed in the payload so the fixture can
    carry a version-specific copy. Every other path the repository's own
    conffiles declaration lists also gets a payload file, so the declaration
    stays valid no matter how many conffiles the package grows. ``conffiles_text``
    is written verbatim to DEBIAN/conffiles; an empty string means the package
    declares no conffiles (the pre-fix behaviour).
    """
    stage = tempfile.mkdtemp(prefix="conffile-pkg-")
    try:
        debian = os.path.join(stage, "DEBIAN")
        os.makedirs(debian)
        with open(os.path.join(debian, "control"), "w") as fh:
            fh.write(
                "Package: spacedconffixture\n"
                f"Version: {version}\n"
                "Architecture: all\n"
                "Maintainer: Spaced conffile test <test@spaced.lan>\n"
                "Description: conffile upgrade fixture\n")
        declared = [ln.strip() for ln in conffiles_text.splitlines() if ln.strip()]
        for entry in declared + ["/" + SOURCE_REL]:
            rel = entry.lstrip("/")
            path = os.path.join(stage, rel)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            content = source_line if rel == SOURCE_REL else "placeholder\n"
            with open(path, "w") as fh:
                fh.write(content if content.endswith("\n") else content + "\n")
        if conffiles_text:
            with open(os.path.join(debian, "conffiles"), "w") as fh:
                fh.write(conffiles_text if conffiles_text.endswith("\n")
                         else conffiles_text + "\n")
        os.chmod(debian, 0o755)
        deb = os.path.join(deb_dir, f"spacedconffixture_{version}_all.deb")
        subprocess.run(["dpkg-deb", "--root-owner-group", "--build", stage, deb],
                       check=True, stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL)
        return deb
    finally:
        shutil.rmtree(stage, ignore_errors=True)


class ConffileUpgradeBehaviourTests(unittest.TestCase):
    """A declared conffile survives an upgrade that edits it locally."""

    def setUp(self):
        self.work = tempfile.mkdtemp(prefix="conffile-upgrade-")
        self.root = os.path.join(self.work, "root")
        os.makedirs(os.path.join(self.root, "var", "lib", "dpkg"))
        # dpkg probes for these "expected programs"; stub them so the fixture
        # install needs neither the host's sbin nor a service manager.
        self.stub_bin = os.path.join(self.work, "bin")
        os.makedirs(self.stub_bin)
        for name in ("ldconfig", "start-stop-daemon"):
            stub = os.path.join(self.stub_bin, name)
            with open(stub, "w") as fh:
                fh.write("#!/bin/sh\nexit 0\n")
            os.chmod(stub, 0o755)

    def tearDown(self):
        shutil.rmtree(self.work, ignore_errors=True)

    def _dpkg(self, args):
        # Under the hermetic gate this test already runs as the mapped root, so
        # dpkg can act directly; run standalone it needs a private user namespace
        # to satisfy dpkg's superuser check without touching the host.
        if os.geteuid() == 0:
            cmd = ["dpkg", "--root", self.root, *args]
        else:
            cmd = ["unshare", "--user", "--map-root-user", "--mount",
                   "--propagation", "private",
                   "dpkg", "--root", self.root, *args]
        env = dict(os.environ)
        env["PATH"] = os.pathsep.join(
            [self.stub_bin, "/usr/bin", "/bin", "/usr/sbin", "/sbin"])
        return subprocess.run(cmd, capture_output=True, text=True, env=env)

    def test_declared_conffile_keeps_the_admin_edit_across_an_upgrade(self):
        conffiles_text = read(CONFFILES) if CONFFILES.is_file() else ""
        v1 = _build_fixture_deb(self.work, "1.0", "deb http://prod spaced main",
                                conffiles_text)
        v2 = _build_fixture_deb(self.work, "2.0", "deb http://newver spaced main",
                                conffiles_text)

        installed = self._dpkg(["--install", v1])
        self.assertEqual(installed.returncode, 0, installed.stderr)

        conffile = os.path.join(self.root, "etc", "apt", "sources.list.d",
                                "spaced-apt.list")
        self.assertTrue(os.path.isfile(conffile), "the conffile was not installed")
        # The administrator edits the source file (their mirror override).
        with open(conffile, "w") as fh:
            fh.write("deb http://my-mirror.example spaced main\n")

        upgraded = self._dpkg(["--install", "--force-confdef", "--force-confold", v2])
        self.assertEqual(upgraded.returncode, 0, upgraded.stderr)

        with open(conffile) as fh:
            kept = fh.read()
        self.assertEqual(
            kept, "deb http://my-mirror.example spaced main\n",
            "dpkg must keep the administrator's edited conffile on upgrade, "
            "not silently overwrite it with the package's new copy")
        # The package's new copy is preserved alongside for the admin to merge.
        self.assertTrue(
            os.path.isfile(conffile + ".dpkg-dist"),
            "dpkg should stash the distributor's updated conffile as .dpkg-dist")

    def test_undeclared_file_is_silently_overwritten(self):
        # The defect, stated as a control: with no conffiles declaration the
        # very same upgrade clobbers the administrator's edit. This is what the
        # pre-fix package did, and what the declaration above must prevent.
        v1 = _build_fixture_deb(self.work, "1.0", "deb http://prod spaced main", "")
        v2 = _build_fixture_deb(self.work, "2.0", "deb http://newver spaced main", "")
        self.assertEqual(self._dpkg(["--install", v1]).returncode, 0)

        conffile = os.path.join(self.root, "etc", "apt", "sources.list.d",
                                "spaced-apt.list")
        with open(conffile, "w") as fh:
            fh.write("deb http://my-mirror.example spaced main\n")
        self.assertEqual(
            self._dpkg(["--install", "--force-confdef", "--force-confold", v2]).returncode,
            0)

        with open(conffile) as fh:
            kept = fh.read()
        self.assertEqual(kept, "deb http://newver spaced main\n",
                         "without a conffiles declaration the package copy wins "
                         "and the admin edit is lost")


if __name__ == "__main__":
    unittest.main()