"""Offline tests for scripts/iso/stage-external-artifacts.sh (f484).

The stager stages the independently released, checksum-pinned components for
the ISO: spaced-welcome.deb, spaced-monitor.deb and the spaced-github
flatpakrepo descriptor. It is fully offline when driven with local overrides
(SPACED_WELCOME_DEB / SPACED_MONITOR_DEB / SPACED_GITHUB_REMOTE_FILE) and
fixture inputs — never the network. Every fixture .deb here is built on the
fly with dpkg-deb under a throwaway temp directory; the signing key for the
descriptor is an ephemeral GPG key generated in a temp GNUPGHOME. The real
build/ trees are never touched. dpkg-deb and gpg are installed on this
machine.

sysvinit-only project: nothing systemd here.
"""

import base64
import hashlib
import os
import shutil
import subprocess
import tempfile
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STAGER = os.path.join(REPO_ROOT, "scripts", "iso", "stage-external-artifacts.sh")

WELCOME_VERSION = "1.0.0"
MONITOR_VERSION = "1.0.0"
GITHUB_REPO_URL = "https://crhy.github.io/spacedbazaar/flatpak-repo/"


def sha256(path):
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def make_deb(out_dir, pkg, version, arch):
    """Build a minimal .deb (control + empty payload) with dpkg-deb.

    Returns the path of the produced .deb, named pkg_version_arch.deb in
    out_dir. The control file carries Package/Version/Architecture exactly as
    given so a test can pin each verification separately.
    """
    stage = tempfile.mkdtemp(prefix="stage-ext-deb-")
    try:
        debian = os.path.join(stage, "DEBIAN")
        os.makedirs(debian)
        control = "\n".join([
            "Package: %s" % pkg,
            "Version: %s" % version,
            "Architecture: %s" % arch,
            "Maintainer: Spaced stage test <test@spaced.lan>",
            "Description: stage-external-artifacts test fixture",
        ]) + "\n"
        with open(os.path.join(debian, "control"), "w") as fh:
            fh.write(control)
        payload = os.path.join(stage, "usr", "share", "spaced-stage-test")
        os.makedirs(payload)
        open(os.path.join(payload, "data"), "wb").close()
        deb = os.path.join(out_dir, "%s_%s_%s.deb" % (pkg, version, arch))
        subprocess.run(
            ["dpkg-deb", "--build", stage, deb],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return deb
    finally:
        shutil.rmtree(stage, ignore_errors=True)


class StageExternalArtifactsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.workspace = tempfile.TemporaryDirectory(prefix="spaced-stage-ext-")
        base = cls.workspace.name
        cls.local_packages = os.path.join(base, "local-packages")
        cls.stage_dir = os.path.join(base, "stage")
        cls.cache_dir = os.path.join(base, "cache")
        for directory in (cls.local_packages, cls.stage_dir, cls.cache_dir):
            os.makedirs(directory)

        cls.welcome_deb = make_deb(base, "spaced-welcome", WELCOME_VERSION, "all")
        cls.monitor_deb = make_deb(base, "spaced-monitor", MONITOR_VERSION, "all")

        # Ephemeral signing key for the flatpakrepo descriptor: an ed25519
        # key in a throwaway GNUPGHOME, exported armored, fingerprint read
        # back the same way the script does (gpg --show-keys --with-colons).
        keyring = os.path.join(base, "gnupg")
        os.makedirs(keyring, mode=0o700)
        keygen = subprocess.run(
            ["gpg", "--batch", "--yes", "--homedir", keyring,
             "--pinentry-mode", "loopback", "--passphrase", "",
             "--quick-gen-key", "Spaced Stage Test <spaced-stage-test@example.com>",
             "ed25519"],
            capture_output=True, text=True,
        )
        if keygen.returncode != 0:
            raise RuntimeError("gpg keygen failed: " + keygen.stderr)
        export = subprocess.run(
            ["gpg", "--batch", "--homedir", keyring, "--armor", "--export"],
            capture_output=True, text=True, check=True,
        )
        cls.pubkey = export.stdout
        pub = os.path.join(base, "pub.asc")
        with open(pub, "w") as fh:
            fh.write(cls.pubkey)
        show = subprocess.run(
            ["gpg", "--batch", "--show-keys", "--with-colons", pub],
            capture_output=True, text=True, check=True,
        )
        cls.fingerprint = None
        for line in show.stdout.splitlines():
            fields = line.split(":")
            if fields[0] == "fpr":
                cls.fingerprint = fields[9].upper()
                break
        if cls.fingerprint is None:
            raise RuntimeError("no fpr in gpg --show-keys output: " + show.stdout)

    @classmethod
    def tearDownClass(cls):
        cls.workspace.cleanup()

    def base_env(self, **extra):
        """Env that stages the two good fixture debs from local overrides."""
        env = os.environ.copy()
        env.update({
            "SPACED_WELCOME_VERSION": WELCOME_VERSION,
            "SPACED_WELCOME_DEB": self.welcome_deb,
            "SPACED_WELCOME_SHA256": sha256(self.welcome_deb),
            "SPACED_MONITOR_VERSION": MONITOR_VERSION,
            "SPACED_MONITOR_DEB": self.monitor_deb,
            "SPACED_MONITOR_SHA256": sha256(self.monitor_deb),
            "SPACED_GITHUB_GPG_FINGERPRINT": self.fingerprint,
            "SPACED_TARGET_ARCH": "amd64",
            "LOCAL_PACKAGE_OUTPUT": self.local_packages,
            "SPACED_EXTERNAL_STAGE_DIR": self.stage_dir,
            "SPACED_EXTERNAL_CACHE_DIR": self.cache_dir,
        })
        env.update(extra)
        return env

    def remote_env(self, name, url=GITHUB_REPO_URL, gpg_key=None, sections=1,
                   fingerprint=None, **extra):
        """Env with a fixture flatpakrepo descriptor as local override."""
        if gpg_key is None:
            gpg_key = base64.b64encode(self.pubkey.encode()).decode()
        holder = tempfile.mkdtemp(prefix="remote-", dir=self.workspace.name)
        descriptor = os.path.join(holder, "spaced-github.flatpakrepo")
        lines = ["[Flatpak Repo]"] * sections
        lines.append("Url=%s" % url)
        lines.append("GPGKey=%s" % gpg_key)
        with open(descriptor, "w") as fh:
            fh.write("\n".join(lines) + "\n")
        env = self.base_env(**dict(
            SPACED_GITHUB_REMOTE_FILE=descriptor,
            SPACED_GITHUB_REMOTE_SHA256=sha256(descriptor),
            **extra
        ))
        if fingerprint is not None:
            env["SPACED_GITHUB_GPG_FINGERPRINT"] = fingerprint
        return env

    def run_stage(self, env):
        return subprocess.run(
            ["bash", STAGER],
            cwd=REPO_ROOT,
            env=env,
            capture_output=True,
            text=True,
        )

    def assertDies(self, proc, message):
        self.assertNotEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn(message, proc.stderr)

    # -- positive path ------------------------------------------------------

    def test_positive_staging_and_stale_cleanup(self):
        stale = os.path.join(self.local_packages, "spaced-welcome_0.0.9_all.deb")
        with open(stale, "w") as fh:
            fh.write("stale\n")
        env = self.remote_env("positive")
        proc = self.run_stage(env)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        welcome = os.path.join(
            self.local_packages, "spaced-welcome_%s_all.deb" % WELCOME_VERSION)
        monitor = os.path.join(
            self.local_packages, "spaced-monitor_%s_all.deb" % MONITOR_VERSION)
        flatpakrepo = os.path.join(self.stage_dir, "spaced-github.flatpakrepo")
        for path in (welcome, monitor, flatpakrepo):
            self.assertTrue(os.path.isfile(path), path)
        self.assertFalse(os.path.exists(stale))
        with open(flatpakrepo) as fh:
            staged = fh.read()
        with open(env["SPACED_GITHUB_REMOTE_FILE"]) as fh:
            self.assertEqual(staged, fh.read())

    def test_arm64_target_accepts_all_arch_fixtures(self):
        env = self.remote_env("arm64", SPACED_TARGET_ARCH="arm64")
        proc = self.run_stage(env)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)

    # -- configuration and architecture gates -------------------------------

    def test_missing_config_dies(self):
        env = self.base_env()
        env["SPACED_EXTERNAL_ARTIFACT_CONFIG"] = "/nope"
        self.assertDies(self.run_stage(env),
                        "cannot read artifact configuration: /nope")

    def test_unsupported_target_architecture_dies(self):
        env = self.base_env(SPACED_TARGET_ARCH="loongarch")
        self.assertDies(self.run_stage(env), "unsupported target architecture")

    # -- checksum pinning and verification ----------------------------------

    def test_unreleased_sha_dies(self):
        self.assertDies(self.run_stage(self.base_env(SPACED_WELCOME_SHA256="abc123")),
                        "is not released")

    def test_sha256_checksum_mismatch_dies(self):
        env = self.base_env(SPACED_WELCOME_SHA256="0" * 64)
        self.assertDies(self.run_stage(env),
                        "spaced-welcome %s checksum mismatch" % WELCOME_VERSION)

    def test_missing_local_override_dies(self):
        missing = os.path.join(self.workspace.name, "gone", "welcome.deb")
        env = self.base_env(SPACED_WELCOME_DEB=missing)
        self.assertDies(self.run_stage(env),
                        "spaced-welcome %s local override does not exist" % WELCOME_VERSION)

    def test_non_https_url_dies(self):
        env = self.base_env(SPACED_WELCOME_DEB="",
                            SPACED_WELCOME_URL="http://example.invalid/welcome.deb")
        self.assertDies(self.run_stage(env), "URL must use HTTPS")

    def test_unreleased_url_dies(self):
        env = self.base_env(
            SPACED_WELCOME_DEB="",
            SPACED_WELCOME_URL="https://example.invalid/UNRELEASED/welcome.deb")
        self.assertDies(self.run_stage(env), "release is not published")

    # -- package/version/arch verification -----------------------------------

    def test_wrong_package_name_dies(self):
        bad = make_deb(self.workspace.name, "spaced-welcom", WELCOME_VERSION, "all")
        env = self.base_env(SPACED_WELCOME_DEB=bad, SPACED_WELCOME_SHA256=sha256(bad))
        self.assertDies(self.run_stage(env), "Welcome artifact package is")

    def test_wrong_version_dies(self):
        bad = make_deb(self.workspace.name, "spaced-welcome", "9.9.9", "all")
        env = self.base_env(SPACED_WELCOME_DEB=bad, SPACED_WELCOME_SHA256=sha256(bad))
        self.assertDies(self.run_stage(env), "Welcome artifact version is")

    def test_incompatible_architecture_dies(self):
        env = self.base_env(SPACED_TARGET_ARCH="arm64",
                            SPACED_WELCOME_DEB=make_deb(
                                self.workspace.name, "spaced-welcome",
                                WELCOME_VERSION, "amd64"))
        env["SPACED_WELCOME_SHA256"] = sha256(env["SPACED_WELCOME_DEB"])
        self.assertDies(self.run_stage(env), "Welcome artifact architecture")

    # -- flatpakrepo descriptor verification ----------------------------------

    def test_descriptor_wrong_url_dies(self):
        env = self.remote_env("url", url="https://example.invalid/flatpak-repo/")
        self.assertDies(self.run_stage(env), "descriptor URL is")

    def test_descriptor_two_sections_dies(self):
        env = self.remote_env("sections", sections=2)
        self.assertDies(self.run_stage(env), "not a Flatpak Repo definition")

    def test_descriptor_unreleased_gpg_key_dies(self):
        env = self.remote_env("unreleased-key", gpg_key="UNRELEASED")
        self.assertDies(self.run_stage(env), "no release signing key")

    def test_descriptor_invalid_base64_key_dies(self):
        env = self.remote_env("bad-b64", gpg_key="!!not base64!!")
        self.assertDies(self.run_stage(env), "invalid base64 signing key")

    def test_descriptor_unreleased_fingerprint_dies(self):
        env = self.remote_env("unreleased-fpr", fingerprint="UNRELEASED")
        self.assertDies(self.run_stage(env), "fingerprint is unreleased or invalid")

    def test_descriptor_fingerprint_mismatch_dies(self):
        env = self.remote_env("mismatch-fpr", fingerprint="0" * 40)
        self.assertDies(self.run_stage(env), "signing-key fingerprint mismatch")


if __name__ == "__main__":
    unittest.main()
