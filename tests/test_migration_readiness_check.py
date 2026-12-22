"""Issue #417: read-only migration readiness checker.

The checker reports what moving a Devuan/Debian/Ubuntu-derivative install to
Spaced would change: sources, packages added and removed, and the init system.
These cases point the shipped tool at throwaway --os-release, --root, apt
source and dpkg status fixtures, so this machine's real /etc, /proc, /usr/bin
and package files are never consulted or changed.
"""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import unittest.mock

ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / "overlays/usr/lib/spaced-linux/spaced-migration-check"

OS_RELEASES = {
    "devuan": 'PRETTY_NAME="Devuan GNU/Linux 5 (chimaera)"\n'
              'NAME="Devuan"\nVERSION_ID="5.0"\nID=devuan\nID_LIKE=debian\n',
    "debian": 'PRETTY_NAME="Debian GNU/Linux 12 (bookworm)"\n'
              'NAME="Debian GNU/Linux"\nVERSION_ID="12"\nID=debian\n',
    "ubuntu": 'PRETTY_NAME="Ubuntu 24.04.1 LTS"\n'
              'NAME="Ubuntu"\nVERSION_ID="24.04"\nID=ubuntu\nID_LIKE=debian\n',
    "mint": 'PRETTY_NAME="Linux Mint 22.1"\n'
            'NAME="Linux Mint"\nVERSION_ID="22.1"\nID=linuxmint\nID_LIKE="ubuntu debian"\n',
    # MX Linux says ID=debian; only the name and its own repository give it away.
    "mx": 'PRETTY_NAME="MX 25 Infinity"\n'
          'NAME="MX"\nVERSION_ID="25"\nID=debian\n',
    "spaced": 'PRETTY_NAME="Spaced Linux 11.26.3"\n'
              'NAME="Spaced Linux"\nVERSION_ID="11.26.3"\nID=spaced\nID_LIKE=debian\n',
    "gentoo": 'NAME="Gentoo"\nID=gentoo\nVERSION_ID="2.17"\n',
}

SOURCES = {
    "devuan": [("sources.list", "deb http://deb.devuan.org/merged chimaera main contrib\n")],
    "debian": [("sources.list", "deb http://deb.debian.org/debian bookworm main contrib\n")],
    "ubuntu": [("sources.list", "deb http://archive.ubuntu.com/ubuntu noble main restricted\n",),
               ("sources.list.d/motion.list",
                "deb http://ppa.launchpad.net/ubuntu-motion/ubuntu noble main\n")],
    "mint": [("sources.list", "deb http://archive.ubuntu.com/ubuntu noble main\n",),
             ("sources.list.d/official-package-repositories.list",
              "deb http://packages.linuxmint.com uma main upstream import\n")],
    "mx": [("sources.list.d/debian.list",
            "deb http://deb.debian.org/debian trixie main contrib non-free\n"
            "deb http://security.debian.org/debian-security trixie-security main\n"),
           ("sources.list.d/mx.list",
            "deb http://mxrepo.com/mx/repo/ trixie main non-free\n"
            "#deb http://mxrepo.com/mx/testrepo/ trixie test\n"),
           ("sources.list.d/brave-browser-release.list",
            "deb [arch=amd64] https://brave-browser-apt-release.s3.brave.com/ stable main\n")],
    "spaced": [("sources.list.d/spaced-apt.list",
                "deb [signed-by=/usr/share/keyrings/spaced-archive-keyring.gpg] "
                "https://crhy.github.io/spaced-apt spaced main\n")],
}

# Origins as the real repositories declare them (read 2026-12-22).
ORIGINS = {
    "mxrepo.com_mx_repo_dists_trixie": "MX repository",
    "brave-browser-apt-release.s3.brave.com_dists_stable": "Brave Software",
    "ppa.launchpad.net_ubuntu-motion_ubuntu_dists_noble": "LP-PPA-ubuntu-motion",
    "download.docker.com_linux_debian_dists_trixie": "Docker",
    "developer.download.nvidia.com_cuda_x86%5f64_dists_stable": "NVIDIA",
    "mirror.example.org_pub_debian_dists_trixie": "Debian",
    "mirror.example.org_linuxmint_packages_dists_zena": "linuxmint",
}

DPKG_STATUS = {
    "devuan": ["sysvinit-core", "firefox"],
    "debian": ["systemd", "systemd-sysv", "firefox"],
    "ubuntu": ["systemd", "systemd-sysv", "systemd-standalone-sysusers", "firefox"],
    "mint": ["systemd", "systemd-sysv", "firefox"],
}


