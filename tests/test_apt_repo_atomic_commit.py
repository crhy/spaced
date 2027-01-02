"""a08-07: repository writes must be staged until every step can still fail.

scripts/build-apt-repo.sh and scripts/publish-apt-package.sh used to copy the
new .deb files (and, for the full build, the component sources) straight into
the output tree before the indexes were generated and signed. A later failure
then left unpublished files behind that the immutability guard refuses to
publish again, forcing a manual delete or a wasted version number.

Both scripts now stage those copies in their work directory, generate and sign
the metadata from the staged tree, and move the staged files into the output
tree only in the final commit step. These tests drive both scripts with an
offline fixture - dummy component debs and sources, local Welcome/Monitor/
flatpakrepo overrides and the real cached amdgpu-top - and inject a failure
after the staging point: the repository must be byte-identical afterwards.

The fixture never touches the network. Signing needs the pinned archive key's
secret key in the caller's GNUPGHOME (the key the shipped keyring carries);
without it, or without the cached amdgpu-top artifact, the tests skip. The
dummy .dsc fixtures are intentionally not clearsigned: apt-ftparchive sources
skips them with a non-fatal parse error, which keeps the fixture offline and
byte-stable. sysvinit-only project: nothing systemd here.
"""

import base64
import hashlib
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
BUILD_SCRIPT = REPO_ROOT / "scripts" / "build-apt-repo.sh"
PUBLISH_SCRIPT = REPO_ROOT / "scripts" / "publish-apt-package.sh"
SIGNING_KEY = "6C16F77C2DAE19D262CFD9F0CC05F885576EBB05"
GITHUB_REPO_URL = "https://crhy.github.io/spacedbazaar/flatpak-repo/"
AMDGPU_TOP_CACHE = REPO_ROOT / "build/cache/external-artifacts/amdgpu-top_0.11.5-1_amd64.deb"
AMDGPU_TOP_SHA256 = "4c35d39d6ce6e60cdd453a84d2c494b23bae6a2bd4d1ca99f33b82f778e46d82"
LOCAL_PACKAGES = ("spaced-wallpapers", "spaced-themes",
                  "spaced-mate-default-settings", "spaced-nm-focus",
                  "spaced-themer", "spaced-meta", "spaced-wsdd2")

