"""Offline tests for scripts/prune-apt-repo.sh (f478).

The pruner is real, offline, headless logic: it groups superseded .deb and
component source files in a Spaced APT checkout and selects the old ones for
deletion. Every fixture .deb here is built on the fly with `dpkg-deb --build`
from a tiny control file plus an empty payload, under a throwaway temp
directory. The real ./spaced-apt checkout is never touched, and there is no
network, sudo, or VM. dpkg / dpkg-deb are installed on this machine.

sysvinit-only project: nothing systemd here.
"""

import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PRUNE = os.path.join(REPO_ROOT, "scripts", "prune-apt-repo.sh")

WOULD_DELETE = re.compile(r"Would delete: (.*) \((\d+) bytes\)$")


def run_prune(args):
    """Run the pruner with bash and capture stdout/stderr as text."""
    return subprocess.run(
        ["bash", PRUNE, *[str(a) for a in args]],
        capture_output=True,
        text=True,
    )


def make_deb(deb_dir, pkg, version, arch, depends=None, control_version=None):
    """Build a minimal .deb (control + empty payload) with dpkg-deb.

    Returns the path of the produced .deb. The control file carries
    Package/Version/Architecture and, when given, a Depends line so the
    fixture can carry exact "(= X)" pins. control_version overrides the
    control Version while the file name keeps the epoch-free version, the
    way the real compiz/xorg artifacts ship.
    """
    stage = tempfile.mkdtemp(prefix="prune-stage-")
    try:
        debian = os.path.join(stage, "DEBIAN")
        os.makedirs(debian)
        lines = [
            "Package: %s" % pkg,
            "Version: %s" % (control_version or version),
            "Architecture: %s" % arch,
            "Maintainer: Spaced prune test <test@spaced.lan>",
        ]
        if depends:
            lines.append("Depends: %s" % depends)
        lines.append("Description: prune-apt-repo test fixture")
        with open(os.path.join(debian, "control"), "w") as fh:
            fh.write("\n".join(lines) + "\n")
        payload = os.path.join(stage, "usr", "share", "spaced-prune-test")
        os.makedirs(payload)
        open(os.path.join(payload, "data"), "wb").close()
        deb = os.path.join(deb_dir, "%s_%s_%s.deb" % (pkg, version, arch))
        subprocess.run(
            ["dpkg-deb", "--build", stage, deb],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return deb
    finally:
        shutil.rmtree(stage, ignore_errors=True)


def write(path, content):
    with open(path, "w") as fh:
        fh.write(content)


def listed_would_delete(stdout):
    """Set of basenames on 'Would delete:' lines of a dry run."""
    names = set()
    for line in stdout.splitlines():
        m = WOULD_DELETE.match(line.strip())
        if m:
            names.add(os.path.basename(m.group(1)))
    return names


def total_size(paths):
    return sum(os.path.getsize(p) for p in paths)


class FixtureCase(unittest.TestCase):
    """Base that owns a fresh throwaway repo directory per test."""

    def setUp(self):
        self.work = tempfile.mkdtemp(prefix="prune-repo-")
        self.repo = os.path.join(self.work, "repo")
        os.makedirs(self.repo)

    def tearDown(self):
        shutil.rmtree(self.work, ignore_errors=True)

    def suite(self, name="stable"):
        bindir = os.path.join(self.repo, "dists", name, "main", "binary-amd64")
        srcdir = os.path.join(self.repo, "dists", name, "main", "source")
        os.makedirs(bindir, exist_ok=True)
        os.makedirs(srcdir, exist_ok=True)
        return bindir, srcdir


class UsageArgsTest(unittest.TestCase):
    """Argument parsing: usage, --keep forms, option errors, repo arg rules."""

    def test_help_exits_zero(self):
        for flag in ("-h", "--help"):
            proc = run_prune([flag])
            self.assertEqual(proc.returncode, 0, "%s should exit 0" % flag)
            self.assertIn("prune-apt-repo.sh", proc.stderr)

    def test_no_repo_dir_exits_two(self):
        proc = run_prune([])
        self.assertEqual(proc.returncode, 2)
        self.assertIn("prune-apt-repo.sh", proc.stderr)

    def test_unknown_option_exits_two(self):
        proc = run_prune(["-x", "some-repo"])
        self.assertEqual(proc.returncode, 2)
        self.assertIn("Unknown option", proc.stderr)

    def test_two_repo_args_exits_two(self):
        proc = run_prune(["repo-a", "repo-b"])
        self.assertEqual(proc.returncode, 2)
        self.assertIn("Too many arguments", proc.stderr)

    def test_keep_zero_exits_two(self):
        proc = run_prune(["--keep", "0", os.path.join(os.getcwd())])
        self.assertEqual(proc.returncode, 2)
        self.assertIn("must be a positive integer", proc.stderr)

    def test_keep_non_integer_exits_two(self):
        proc = run_prune(["--keep=abc", os.path.join(os.getcwd())])
        self.assertEqual(proc.returncode, 2)
        self.assertIn("must be a positive integer", proc.stderr)

    def test_keep_dashed_form_accepted(self):
        # --keep 2 / --keep=2 parse fine; use a missing-dists repo to show the
        # value was accepted (it fails later, not on the KEEP check).
        missing = tempfile.mkdtemp(prefix="prune-nodists-")
        try:
            proc = run_prune(["--keep", "2", missing])
            self.assertEqual(proc.returncode, 1)
            self.assertIn("not a Spaced APT repository checkout", proc.stderr)
        finally:
            shutil.rmtree(missing, ignore_errors=True)


class RefusalTest(FixtureCase):
    """Hard refusals: missing dists, dirty git checkout, suite without meta."""

    def test_missing_dists_exits_one(self):
        proc = run_prune([self.repo])
        self.assertEqual(proc.returncode, 1)
        self.assertIn("not a Spaced APT repository checkout", proc.stderr)

    def test_dirty_git_checkout_exits_one(self):
        # dists must exist to get past the earlier check, then a dirty git
        # state (an untracked file) trips the refusal.
        self.suite()
        subprocess.run(["git", "init", "-q", self.repo], check=True)
        write(os.path.join(self.repo, "uncommitted"), "dirty")
        proc = run_prune([self.repo])
        self.assertEqual(proc.returncode, 1)
        self.assertIn("uncommitted git changes", proc.stderr)

    def test_clean_git_checkout_is_allowed(self):
        # A committed-only repo is not dirty, so it must not be refused on the
        # git guard (it then proceeds to the no-meta refusal below).
        bindir, _ = self.suite()
        make_deb(bindir, "spaced-meta", "1.0-1", "all")
        subprocess.run(["git", "init", "-q", self.repo], check=True)
        subprocess.run(["git", "-C", self.repo, "add", "-A"], check=True)
        subprocess.run(
            ["git", "-C", self.repo, "-c", "user.name=t", "-c", "user.email=t@t",
             "commit", "-qm", "init"], check=True)
        proc = run_prune([self.repo])
        self.assertNotIn("uncommitted git changes", proc.stderr)

    def test_nested_repo_parent_dirty_does_not_matter(self):
        # Being nested inside some other repository must not trigger the dirty
        # refusal; only the given directory's own git state counts.
        bindir, _ = self.suite()
        make_deb(bindir, "spaced-meta", "1.0-1", "all")
        subprocess.run(["git", "init", "-q", self.work], check=True)
        write(os.path.join(self.work, "stray"), "dirty")
        proc = run_prune([self.repo])
        self.assertNotIn("uncommitted git changes", proc.stderr)

    def test_suite_without_spaced_meta_exits_one(self):
        bindir, _ = self.suite()
        make_deb(bindir, "some-app", "1.0-1", "all")
        proc = run_prune([self.repo])
        self.assertEqual(proc.returncode, 1)
        self.assertIn("has no spaced-meta package", proc.stderr)


class NoSuiteNothingToPruneTest(FixtureCase):
    """Empty and already-pruned repositories exit 0 with their own messages."""

    def test_no_suite_directories_exits_zero(self):
        # dists exists (so it is a valid checkout) but has no */main/binary-amd64.
        os.makedirs(os.path.join(self.repo, "dists"))
        proc = run_prune([self.repo])
        self.assertEqual(proc.returncode, 0)
        self.assertIn("No suite directories", proc.stdout)
        self.assertIn("nothing to prune", proc.stdout)

    def test_nothing_to_prune_exits_zero(self):
        bindir, _ = self.suite()
        make_deb(bindir, "spaced-meta", "1.0-1", "all")
        make_deb(bindir, "one-app", "1.0-1", "all")
        proc = run_prune([self.repo])
        self.assertEqual(proc.returncode, 0)
        self.assertIn("Nothing to prune", proc.stdout)


class HappyPathTest(FixtureCase):
    """Dry run and --apply against pinned versions, dpkg order, Marco sources."""

    # Package fixtures:
    #   spaced-meta 1.0-1 (OLD) pins bar (= 1.0-2)   -> that pin is IGNORED.
    #   spaced-meta 1.0-2 (NEWEST) pins foo (= 1.0-1), bar (= 1.0-1).
    #   foo/bar have 4 versions; KEEP=2 keeps the newest two.
    #   foo 1.0-1 and bar 1.0-1 are pinned by the NEWEST meta -> survive.
    #   bar 1.0-2 was only pinned by the OLD meta -> deleted.
    #   marco has 3 versions; newest two kept and drive source retention.
    DELETE = {
        "foo_1.0-2_all.deb",
        "bar_1.0-2_all.deb",
        "marco_1.26.1-1_amd64.deb",
        "marco_1.26.1-1.dsc",
        "marco_1.26.1.orig.tar.xz",
        "marco_1.26.1-1.debian.tar.xz",
    }
    KEEP = {
        "spaced-meta_1.0-1_all.deb",
        "spaced-meta_1.0-2_all.deb",
        "foo_1.0-1_all.deb",
        "foo_1.0-3_all.deb",
        "foo_1.0-4_all.deb",
        "bar_1.0-1_all.deb",
        "bar_1.0-3_all.deb",
        "bar_1.0-4_all.deb",
        "marco_1.26.2-6_amd64.deb",
        "marco_1.26.2-6+spaced9.26.1_amd64.deb",
        "marco_1.26.2-6+spaced9.26.1.dsc",
        "marco_1.26.2.orig.tar.xz",
        "marco_1.26.2-6.debian.tar.xz",
    }

    def _build(self):
        bindir, srcdir = self.suite()
        make_deb(bindir, "spaced-meta", "1.0-1", "all", "bar (= 1.0-2)")
        make_deb(bindir, "spaced-meta", "1.0-2", "all",
                 "foo (= 1.0-1), bar (= 1.0-1)")
        for v in ("1.0-1", "1.0-2", "1.0-3", "1.0-4"):
            make_deb(bindir, "foo", v, "all")
            make_deb(bindir, "bar", v, "all")
        for v in ("1.26.1-1", "1.26.2-6", "1.26.2-6+spaced9.26.1"):
            make_deb(bindir, "marco", v, "amd64")
        for name in ("marco_1.26.1-1.dsc", "marco_1.26.1.orig.tar.xz",
                     "marco_1.26.1-1.debian.tar.xz",
                     "marco_1.26.2-6+spaced9.26.1.dsc",
                     "marco_1.26.2.orig.tar.xz", "marco_1.26.2-6.debian.tar.xz"):
            write(os.path.join(srcdir, name), "source fixture\n")
        write(os.path.join(bindir, "Packages"), "sentinel packages")
        write(os.path.join(srcdir, "Sources"), "sentinel sources")
        return bindir, srcdir

    def _paths(self, bindir, srcdir, names):
        out = []
        for n in names:
            base = srcdir if n.endswith((".dsc", ".xz", ".gz")) else bindir
            out.append(os.path.join(base, n))
        return out

    def test_dry_run_then_apply(self):
        bindir, srcdir = self._build()
        delete_paths = self._paths(bindir, srcdir, self.DELETE)
        expected_bytes = total_size(delete_paths)

        dry = run_prune(["--keep", "2", self.repo])
        self.assertEqual(dry.returncode, 0)
        self.assertEqual(listed_would_delete(dry.stdout), self.DELETE)
        self.assertIn(
            "Dry run: %d file(s) would be deleted, freeing %d bytes."
            % (len(self.DELETE), expected_bytes), dry.stdout)
        self.assertIn("build-apt-repo.sh", dry.stdout)
        # Nothing was deleted by the dry run.
        for p in delete_paths:
            self.assertTrue(os.path.exists(p), "dry run deleted %s" % p)
        for p in self._paths(bindir, srcdir, self.KEEP):
            self.assertTrue(os.path.exists(p))

        applied = run_prune(["--keep", "2", "--apply", self.repo])
        self.assertEqual(applied.returncode, 0)
        self.assertIn(
            "Deleted %d file(s), freed %d bytes."
            % (len(self.DELETE), expected_bytes), applied.stdout)
        self.assertIn("build-apt-repo.sh", applied.stdout)
        for p in delete_paths:
            self.assertFalse(os.path.exists(p), "apply left %s" % p)
        for p in self._paths(bindir, srcdir, self.KEEP):
            self.assertTrue(os.path.exists(p), "apply deleted kept %s" % p)
        # Generated indexes are left alone (build-apt-repo.sh regenerates them).
        with open(os.path.join(bindir, "Packages")) as fh:
            self.assertEqual(fh.read(), "sentinel packages")
        with open(os.path.join(srcdir, "Sources")) as fh:
            self.assertEqual(fh.read(), "sentinel sources")

    def test_pinned_old_version_survives_dry_run(self):
        bindir, srcdir = self._build()
        dry = run_prune(["--keep", "2", self.repo])
        doomed = listed_would_delete(dry.stdout)
        for kept in ("foo_1.0-1_all.deb", "bar_1.0-1_all.deb",
                     "marco_1.26.2.orig.tar.xz",
                     "marco_1.26.2-6+spaced9.26.1.dsc"):
            self.assertNotIn(kept, doomed, "%s must survive" % kept)

    def test_only_newest_meta_supplies_pins(self):
        bindir, srcdir = self._build()
        doomed = listed_would_delete(run_prune(["--keep", "2", self.repo]).stdout)
        # bar 1.0-2 was pinned only by the OLD spaced-meta: that pin is ignored,
        # so it is deleted. bar 1.0-1 is pinned by the NEWEST meta: it survives.
        self.assertIn("bar_1.0-2_all.deb", doomed)
        self.assertNotIn("bar_1.0-1_all.deb", doomed)

    def test_prune_is_idempotent(self):
        bindir, srcdir = self._build()
        run_prune(["--keep", "2", "--apply", self.repo])
        second = run_prune(["--keep", "2", "--apply", self.repo])
        self.assertEqual(second.returncode, 0)
        self.assertIn("Nothing to prune", second.stdout)


class ComponentSourcePruningTest(FixtureCase):
    """a08-08: every pruned component's superseded sources go, not just Marco's.

    compiz, compiz-plugins-main, caja, elogind, brisk-menu,
    mate-control-center and xorg-server source sets used to accumulate in
    the published repository while their binaries were pruned. The fixture
    gives several components three versions each (KEEP=2 keeps the newest
    two) and asserts exactly the oldest binary debs and their source sets
    are selected - including brisk-menu, whose only binary is named
    mate-applet-brisk-menu, and xorg-server, whose Debian revision ships as
    a .diff.gz with an epoch-bearing control version. compiz-plugins-main
    (two versions) must survive untouched: its binary name shares the
    compiz prefix but is a different source component.
    """

    # Oldest version of each three-version component is pruned with its
    # source set; compiz's shared 0.8.18 orig tarball and every
    # compiz-plugins-main / kept version source survive.
    DELETE = {
        "compiz-core_0.8.18-8+spaced12.26_amd64.deb",
        "compiz_0.8.18-8+spaced12.26.dsc",
        "compiz_0.8.18-8+spaced12.26.debian.tar.xz",
        "mate-applet-brisk-menu_0.6.0-1+spaced12.26_amd64.deb",
        "brisk-menu_0.6.0-1+spaced12.26.dsc",
        "brisk-menu_0.6.0.orig.tar.gz",
        "brisk-menu_0.6.0-1+spaced12.26.debian.tar.xz",
        "mate-control-center_1.28.1-2+spaced12.26.1_amd64.deb",
        "mate-control-center-common_1.28.1-2+spaced12.26.1_all.deb",
        "mate-control-center_1.28.1-2+spaced12.26.1.dsc",
        "mate-control-center_1.28.1-2+spaced12.26.1.debian.tar.xz",
        "xserver-xorg-core_21.1.15-1devuan1+spaced12.26_amd64.deb",
        "xorg-server_21.1.15-1devuan1+spaced12.26.dsc",
        "xorg-server_21.1.15.orig.tar.gz",
        "xorg-server_21.1.15-1devuan1+spaced12.26.diff.gz",
    }
    KEEP = {
        "spaced-meta_1.0-1_all.deb",
        "compiz-core_0.8.18-9+spaced12.26.1_amd64.deb",
        "compiz-core_0.8.18-10+spaced12.26.2_amd64.deb",
        "compiz_0.8.18-9+spaced12.26.1.dsc",
        "compiz_0.8.18-10+spaced12.26.2.dsc",
        "compiz_0.8.18.orig.tar.gz",
        "compiz_0.8.18-9+spaced12.26.1.debian.tar.xz",
        "compiz_0.8.18-10+spaced12.26.2.debian.tar.xz",
        "compiz-plugins-main_0.8.18-8+spaced12.26_amd64.deb",
        "compiz-plugins-main_0.8.18-9+spaced12.26_amd64.deb",
        "compiz-plugins-main_0.8.18-8+spaced12.26.dsc",
        "compiz-plugins-main_0.8.18-9+spaced12.26.dsc",
        "compiz-plugins-main_0.8.18.orig.tar.gz",
        "compiz-plugins-main_0.8.18-8+spaced12.26.debian.tar.xz",
        "compiz-plugins-main_0.8.18-9+spaced12.26.debian.tar.xz",
        "mate-applet-brisk-menu_0.6.1-1+spaced12.26_amd64.deb",
        "mate-applet-brisk-menu_0.6.2-2+spaced12.26_amd64.deb",
        "brisk-menu_0.6.1-1+spaced12.26.dsc",
        "brisk-menu_0.6.2-2+spaced12.26.dsc",
        "brisk-menu_0.6.1.orig.tar.gz",
        "brisk-menu_0.6.2.orig.tar.gz",
        "brisk-menu_0.6.1-1+spaced12.26.debian.tar.xz",
        "brisk-menu_0.6.2-2+spaced12.26.debian.tar.xz",
        "mate-control-center_1.28.1-2+spaced12.26.2_amd64.deb",
        "mate-control-center_1.28.1-2+spaced12.26.3_amd64.deb",
        "mate-control-center-common_1.28.1-2+spaced12.26.2_all.deb",
        "mate-control-center-common_1.28.1-2+spaced12.26.3_all.deb",
        "mate-control-center_1.28.1-2+spaced12.26.2.dsc",
        "mate-control-center_1.28.1-2+spaced12.26.3.dsc",
        "mate-control-center_1.28.1.orig.tar.gz",
        "mate-control-center_1.28.1.orig.tar.gz",
        "mate-control-center_1.28.1-2+spaced12.26.2.debian.tar.xz",
        "mate-control-center_1.28.1-2+spaced12.26.3.debian.tar.xz",
        "xserver-xorg-core_21.1.20-1devuan1+spaced12.26_amd64.deb",
        "xserver-xorg-core_21.1.26-1devuan1+spaced12.26_amd64.deb",
        "xorg-server_21.1.20-1devuan1+spaced12.26.dsc",
        "xorg-server_21.1.26-1devuan1+spaced12.26.dsc",
        "xorg-server_21.1.20.orig.tar.gz",
        "xorg-server_21.1.26.orig.tar.gz",
        "xorg-server_21.1.20-1devuan1+spaced12.26.diff.gz",
        "xorg-server_21.1.26-1devuan1+spaced12.26.diff.gz",
    }

    def _build(self):
        bindir, srcdir = self.suite()
        make_deb(bindir, "spaced-meta", "1.0-1", "all")
        # compiz / xorg-server carry the real 2: epoch in their control
        # versions while their filenames stay epoch-free.
        for v in ("0.8.18-8+spaced12.26", "0.8.18-9+spaced12.26.1",
                  "0.8.18-10+spaced12.26.2"):
            make_deb(bindir, "compiz-core", v, "amd64", control_version="2:" + v)
        for v in ("0.8.18-8+spaced12.26", "0.8.18-9+spaced12.26"):
            make_deb(bindir, "compiz-plugins-main", v, "amd64")
        for v in ("0.6.0-1+spaced12.26", "0.6.1-1+spaced12.26",
                  "0.6.2-2+spaced12.26"):
            make_deb(bindir, "mate-applet-brisk-menu", v, "amd64")
        for v in ("1.28.1-2+spaced12.26.1", "1.28.1-2+spaced12.26.2",
                  "1.28.1-2+spaced12.26.3"):
            make_deb(bindir, "mate-control-center", v, "amd64")
            make_deb(bindir, "mate-control-center-common", v, "all")
        for v in ("21.1.15-1devuan1+spaced12.26", "21.1.20-1devuan1+spaced12.26",
                  "21.1.26-1devuan1+spaced12.26"):
            make_deb(bindir, "xserver-xorg-core", v, "amd64", control_version="2:" + v)
        sources = []
        for v in ("0.8.18-8+spaced12.26", "0.8.18-9+spaced12.26.1",
                  "0.8.18-10+spaced12.26.2"):
            sources += ["compiz_%s.dsc" % v, "compiz_%s.debian.tar.xz" % v]
        sources.append("compiz_0.8.18.orig.tar.gz")
        for v in ("0.8.18-8+spaced12.26", "0.8.18-9+spaced12.26"):
            sources += ["compiz-plugins-main_%s.dsc" % v,
                        "compiz-plugins-main_%s.debian.tar.xz" % v]
        sources.append("compiz-plugins-main_0.8.18.orig.tar.gz")
        for v in ("0.6.0-1+spaced12.26", "0.6.1-1+spaced12.26",
                  "0.6.2-2+spaced12.26"):
            sources += ["brisk-menu_%s.dsc" % v,
                        "brisk-menu_%s.debian.tar.xz" % v,
                        "brisk-menu_%s.orig.tar.gz" % v.split("-")[0]]
        for v in ("1.28.1-2+spaced12.26.1", "1.28.1-2+spaced12.26.2",
                  "1.28.1-2+spaced12.26.3"):
            sources += ["mate-control-center_%s.dsc" % v,
                        "mate-control-center_%s.debian.tar.xz" % v]
        sources.append("mate-control-center_1.28.1.orig.tar.gz")
        for v in ("21.1.15-1devuan1+spaced12.26", "21.1.20-1devuan1+spaced12.26",
                  "21.1.26-1devuan1+spaced12.26"):
            sources += ["xorg-server_%s.dsc" % v, "xorg-server_%s.diff.gz" % v,
                        "xorg-server_%s.orig.tar.gz" % v.split("-")[0]]
        for name in sources:
            write(os.path.join(srcdir, name), "source fixture\n")
        return bindir, srcdir

    def _paths(self, bindir, srcdir, names):
        out = []
        for n in names:
            base = srcdir if n.endswith((".dsc", ".xz", ".gz")) else bindir
            out.append(os.path.join(base, n))
        return out

    def test_superseded_component_sources_are_pruned(self):
        bindir, srcdir = self._build()
        delete_paths = self._paths(bindir, srcdir, self.DELETE)
        expected_bytes = total_size(delete_paths)

        dry = run_prune(["--keep", "2", self.repo])
        self.assertEqual(dry.returncode, 0, dry.stderr)
        self.assertEqual(listed_would_delete(dry.stdout), self.DELETE)
        self.assertIn(
            "Dry run: %d file(s) would be deleted, freeing %d bytes."
            % (len(self.DELETE), expected_bytes), dry.stdout)
        for p in delete_paths:
            self.assertTrue(os.path.exists(p), "dry run deleted %s" % p)
        for p in self._paths(bindir, srcdir, self.KEEP):
            self.assertTrue(os.path.exists(p))

        applied = run_prune(["--keep", "2", "--apply", self.repo])
        self.assertEqual(applied.returncode, 0, applied.stderr)
        for p in delete_paths:
            self.assertFalse(os.path.exists(p), "apply left %s" % p)
        for p in self._paths(bindir, srcdir, self.KEEP):
            self.assertTrue(os.path.exists(p), "apply deleted kept %s" % p)


class ProtectOptionTest(FixtureCase):
    """a08-09: --protect hands extra protected entries to the pruner.

    make apt-repo prunes before build-apt-repo.sh stages the new packages, so
    the pruner only sees the previously published spaced-meta's pins. The
    pins the packages still to be staged declare (packages/*/DEBIAN/control)
    are passed as --protect entries; a revision they pin must survive even
    when it falls outside the keep window, or the new spaced-meta would be
    uninstallable the same run (the #209 upgrade loop).
    """

    def test_protected_exact_version_survives_outside_keep_window(self):
        bindir, _ = self.suite()
        make_deb(bindir, "spaced-meta", "2.0-1", "all")
        for v in ("12.26.3-1", "12.26.3-2", "12.26.4-1"):
            make_deb(bindir, "spaced-mate-default-settings", v, "all")
        dry = run_prune(["--keep", "1", "--protect",
                         "spaced-mate-default-settings=12.26.3-2", self.repo])
        self.assertEqual(dry.returncode, 0, dry.stderr)
        doomed = listed_would_delete(dry.stdout)
        self.assertEqual(doomed, {"spaced-mate-default-settings_12.26.3-1_all.deb"})

    def test_protected_bare_glob_keeps_every_version(self):
        bindir, _ = self.suite()
        make_deb(bindir, "spaced-meta", "2.0-1", "all")
        for v in ("1.0", "2.0", "3.0"):
            make_deb(bindir, "xkb-data", v, "all")
        dry = run_prune(["--keep", "1", "--protect", "xkb-data", self.repo])
        self.assertEqual(dry.returncode, 0, dry.stderr)
        self.assertEqual(listed_would_delete(dry.stdout), set())

    def test_protect_without_a_value_errors(self):
        # Same shape as a missing --keep value: the shell's ${2:?} reports it.
        proc = run_prune(["--protect"])
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("Missing value for --protect", proc.stderr)

    def test_protected_version_keeps_its_component_source(self):
        # A protected component binary keeps its source set alive too, the
        # same way a kept or spaced-meta-pinned version does.
        bindir, srcdir = self.suite()
        make_deb(bindir, "spaced-meta", "2.0-1", "all")
        make_deb(bindir, "marco", "1.26.2-6", "amd64")
        make_deb(bindir, "marco", "1.26.2-6+spaced12.26", "amd64")
        for name in ("marco_1.26.2-6.dsc", "marco_1.26.2-6+spaced12.26.dsc",
                     "marco_1.26.2.orig.tar.gz", "marco_1.26.2-6.debian.tar.xz",
                     "marco_1.26.2-6+spaced12.26.debian.tar.xz"):
            write(os.path.join(srcdir, name), "source fixture\n")
        # --keep 1 would prune the older marco revision and its sources, but
        # the pin passed by the Makefile protects it.
        dry = run_prune(["--keep", "1", "--protect", "marco=1.26.2-6", self.repo])
        self.assertEqual(dry.returncode, 0, dry.stderr)
        self.assertEqual(listed_would_delete(dry.stdout), set())


class MakefileTransitionProtectTest(unittest.TestCase):
    """The Makefile hands dependency.json's transition pins to the pruner.

    a08-10: a deliberately held-back Devuan package (the pinned xkb-data
    2.47-1 staged by scripts/iso/stage-transition-packages.sh) would be
    pruned as soon as it is published, leaving installed systems with an
    unsatisfiable keyboard-configuration dependency. The pruner's --protect
    mechanism already exists; what must not regress is the Makefile feeding
    those pins into the prune invocation it runs for `make apt-repo`.
    """

    def test_prune_invocation_protects_transition_pins(self):
        manifest = json.loads(
            open(os.path.join(REPO_ROOT, "dependency.json")).read())
        expected = [
            "%s=%s" % (entry["name"], entry["version"])
            for entry in manifest["projectDependencies"]["externalArtifacts"]
            if entry.get("stagingScript")
            == "scripts/iso/stage-transition-packages.sh"
        ]
        self.assertTrue(expected, "dependency.json declares no transition pin")
        proc = subprocess.run(
            ["make", "-n", "apt-repo"],
            cwd=REPO_ROOT, capture_output=True, text=True,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        for pin in expected:
            self.assertIn("--protect %s" % pin, proc.stdout)


class DpkgOrderingTest(FixtureCase):
    """Newest selection uses dpkg --compare-versions, never sort -V."""

    def test_dpkg_semantics_keep_the_dpkg_newest(self):
        # A genuine trap: dpkg ranks 1.0+~1 newer than 1.0-1, while
        # `sort -V` would rank 1.0-1 newest. With --keep 1 the pruner must
        # keep the dpkg-newest (1.0+~1) and prune 1.0-1.
        self.assertTrue(
            subprocess.run(
                ["dpkg", "--compare-versions", "1.0+~1", "gt", "1.0-1"],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            ).returncode == 0,
            "expected dpkg to rank 1.0+~1 above 1.0-1",
        )
        bindir, _ = self.suite()
        make_deb(bindir, "spaced-meta", "1.0", "all")
        make_deb(bindir, "trap-pkg", "1.0-1", "all")
        make_deb(bindir, "trap-pkg", "1.0+~1", "all")
        doomed = listed_would_delete(run_prune(["--keep", "1", self.repo]).stdout)
        self.assertIn("trap-pkg_1.0-1_all.deb", doomed)
        self.assertNotIn("trap-pkg_1.0+~1_all.deb", doomed)

    def test_revision_ordering_926_1_vs_926_1_6(self):
        # The task's named trap: 9.26-1 < 9.26.1-6 under dpkg. --keep 1 keeps
        # 9.26.1-6 and prunes 9.26-1.
        bindir, _ = self.suite()
        make_deb(bindir, "spaced-meta", "1.0", "all")
        make_deb(bindir, "rev-pkg", "9.26-1", "all")
        make_deb(bindir, "rev-pkg", "9.26.1-6", "all")
        doomed = listed_would_delete(run_prune(["--keep", "1", self.repo]).stdout)
        self.assertIn("rev-pkg_9.26-1_all.deb", doomed)
        self.assertNotIn("rev-pkg_9.26.1-6_all.deb", doomed)


if __name__ == "__main__":
    unittest.main()