def dpkg_status_text(names):
    stanzas = []
    for name in names:
        stanzas.append(f"Package: {name}\nStatus: install ok installed\n")
    return "\n".join(stanzas) + "\n"


def make_fixture(case, distro, with_apt=True, with_init=True, init="sysvinit"):
    root = case / distro / "root"
    (root / "etc").mkdir(parents=True)
    (root / "etc/os-release").write_text(OS_RELEASES[distro], encoding="utf-8")
    if with_init:
        (root / "proc/1").mkdir(parents=True)
        (root / "proc/1/comm").write_text(
            "systemd\n" if init == "systemd" else "init\n", encoding="utf-8")
        if init != "systemd":
            (root / "etc/inittab").write_text("id:3:initdefault:\n", encoding="utf-8")
    if with_apt:
        (root / "usr/bin").mkdir(parents=True)
        for name in ("apt", "apt-get", "dpkg", "mate-session"):
            (root / "usr/bin" / name).write_text("", encoding="utf-8")
    lists = root / "var/lib/apt/lists"
    lists.mkdir(parents=True)
    for name, origin in ORIGINS.items():
        (lists / f"{name}_InRelease").write_text(
            f"-----BEGIN PGP SIGNED MESSAGE-----\nOrigin: {origin}\nLabel: x\n", encoding="utf-8")
    for rel, text in SOURCES.get(distro, ()):
        path = root / "etc/apt" / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    if distro in DPKG_STATUS:
        status = root / "var/lib/dpkg"
        status.mkdir(parents=True, exist_ok=True)
        (status / "status").write_text(dpkg_status_text(DPKG_STATUS[distro]),
                                       encoding="utf-8")
    return root