# One entry per component whose debs and sources build-apt-repo.sh stages.
# "version" is the control Version the stage-*.sh scripts verify; "file_version"
# (defaults to "version") is the epoch-free version the artifact filenames use.
COMPONENTS = {
    "SPACED_MARCO_ARTIFACT_DIR": {
        "version": "1.26.2-6+spaced12.26",
        "debs": [("libmarco-private2", "amd64"), ("marco", "amd64"),
                 ("marco-common", "all")],
        "sources": ("marco_1.26.2-6+spaced12.26.dsc",
                    "marco_1.26.2.orig.tar.gz",
                    "marco_1.26.2-6+spaced12.26.debian.tar.xz"),
    },
    "SPACED_COMPIZ_ARTIFACT_DIR": {
        "version": "2:0.8.18-9+spaced27.2",
        "file_version": "0.8.18-9+spaced27.2",
        "debs": [("compiz", "all"), ("compiz-core", "amd64"),
                 ("compiz-gnome", "amd64"), ("compiz-mate", "amd64"),
                 ("compiz-plugins", "amd64"), ("libdecoration0t64", "amd64")],
        "sources": ("compiz_0.8.18-9+spaced27.2.dsc",
                    "compiz_0.8.18.orig.tar.gz",
                    "compiz_0.8.18-9+spaced27.2.debian.tar.xz"),
    },
    "SPACED_COMPIZ_PLUGINS_MAIN_ARTIFACT_DIR": {
        "version": "2:0.8.18-8+spaced12.26.4.1",
        "file_version": "0.8.18-8+spaced12.26.4.1",
        "debs": [("compiz-plugins-main", "amd64")],
        "sources": ("compiz-plugins-main_0.8.18-8+spaced12.26.4.1.dsc",
                    "compiz-plugins-main_0.8.18.orig.tar.gz",
                    "compiz-plugins-main_0.8.18-8+spaced12.26.4.1.debian.tar.xz"),
    },
    "SPACED_CAJA_ARTIFACT_DIR": {
        "version": "1.26.4-3+spaced12.26.1",
        "debs": [("caja", "amd64"), ("caja-common", "all"),
                 ("libcaja-extension1", "amd64"), ("gir1.2-caja-2.0", "amd64")],
        "sources": ("caja_1.26.4-3+spaced12.26.1.dsc",
                    "caja_1.26.4.orig.tar.gz",
                    "caja_1.26.4-3+spaced12.26.1.debian.tar.xz"),
    },
    "SPACED_ELOGIND_ARTIFACT_DIR": {
        "version": "257.13-1+spaced{release}",
        "debs": [("elogind", "amd64"), ("libelogind0", "amd64"),
                 ("libelogind-compat", "amd64"), ("libpam-elogind", "amd64")],
        "sources": ("elogind_257.13-1+spaced{release}.dsc",
                    "elogind_257.13.orig.tar.gz",
                    "elogind_257.13-1+spaced{release}.debian.tar.xz"),
    },
    "SPACED_GLYCIN_ARTIFACT_DIR": {
        "version": "2.2.6+ds-3+spaced27.1",
        "debs": [(name, "amd64") for name in (
            "libglycin-2-0", "glycin-loaders", "glycin-thumbnailers",
            "libglycin-2-dev", "gir1.2-gly-2", "libglycin-gtk4-2-0",
            "libglycin-gtk4-2-dev", "gir1.2-glygtk4-2")],
        "sources": ("glycin_2.2.6+ds-3+spaced27.1.dsc",
                    "glycin_2.2.6+ds.orig.tar.xz",
                    "glycin_2.2.6+ds-3+spaced27.1.debian.tar.xz"),
    },
    "SPACED_LIBMATEKBD_ARTIFACT_DIR": {
        "version": "1.26.1-2+spaced27.1",
        "debs": [("libmatekbd4", "amd64"), ("libmatekbd-common", "all"),
                 ("libmatekbd-dev", "amd64"), ("gir1.2-matekbd-1.0", "amd64")],
        "sources": ("libmatekbd_1.26.1-2+spaced27.1.dsc",
                    "libmatekbd_1.26.1.orig.tar.xz",
                    "libmatekbd_1.26.1-2+spaced27.1.debian.tar.xz"),
    },
    "SPACED_MATE_MEDIA_ARTIFACT_DIR": {
        "version": "1.26.2-1+spaced27.1",
        "debs": [("mate-media", "amd64"), ("mate-media-common", "all")],
        "sources": ("mate-media_1.26.2-1+spaced27.1.dsc",
                    "mate-media_1.26.2.orig.tar.xz",
                    "mate-media_1.26.2-1+spaced27.1.debian.tar.xz"),
    },
    "SPACED_MATE_USER_ADMIN_ARTIFACT_DIR": {
        "version": "1.7.0-2+spaced27.1",
        "debs": [("mate-user-admin", "amd64")],
        "sources": ("mate-user-admin_1.7.0-2+spaced27.1.dsc",
                    "mate-user-admin_1.7.0.orig.tar.gz",
                    "mate-user-admin_1.7.0-2+spaced27.1.debian.tar.xz"),
    },
    "SPACED_BRISK_MENU_ARTIFACT_DIR": {
        "version": "0.7.0-1+spaced{release}",
        "debs": [("mate-applet-brisk-menu", "amd64")],
        "sources": ("brisk-menu_0.7.0.dsc",
                    "brisk-menu_0.7.0.orig.tar.xz",
                    "brisk-menu_0.7.0-1+spaced{release}.debian.tar.xz"),
    },
    "SPACED_MATE_CONTROL_CENTER_ARTIFACT_DIR": {
        "version": "1.28.1-3+spaced27.2",
        "debs": [("mate-control-center", "amd64"),
                 ("mate-control-center-common", "all")],
        "sources": ("mate-control-center_1.28.1-3+spaced27.2.dsc",
                    "mate-control-center_1.28.1.orig.tar.gz",
                    "mate-control-center_1.28.1-3+spaced27.2.debian.tar.xz"),
    },
    "SPACED_MATE_PANEL_ARTIFACT_DIR": {
        "version": "1.27.1-6+spaced27.1",
        "debs": [("mate-panel", "amd64"), ("mate-panel-common", "all"),
                 ("libmate-panel-applet-4-1", "amd64"),
                 ("gir1.2-matepanelapplet-4.0", "amd64")],
        "sources": ("mate-panel_1.27.1-6+spaced27.1.dsc",
                    "mate-panel_1.27.1.orig.tar.xz",
                    "mate-panel_1.27.1-6+spaced27.1.debian.tar.xz"),
    },
    "SPACED_XORG_ARTIFACT_DIR": {
        "version": "2:21.1.26-1devuan1+spaced12.26",
        "file_version": "21.1.26-1devuan1+spaced12.26",
        "debs": [("xserver-common", "all"), ("xserver-xorg-core", "amd64"),
                 ("xserver-xorg-dev", "amd64"), ("xserver-xorg-legacy", "amd64"),
                 ("xvfb", "amd64"), ("xnest", "amd64"),
                 ("xserver-xephyr", "amd64"), ("xorg-server-source", "all")],
        "sources": ("xorg-server_21.1.26-1devuan1+spaced12.26.dsc",
                    "xorg-server_21.1.26.orig.tar.gz",
                    "xorg-server_21.1.26-1devuan1+spaced12.26.diff.gz"),
    },
}


