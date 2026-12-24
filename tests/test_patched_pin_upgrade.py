#!/usr/bin/env python3
"""Issue #601: the pin keeps a repaired package when Devuan offers a newer one.

A private apt root (the pattern of scripts/test-upgrade-packages.sh, never the
host's) holds two repositories: a fake Devuan ceres offering compiz 2:0.8.18-10,
mate-panel 1.28.1 and a harmless package 1.0, and the Spaced repository offering
the rebuilt compiz 2:0.8.18-9+spaced12.26.4 and mate-panel 1.27.1-6+spaced12.26.4
under the Origin the pin file matches ("Spaced Linux", the real Release file's
Origin). With overlays/etc/apt/preferences.d in place, `apt-get -s full-upgrade`
on a Spaced system keeps our compiz and panel, takes the harmless one, and does
not end in "held broken packages" or remove anything. With the Debian mate-panel
1.27.1-6 installed (as on bigboy), ours installs over it.

The control run without the pin file shows the repair being lost: Devuan's
newer compiz and mate-panel become the candidates.
"""
import hashlib
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PREFERENCES = ROOT / "overlays/etc/apt/preferences.d"

OUR_COMPIZ = "2:0.8.18-9+spaced12.26.4"
OUR_PANEL = "1.27.1-6+spaced12.26.4"
DEVUAN_COMPIZ = "2:0.8.18-10"
DEVUAN_PANEL = "1.28.1"
DEBIAN_PANEL = "1.27.1-6"
DEBIAN_PANEL_SET = ("mate-panel", "libmate-panel-applet-4-1",
                    "mate-panel-common", "gir1.2-matepanelapplet-4.0")
OUR_COMPIS_SET = ("compiz", "compiz-core", "libdecoration0t64")
OUR_PANEL_SET = ("mate-panel", "libmate-panel-applet-4-1",
                 "mate-panel-common", "gir1.2-matepanelapplet-4.0")


def stanza(package, version, depends=None, source=None):
    # apt 3.x only resolves a download source for index entries that carry
    # hashes and a size (apt-pkg/acquire-item.cc), so the fixtures need them.
    data = f"{package} {version}\n".encode("utf-8")
    lines = [f"Package: {package}", f"Version: {version}",
             "Architecture: amd64",
             f"Filename: pool/{package}_{version}_amd64.deb",
             f"Size: {len(data)}",
             f"MD5sum: {hashlib.md5(data).hexdigest()}",
             f"SHA256: {hashlib.sha256(data).hexdigest()}"]
    if source:
        lines.append(f"Source: {source}")
    if depends:
        lines.append(f"Depends: {depends}")
    lines.append("Maintainer: Spaced test <test@spaced.lan>")
    lines.append("Description: fixture package")
    return "\n".join(lines) + "\n\n"


def write_packages(directory, suite, stanzas, origin):
    dist = directory / "dists" / suite
    target = dist / "main/binary-amd64"
    target.mkdir(parents=True, exist_ok=True)
    packages = "".join(stanzas)
    (target / "Packages").write_text(packages, encoding="utf-8")
    # The real spaced-apt signs a Release whose Origin the pin matches; the
    # fake repos carry the same field unsigned (trusted=yes in sources.list).
    raw = packages.encode("utf-8")
    (dist / "Release").write_text(
        f"Origin: {origin}\n"
        f"Label: {origin} fixture repository\n"
        f"Suite: {suite}\n"
        f"Codename: {suite}\n"
        "Architectures: amd64\n"
        "Components: main\n"
        "Date: Thu, 24 Dec 2026 00:00:00 UTC\n"
        f"MD5Sum: {hashlib.md5(raw).hexdigest()} {len(raw)} main/binary-amd64/Packages\n"
        f"SHA256: {hashlib.sha256(raw).hexdigest()} {len(raw)} main/binary-amd64/Packages\n"
        "Description: issue 601 fixture\n",
        encoding="utf-8")


def status_entry(package, version):
    return (f"Package: {package}\n"
            "Status: install ok installed\n"
            f"Version: {version}\n"
            "Architecture: amd64\n"
            "Maintainer: Spaced test <test@spaced.lan>\n"
            "Description: fixture package\n\n")