class MigrationReadinessTests(unittest.TestCase):
    def run_check(self, distro, with_apt=True, with_init=True, init="sysvinit"):
        with tempfile.TemporaryDirectory() as temp:
            temp = Path(temp)
            case = temp / distro
            root = make_fixture(case, distro, with_apt=with_apt,
                                with_init=with_init, init=init)
            before = self.snapshot(temp)
            env = {key: value for key, value in os.environ.items()
                   if key not in ("DISPLAY", "XDG_CURRENT_DESKTOP")}
            result = subprocess.run(
                [sys.executable, str(TOOL),
                 "--os-release", str(root / "etc/os-release"), "--root", str(root)],
                cwd=str(case), env=env, text=True, capture_output=True, timeout=60)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(before, self.snapshot(temp))
            return result.stdout

    @staticmethod
    def snapshot(temp):
        return sorted((str(path.relative_to(temp)), path.stat().st_mtime_ns)
                      for path in temp.rglob("*"))

    def test_devuan_fixture_is_migratable(self):
        report = self.run_check("devuan")
        self.assertIn("verdict: migratable", report)
        self.assertIn("distro: Devuan GNU/Linux 5 (chimaera) [id=devuan version=5.0]", report)
        self.assertIn("init: sysvinit (supported)", report)
        self.assertIn("packages: apt (apt/dpkg found)", report)

    def test_debian_fixture_is_migratable(self):
        report = self.run_check("debian")
        self.assertIn("verdict: migratable", report)
        self.assertIn("[id=debian version=12]", report)
        self.assertIn("removed: systemd, systemd-sysv", report)

    def test_ubuntu_fixture_is_migratable(self):
        report = self.run_check("ubuntu")
        self.assertIn("verdict: migratable", report)
        self.assertIn("[id=ubuntu version=24.04]", report)
        self.assertIn("desktop: MATE", report)

    def test_mint_fixture_is_migratable(self):
        report = self.run_check("mint")
        self.assertIn("verdict: migratable", report)
        self.assertIn("[id=linuxmint version=22.1]", report)
        self.assertIn("removed: systemd, systemd-sysv", report)

    def test_ubuntu_systemd_host_is_not_migratable_in_place(self):
        report = self.run_check("ubuntu", init="systemd")
        self.assertIn("init: systemd (Spaced never converts a systemd host in place)", report)
        self.assertIn("verdict: not-migratable-in-place", report)
        self.assertIn("fresh Spaced install", report)
        self.assertIn("/home", report)
        self.assertIn("left untouched", report)

    def test_sources_are_reported(self):
        report = self.run_check("devuan")
        self.assertIn("/etc/apt/sources.list: http://deb.devuan.org/merged", report)
        self.assertIn("Devuan Ceres (sysvinit) mirrors", report)
        self.assertIn("https://crhy.github.io/spaced-apt spaced main", report)
        ubuntu = self.run_check("ubuntu")
        self.assertIn("/etc/apt/sources.list.d/motion.list: http://ppa.launchpad.net/ubuntu-motion/ubuntu",
                      ubuntu)

    def test_distro_repositories_are_marked_as_replaced_and_others_as_kept(self):
        # loonylion on #417: mx.list was listed like any third-party file.
        report = self.run_check("mx")
        for uri, name in (("http://deb.debian.org/debian", "Debian"),
                          ("http://security.debian.org/debian-security", "Debian"),
                          ("http://mxrepo.com/mx/repo", "MX Linux")):
            self.assertIn(f"    WILL BE DISABLED: {uri} ({name} distro repository)\n", report)
        self.assertIn("    kept: https://brave-browser-apt-release.s3.brave.com (third party: Brave Software)\n", report)
        self.assertNotIn("testrepo", report)

    def test_a_ppa_is_third_party_although_its_path_ends_in_ubuntu(self):
        report = self.run_check("ubuntu")
        self.assertIn("WILL BE DISABLED: http://archive.ubuntu.com/ubuntu (Ubuntu", report)
        self.assertIn("kept: http://ppa.launchpad.net/ubuntu-motion/ubuntu (third party: LP-PPA-ubuntu-motion)", report)

    def test_mirrors_are_recognised(self):
        lines = ("deb https://mirror.example.org/pub/debian trixie main\n"
                 "deb http://ftp.uk.debian.org/debian/ trixie main\n"
                 "deb http://mirror.example.org/linuxmint/packages zena main\n"
                 "deb http://de.archive.ubuntu.com/ubuntu noble main\n"
                 "deb http://developer.download.nvidia.com/cuda/x86_64 stable main\n"
                 "deb http://repo.example.org/debian-tools stable main\n"
                 "deb http://download.docker.com/linux/debian trixie stable\n")
        with unittest.mock.patch.dict(SOURCES, mx=[("sources.list", lines)]):
            report = self.run_check("mx")
        self.assertEqual(report.count("WILL BE DISABLED: "), 4, report)
        self.assertIn("kept: http://repo.example.org/debian-tools (third party? apt has no Release file", report)
        self.assertIn("kept: http://developer.download.nvidia.com/cuda/x86_64 (third party: NVIDIA)", report)
        self.assertIn("kept: http://download.docker.com/linux/debian (third party: Docker)", report)

    def test_a_spaced_system_is_told_nothing_will_be_disabled(self):
        self.assertNotIn("DISABLED", self.run_check("spaced"))

    def test_deb822_sources_are_reported(self):
        # The default format of Ubuntu 24.04 and Debian 13: no line starts with "deb".
        stanzas = ("Types: deb\nURIs: http://archive.ubuntu.com/ubuntu/ https://mirror.example/ubuntu\n"
                   "Suites: noble\nComponents: main\n\n"
                   "Enabled: no\nTypes: deb\nURIs: http://disabled.example/ubuntu\nSuites: noble\n")
        with unittest.mock.patch.dict(SOURCES, ubuntu=[("sources.list.d/ubuntu.sources", stanzas)]):
            report = self.run_check("ubuntu")
        self.assertIn("/etc/apt/sources.list.d/ubuntu.sources: "
                      "http://archive.ubuntu.com/ubuntu, https://mirror.example/ubuntu\n", report)

    def test_systemd_removals_and_kept_exceptions(self):
        report = self.run_check("ubuntu")
        self.assertIn("removed: systemd, systemd-sysv", report)
        self.assertIn("kept: systemd-standalone-sysusers", report)
        self.assertIn("added: spaced-meta", report)
        devuan = self.run_check("devuan")
        self.assertIn("removed: none (no systemd packages installed)", devuan)

    def test_spaced_fixture_is_already_spaced(self):
        report = self.run_check("spaced")
        self.assertIn("verdict: already-spaced", report)

    def test_unknown_id_fixture_is_not_supported(self):
        report = self.run_check("gentoo")
        self.assertIn("verdict: not-supported", report)
        self.assertIn("not a Devuan/Debian/Ubuntu derivative", report)

    def test_family_without_apt_is_not_supported(self):
        report = self.run_check("ubuntu", with_apt=False)
        self.assertIn("verdict: not-supported", report)


if __name__ == "__main__":
    unittest.main()