def sha256(path):
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def snapshot_tree(root):
    """relpath -> sha256 for files, relpath -> None for directories."""
    snapshot = {}
    for dirpath, dirnames, filenames in os.walk(root):
        snapshot[os.path.relpath(dirpath, root)] = None
        for name in filenames:
            path = os.path.join(dirpath, name)
            snapshot[os.path.relpath(path, root)] = sha256(path)
    return snapshot


def setUpModule():
    # Looking for the archive key starts the gpg-agent of the caller's own key
    # folder when none runs yet, as after a reboot. Stop only one we started.
    probe = subprocess.run(
        ["gpg-connect-agent", "--no-autostart", "/bye"],
        capture_output=True, text=True, timeout=120, check=False,
        env={**os.environ, "LC_ALL": "C"})
    if "no gpg-agent running" in probe.stderr:
        unittest.addModuleCleanup(
            subprocess.run, ["gpgconf", "--kill", "gpg-agent"], timeout=120, check=False)


def signing_key_available():
    """True when the pinned archive signing key's secret key is present."""
    result = subprocess.run(
        ["gpg", "--batch", "--list-secret-keys", SIGNING_KEY],
        capture_output=True, text=True, timeout=120, check=False)
    return result.returncode == 0


def amdgpu_top_cached():
    return AMDGPU_TOP_CACHE.is_file() and sha256(str(AMDGPU_TOP_CACHE)) == AMDGPU_TOP_SHA256


def brisk_fork_commit():
    """The pinned Brhysk commit, which stage-brisk-menu.sh requires in the deb."""
    text = (REPO_ROOT / "scripts/iso/build-brisk-menu.sh").read_text(encoding="utf-8")
    return re.search(r"^FORK_COMMIT=([0-9a-f]{40})$", text, re.M).group(1)