class PinUpgradeTests(unittest.TestCase):

    def setUp(self):
        self.work = Path(tempfile.mkdtemp(prefix="patched-pin-"))
        self.devuan = self.work / "devuan"
        self.spaced = self.work / "spaced"
        write_packages(self.devuan, "ceres", [
            stanza("compiz", DEVUAN_COMPIZ),
            stanza("compiz-core", DEVUAN_COMPIZ),
            stanza("libdecoration0t64", DEVUAN_COMPIZ),
            stanza("mate-panel", DEVUAN_PANEL),
            stanza("libmate-panel-applet-4-1", DEVUAN_PANEL),
            stanza("mate-panel-common", DEVUAN_PANEL),
            stanza("gir1.2-matepanelapplet-4.0", DEVUAN_PANEL),
            stanza("spaced-harmless", "1.0"),
        ], "Devuan")
        write_packages(self.spaced, "spaced", [
            stanza("compiz", OUR_COMPIZ,
                   depends=f"compiz-core (= {OUR_COMPIZ})"),
            stanza("compiz-core", OUR_COMPIZ,
                   depends=f"libdecoration0t64 (= {OUR_COMPIZ})", source="compiz"),
            stanza("libdecoration0t64", OUR_COMPIZ, source="compiz"),
            stanza("mate-panel", OUR_PANEL,
                   depends=(f"libmate-panel-applet-4-1 (= {OUR_PANEL}), "
                            f"mate-panel-common (= {OUR_PANEL})")),
            stanza("libmate-panel-applet-4-1", OUR_PANEL, source="mate-panel"),
            stanza("mate-panel-common", OUR_PANEL, source="mate-panel"),
            stanza("gir1.2-matepanelapplet-4.0", OUR_PANEL,
                   source="mate-panel"),
        ], "Spaced Linux")
        state = self.work / "state"
        (state / "lists/partial").mkdir(parents=True)
        (state / "archives/partial").mkdir(parents=True)
        (state / "status").write_text("", encoding="utf-8")
        (self.work / "sources.list").write_text(
            f"deb [trusted=yes] file://{self.devuan} ceres main\n"
            f"deb [trusted=yes] file://{self.spaced} spaced main\n",
            encoding="utf-8")
        (self.work / "empty").mkdir()
        self.apt_conf = self.work / "apt.conf"
        self.sandbox_user = "root" if os.geteuid() == 0 else str(os.getuid())
        self.write_conf(PREFERENCES)
        self.env = dict(os.environ)
        self.env["APT_CONFIG"] = str(self.apt_conf)
        self.apt("update")

    def tearDown(self):
        shutil.rmtree(self.work, ignore_errors=True)

    def write_conf(self, preferences):
        self.apt_conf.write_text(
            'Dir::Etc::main "/dev/null";\n'
            f'Dir::Etc::parts "{self.work}/empty";\n'
            f'Dir::Etc::sourcelist "{self.work}/sources.list";\n'
            f'Dir::Etc::sourceparts "{self.work}/empty";\n'
            'Dir::Etc::preferences "/dev/null";\n'
            f'Dir::Etc::preferencesparts "{preferences}";\n'
            f'Dir::State "{self.work}/state";\n'
            f'Dir::State::status "{self.work}/state/status";\n'
            f'Dir::State::lists "{self.work}/state/lists";\n'
            f'Dir::Cache "{self.work}/state";\n'
            f'Dir::Cache::archives "{self.work}/state/archives";\n'
            'Dir::Cache::pkgcache "";\n'
            'Dir::Cache::srcpkgcache "";\n'
            'APT::Architecture "amd64";\n'
            'APT::Architectures { "amd64"; };\n'
            f'APT::Sandbox::User "{self.sandbox_user}";\n'
            'APT::Install-Recommends "false";\n'
            'Acquire::Retries "0";\n', encoding="utf-8")

    def apt(self, *args):
        return subprocess.run(["apt-get", *args], env=self.env,
                              capture_output=True, text=True)

    def install_baseline(self, packages):
        """packages: {name: version} installed before the upgrade."""
        (self.work / "state/status").write_text(
            "".join(status_entry(name, version)
                    for name, version in packages.items()),
            encoding="utf-8")
        self.apt("update")

    def full_upgrade(self):
        result = self.apt("-s", "full-upgrade")
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    @staticmethod
    def planned_version(plan, package):
        """The version apt plans for a package. apt 3.x plans
        'Inst pkg [old-version] (new-version origin:suite [arch])'; the new
        version is the first word inside the parentheses."""
        match = re.search(rf"^Inst {re.escape(package)}(?: .*)?$", plan, re.M)
        if not match:
            return None
        parens = re.search(r"\((\S+)", match.group(0))
        return parens.group(1) if parens else None

    def candidates(self, *packages):
        """apt-cache policy: {package: candidate version}."""
        result = subprocess.run(["apt-cache", "policy", *packages],
                                env=self.env, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        found = {}
        package = None
        for line in result.stdout.splitlines():
            if line and not line.startswith(" "):
                package = line.rstrip(":")
            elif line.startswith("  Candidate: ") and package:
                found[package] = line.split(": ", 1)[1].strip()
        return found

    def test_spaced_system_keeps_its_repairs_and_takes_the_harmless_one(self):
        self.install_baseline({**{name: OUR_COMPIZ for name in OUR_COMPIS_SET},
                               **{name: OUR_PANEL for name in OUR_PANEL_SET},
                               "spaced-harmless": "0.9"})
        candidates = self.candidates(*OUR_COMPIS_SET, *OUR_PANEL_SET,
                                     "spaced-harmless")
        for name in OUR_COMPIS_SET:
            self.assertEqual(candidates[name], OUR_COMPIZ,
                             f"Devuan's newer {name} became the candidate: "
                             "the repaired build is replaced")
        for name in OUR_PANEL_SET:
            self.assertEqual(candidates[name], OUR_PANEL,
                             f"Devuan's newer {name} became the candidate: "
                             "the repaired build is replaced")
        self.assertEqual(candidates["spaced-harmless"], "1.0")
        plan = self.full_upgrade()
        self.assertNotIn("held broken packages", plan)
        self.assertNotRegex(plan, r"^Remv ", "the upgrade removes something")
        for name in (*OUR_COMPIS_SET, *OUR_PANEL_SET):
            planned = self.planned_version(plan, name)
            self.assertIn(planned, (None, OUR_COMPIZ if name in OUR_COMPIS_SET
                                    else OUR_PANEL),
                          f"{name} was upgraded off the repaired build")
        self.assertEqual(self.planned_version(plan, "spaced-harmless"), "1.0",
                         "the harmless package must still be taken")

    def test_debian_mate_panel_is_upgraded_over_by_ours(self):
        baseline = {name: DEBIAN_PANEL for name in DEBIAN_PANEL_SET}
        baseline.update({name: OUR_COMPIZ for name in OUR_COMPIS_SET})
        baseline["spaced-harmless"] = "0.9"
        self.install_baseline(baseline)
        plan = self.full_upgrade()
        self.assertNotIn("held broken packages", plan)
        for name in DEBIAN_PANEL_SET:
            self.assertEqual(self.planned_version(plan, name), OUR_PANEL,
                             f"the installed Debian {name} was not replaced "
                             "by the repaired build")

    def test_control_without_the_pin_loses_the_repairs(self):
        self.install_baseline({**{name: OUR_COMPIZ for name in OUR_COMPIS_SET},
                               **{name: OUR_PANEL for name in OUR_PANEL_SET},
                               "spaced-harmless": "0.9"})
        empty = self.work / "no-pins"
        empty.mkdir()
        self.write_conf(empty)
        self.apt("update")
        plan = self.full_upgrade()
        self.assertEqual(self.planned_version(plan, "compiz"), DEVUAN_COMPIZ,
                         "control: without the pin, Devuan's newer compiz "
                         "is the candidate — the repair is lost")
        self.assertEqual(self.planned_version(plan, "mate-panel"), DEVUAN_PANEL)


if __name__ == "__main__":
    unittest.main()