def make_deb(out_dir, package, version, arch, control_version=None):
    """Build a minimal .deb named <package>_<version>_<arch>.deb.

    The control carries control_version (default: version) as its Version.
    dpkg-deb --build uses the given output name verbatim, so the epoch-bearing
    control versions of compiz and xorg ship in an epoch-free filename, exactly
    like the real component artifacts.
    """
    stage = tempfile.mkdtemp(prefix="apt-atomicity-deb-")
    try:
        debian = os.path.join(stage, "DEBIAN")
        os.makedirs(debian)
        control = "\n".join([
            "Package: %s" % package,
            "Version: %s" % (control_version or version),
            "Architecture: %s" % arch,
            "Maintainer: Spaced APT atomicity test <apt-atomicity@spaced.lan>",
            "Description: a08-07 fixture",
        ] + (["Spaced-Fork-Commit: %s" % brisk_fork_commit(),
              "Depends: mate-panel (>= 1.22.0), libgtk-3-0t64 (>= 3.19.12)"]
             if package == "mate-applet-brisk-menu" else [])) + "\n"
        with open(os.path.join(debian, "control"), "w") as fh:
            fh.write(control)
        payload = os.path.join(stage, "usr", "share", "apt-atomicity-test")
        os.makedirs(payload)
        open(os.path.join(payload, "data"), "wb").close()
        deb = os.path.join(out_dir, "%s_%s_%s.deb" % (package, version, arch))
        subprocess.run(["dpkg-deb", "--build", stage, deb],
                       check=True, stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL)
        return deb
    finally:
        shutil.rmtree(stage, ignore_errors=True)


def build_component_fixture(base):
    """Create one artifact directory per component with dummy debs and sources.

    Returns ({env var: artifact dir}, {env var: {package: deb path}}).
    """
    month, year, *patch = (REPO_ROOT / "VERSION").read_text(encoding="utf-8").strip().split(".")
    release = ".".join([year, month, *patch])
    dirs = {}
    debs = {}
    for env_name, spec in COMPONENTS.items():
        version = spec["version"].format(release=release)
        file_version = spec.get("file_version", version)
        artifact_dir = os.path.join(base, env_name)
        os.makedirs(artifact_dir)
        debs[env_name] = {}
        for package, arch in spec["debs"]:
            debs[env_name][package] = make_deb(
                artifact_dir, package, file_version, arch, control_version=version)
        for name in spec["sources"]:
            with open(os.path.join(artifact_dir, name.format(release=release)), "w") as fh:
                fh.write("dummy a08-07 fixture source\n")
        dirs[env_name] = artifact_dir
    return dirs, debs


def build_flatpakrepo_fixture(base):
    """Ephemeral signing key plus an offline flatpakrepo descriptor override.

    stage-external-artifacts.sh verifies the descriptor's embedded key against
    SPACED_GITHUB_GPG_FINGERPRINT, so the fixture returns the descriptor path
    and the fingerprint to pin together.
    """
    keyring = os.path.join(base, "gnupg")
    os.makedirs(keyring, mode=0o700)
    generated = subprocess.run(
        ["gpg", "--batch", "--yes", "--homedir", keyring,
         "--pinentry-mode", "loopback", "--passphrase", "",
         "--quick-gen-key", "Spaced APT Atomicity Test <apt-atomicity@spaced.lan>",
         "ed25519"],
        capture_output=True, text=True, timeout=120)
    if generated.returncode != 0:
        raise RuntimeError("gpg keygen failed: " + generated.stderr)
    exported = subprocess.run(
        ["gpg", "--batch", "--homedir", keyring, "--armor", "--export"],
        capture_output=True, text=True, check=True, timeout=120)
    pub = os.path.join(base, "pub.asc")
    with open(pub, "w") as fh:
        fh.write(exported.stdout)
    shown = subprocess.run(
        ["gpg", "--batch", "--show-keys", "--with-colons", pub],
        capture_output=True, text=True, check=True, timeout=120)
    fingerprint = None
    for line in shown.stdout.splitlines():
        fields = line.split(":")
        if fields[0] == "fpr":
            fingerprint = fields[9].upper()
            break
    if fingerprint is None:
        raise RuntimeError("no fpr in gpg --show-keys output: " + shown.stdout)
    descriptor = os.path.join(base, "spaced-github.flatpakrepo")
    with open(descriptor, "w") as fh:
        fh.write("[Flatpak Repo]\n")
        fh.write("Url=%s\n" % GITHUB_REPO_URL)
        fh.write("GPGKey=%s\n" % base64.b64encode(exported.stdout.encode()).decode())
    return descriptor, fingerprint


def local_deb_names():
    """The .deb names build-local-packages.sh produces from packages/ itself."""
    fallback = (REPO_ROOT / "VERSION").read_text(encoding="utf-8").strip()
    names = set()
    for package in LOCAL_PACKAGES:
        control = REPO_ROOT / "packages" / package / "DEBIAN" / "control"
        version = arch = None
        for line in control.read_text(encoding="utf-8").splitlines():
            if line.startswith("Version:"):
                version = line.split(": ", 1)[1].strip()
            elif line.startswith("Architecture:"):
                arch = line.split(": ", 1)[1].strip()
        names.add("%s_%s_%s.deb" % (package, version or fallback, arch))
    return names


def index_records(index_text):
    records = {}
    for block in index_text.strip().split("\n\n"):
        fields = dict(line.split(": ", 1) for line in block.splitlines()
                      if ": " in line)
        records[fields.get("Package")] = fields
    return records


class PublishAtomicCommitTests(unittest.TestCase):
    """publish-apt-package.sh must not touch the repository before it commits."""

    @classmethod
    def setUpClass(cls):
        if not signing_key_available():
            raise unittest.SkipTest(
                "the pinned archive signing secret key is not available")
        cls.workspace = tempfile.TemporaryDirectory(prefix="spaced-apt-publish-")
        cls.addClassCleanup(cls.workspace.cleanup)
        cls.new_deb = make_deb(cls.workspace.name, "newpkg", "2.0", "all")

    def make_repo(self, name, preplaced):
        repo = os.path.join(self.workspace.name, name)
        binary = os.path.join(repo, "dists", "spaced", "main", "binary-amd64")
        os.makedirs(os.path.join(repo, "dists", "spaced", "main", "source"))
        os.makedirs(binary)
        subprocess.run(["git", "init", "-q", repo], check=True, capture_output=True)
        for package, version, arch in preplaced:
            make_deb(binary, package, version, arch)
        return repo, binary

    def run_publish(self, deb, repo):
        # Staging needs no gate report: the push does (issue #552).
        return subprocess.run(
            ["bash", str(PUBLISH_SCRIPT), deb, repo],
            cwd=str(REPO_ROOT), capture_output=True, text=True, timeout=300)

    def test_failed_publish_leaves_the_repository_untouched(self):
        # A filename starting with an uppercase letter can only have been
        # placed by hand (dpkg-deb lowercases the Package field the filename
        # derives from), so spaced_peers.py publish() refuses the regenerated
        # index - a failure that happens after the package copy in the unfixed
        # script, which is exactly the point.
        repo, _binary = self.make_repo("repo-failed", [("Pre", "1.0", "all")])
        before = snapshot_tree(repo)
        proc = self.run_publish(self.new_deb, repo)
        self.assertNotEqual(proc.returncode, 0, proc.stdout)
        self.assertIn("unexpected archive filename", proc.stderr)
        self.assertEqual(snapshot_tree(repo), before)

    def test_successful_publish_stages_the_package(self):
        repo, binary = self.make_repo("repo-success", [("aaa", "1.0", "all")])
        proc = self.run_publish(self.new_deb, repo)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        destination = os.path.join(binary, "newpkg_2.0_all.deb")
        self.assertTrue(os.path.isfile(destination))
        self.assertEqual(sha256(destination), sha256(self.new_deb))
        with open(os.path.join(binary, "Packages")) as fh:
            records = index_records(fh.read())
        self.assertEqual(records["newpkg"]["SHA256"], sha256(self.new_deb))
        # The already published package survives the regenerated index, read
        # through the staged tree rather than copied twice.
        self.assertEqual(records["aaa"]["SHA256"],
                         sha256(os.path.join(binary, "aaa_1.0_all.deb")))
        for name in ("Release", "Release.gpg", "InRelease"):
            self.assertTrue(os.path.isfile(os.path.join(repo, "dists", "spaced", name)),
                            name)


class FixtureVersionTests(unittest.TestCase):
    """Never skipped: the build test below is, wherever its key or cache is missing, which hid stale versions."""

    def test_fixture_versions_match_the_stage_scripts(self):
        for variable, component in COMPONENTS.items():
            if "{release}" in component["version"]:
                continue
            name = {"xorg": "xorg-server"}.get(
                variable[len("SPACED_"):-len("_ARTIFACT_DIR")].lower().replace("_", "-"),
                variable[len("SPACED_"):-len("_ARTIFACT_DIR")].lower().replace("_", "-"))
            script = (REPO_ROOT / f"scripts/iso/stage-{name}.sh").read_text(encoding="utf-8")
            self.assertIn(f"\nVERSION={component['version']}\n", script, name)


class BuildAtomicCommitTests(unittest.TestCase):
    """build-apt-repo.sh must not touch the repository before it commits."""

    @classmethod
    def setUpClass(cls):
        if not signing_key_available():
            raise unittest.SkipTest(
                "the pinned archive signing secret key is not available")
        if not amdgpu_top_cached():
            raise unittest.SkipTest(
                "the pinned amdgpu-top artifact is not cached under build/")
        cls.workspace = tempfile.TemporaryDirectory(prefix="spaced-apt-build-")
        cls.addClassCleanup(cls.workspace.cleanup)
        base = cls.workspace.name
        cls.artifact_dirs, cls.fixture_debs = build_component_fixture(base)
        # The failure fixture ships the Compiz debs but no sources, so the
        # build stages everything and then fails on the first Compiz source.
        cls.compiz_debs_only = os.path.join(base, "compiz-debs-only")
        os.makedirs(cls.compiz_debs_only)
        for package, path in cls.fixture_debs["SPACED_COMPIZ_ARTIFACT_DIR"].items():
            shutil.copy2(path, cls.compiz_debs_only)
        cls.welcome_deb = make_deb(base, "spaced-welcome", "0.1.24", "all")
        cls.monitor_deb = make_deb(base, "spaced-monitor", "0.1.12", "all")
        cls.descriptor, cls.fingerprint = build_flatpakrepo_fixture(base)
        cls.nm_focus_module = os.path.join(base, "libspaced-nm-focus.so")
        with open(cls.nm_focus_module, "wb") as fh:
            fh.write(b"\x7fELF a08-07 fixture module\n")

    def build_repo_env(self, compiz_artifacts):
        env = os.environ.copy()
        env.pop("SPACED_EXTERNAL_CACHE_DIR", None)
        env.pop("SPACED_APT_SUITE", None)
        env.update({
            "SPACED_WELCOME_VERSION": "0.1.24",
            "SPACED_WELCOME_DEB": self.welcome_deb,
            "SPACED_WELCOME_SHA256": sha256(self.welcome_deb),
            "SPACED_MONITOR_VERSION": "0.1.12",
            "SPACED_MONITOR_DEB": self.monitor_deb,
            "SPACED_MONITOR_SHA256": sha256(self.monitor_deb),
            "SPACED_GITHUB_REMOTE_FILE": self.descriptor,
            "SPACED_GITHUB_REMOTE_SHA256": sha256(self.descriptor),
            "SPACED_GITHUB_GPG_FINGERPRINT": self.fingerprint,
            "SPACED_NM_FOCUS_MODULE": self.nm_focus_module,
        })
        for env_name in COMPONENTS:
            env[env_name] = self.artifact_dirs[env_name]
        env["SPACED_COMPIZ_ARTIFACT_DIR"] = compiz_artifacts
        # wsdd2 is compiled by `make marco`; a stand-in binary is enough here (#650).
        wsdd2 = os.path.join(self.workspace.name, "wsdd2")
        os.makedirs(wsdd2, exist_ok=True)
        with open(os.path.join(wsdd2, "wsdd2"), "w") as fh:
            fh.write("#!/bin/sh\n")
        os.chmod(os.path.join(wsdd2, "wsdd2"), 0o755)
        with open(os.path.join(wsdd2, "LICENSE"), "w") as fh:
            fh.write("GPL-3.0 stand-in\n")
        env["SPACED_WSDD2_DIR"] = wsdd2
        return env

    def make_repo(self, name):
        """A candidate repository with one published package and source, so the
        regenerated indexes must keep describing them."""
        out = os.path.join(self.workspace.name, name)
        binary = os.path.join(out, "dists", "spaced", "main", "binary-amd64")
        source = os.path.join(out, "dists", "spaced", "main", "source")
        os.makedirs(binary)
        os.makedirs(source)
        make_deb(binary, "aaa", "1.0", "all")
        with open(os.path.join(source, "marco_9.9.orig.tar.gz"), "w") as fh:
            fh.write("dummy prepublished source\n")
        return out

    def run_build(self, out, compiz_artifacts):
        return subprocess.run(
            ["bash", str(BUILD_SCRIPT), out],
            cwd=str(REPO_ROOT), env=self.build_repo_env(compiz_artifacts),
            capture_output=True, text=True, timeout=600)

    def test_failed_build_leaves_the_repository_byte_identical(self):
        out = self.make_repo("repo-failed")
        before = snapshot_tree(out)
        proc = self.run_build(out, self.compiz_debs_only)
        self.assertNotEqual(proc.returncode, 0, proc.stdout)
        self.assertIn("Missing corresponding Compiz source", proc.stderr)
        self.assertEqual(snapshot_tree(out), before)

    def test_successful_build_publishes_every_staged_package(self):
        out = self.make_repo("repo-success")
        proc = self.run_build(out, self.artifact_dirs["SPACED_COMPIZ_ARTIFACT_DIR"])
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        binary = os.path.join(out, "dists", "spaced", "main", "binary-amd64")
        source = os.path.join(out, "dists", "spaced", "main", "source")
        dists = os.path.join(out, "dists", "spaced")
        for name in ("Release", "Release.gpg", "InRelease"):
            self.assertTrue(os.path.isfile(os.path.join(dists, name)), name)
        expected = {"aaa_1.0_all.deb", "amdgpu-top_0.11.5-1_amd64.deb",
                    "spaced-welcome_0.1.24_all.deb", "spaced-monitor_0.1.12_all.deb"}
        expected |= local_deb_names()
        month, year, *patch = (REPO_ROOT / "VERSION").read_text(encoding="utf-8").strip().split(".")
        release = ".".join([year, month, *patch])
        for spec in COMPONENTS.values():
            file_version = spec.get("file_version", spec["version"]).format(release=release)
            for package, arch in spec["debs"]:
                expected.add("%s_%s_%s.deb" % (package, file_version, arch))
        published = sorted(name for name in os.listdir(binary) if name.endswith(".deb"))
        self.assertEqual(published, sorted(expected))
        self.assertEqual(
            sha256(os.path.join(binary, "amdgpu-top_0.11.5-1_amd64.deb")),
            AMDGPU_TOP_SHA256)
        with open(os.path.join(binary, "Packages")) as fh:
            index = fh.read()
        listed = {line.split(": ", 1)[1] for line in index.splitlines()
                  if line.startswith("Filename: ")}
        self.assertEqual(
            listed, {"dists/spaced/main/binary-amd64/" + name for name in published})
        records = index_records(index)
        self.assertEqual(records["spaced-welcome"]["SHA256"], sha256(self.welcome_deb))
        # The prepublished package is indexed through the staged tree, its
        # bytes untouched in the repository.
        self.assertEqual(records["aaa"]["SHA256"],
                         sha256(os.path.join(binary, "aaa_1.0_all.deb")))
        expected_sources = ["marco_9.9.orig.tar.gz", "Sources", "Sources.gz"]
        for spec in COMPONENTS.values():
            expected_sources.extend(name.format(
                release=release) for name in spec["sources"])
        self.assertEqual(sorted(os.listdir(source)), sorted(expected_sources))


if __name__ == "__main__":
    unittest.main()