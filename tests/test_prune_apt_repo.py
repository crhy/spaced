"""Offline tests for scripts/prune-apt-repo.sh (f478).

The pruner is real, offline, headless logic: it groups superseded .deb and
Marco source files in a Spaced APT checkout and selects the old ones for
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


def make_deb(deb_dir, pkg, version, arch, depends=None):
    """Build a minimal .deb (control + empty payload) with dpkg-deb.

    Returns the path of the produced .deb. The control file carries
    Package/Version/Architecture and, when given, a Depends line so the
    fixture can carry exact "(= X)" pins.
    """
    stage = tempfile.mkdtemp(prefix="prune-stage-")
    try:
        debian = os.path.join(stage, "DEBIAN")
        os.makedirs(debian)
        lines = [
            "Package: %s" % pkg,
            "Version: %s" % version,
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

    def test_protect_without_value_exits_two(self):
        proc = run_prune(["--protect"])
        self.assertEqual(proc.returncode, 2)
        self.assertIn("prune-apt-repo.sh", proc.stderr)
        self.assertNotIn("Unknown option", proc.stderr)

    def test_protect_from_without_value_exits_two(self):
        proc = run_prune(["--protect-from"])
        self.assertEqual(proc.returncode, 2)
        self.assertIn("prune-apt-repo.sh", proc.stderr)
        self.assertNotIn("Unknown option", proc.stderr)

    def test_protect_equals_form_accepted(self):
        # --protect=x parses like --keep=x does: the value is accepted (a
        # missing-dists repo fails later, not on parsing).
        missing = tempfile.mkdtemp(prefix="prune-nodists-")
        try:
            proc = run_prune(["--protect=xkb-data", missing])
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


class ProtectTest(FixtureCase):
    """--protect globs and --protect-from manifests protect held-back packages.

    a08-10: a deliberately held-back Devuan package (the pinned xkb-data
    2.47-1) must survive pruning once it is published, so installed systems
    keep an installable dependency.
    """

    def _build(self):
        bindir, srcdir = self.suite()
        make_deb(bindir, "spaced-meta", "1.0-1", "all")
        for v in ("2.46-1", "2.47-1", "2.48-1"):
            make_deb(bindir, "xkb-data", v, "all")
        for v in ("1.0-1", "1.0-2", "1.0-3"):
            make_deb(bindir, "foo", v, "all")
            make_deb(bindir, "bar", v, "all")
        return bindir, srcdir

    def test_protect_keeps_every_version_and_others_still_prune(self):
        bindir, _ = self._build()
        baseline = listed_would_delete(run_prune([self.repo]).stdout)
        self.assertIn("xkb-data_2.46-1_all.deb", baseline)

        dry = run_prune(["--protect", "xkb-data", self.repo])
        self.assertEqual(dry.returncode, 0)
        doomed = listed_would_delete(dry.stdout)
        for name in ("xkb-data_2.46-1_all.deb", "xkb-data_2.47-1_all.deb",
                     "xkb-data_2.48-1_all.deb"):
            self.assertNotIn(name, doomed, "%s must survive" % name)
        # Other packages still prune: with KEEP=2 only the oldest falls out.
        self.assertIn("foo_1.0-1_all.deb", doomed)
        self.assertIn("bar_1.0-1_all.deb", doomed)
        self.assertNotIn("foo_1.0-3_all.deb", doomed)

    def test_protect_apply_leaves_every_version_on_disk(self):
        bindir, _ = self._build()
        applied = run_prune(["--protect", "xkb-data", "--apply", self.repo])
        self.assertEqual(applied.returncode, 0)
        for v in ("2.46-1", "2.47-1", "2.48-1"):
            path = os.path.join(bindir, "xkb-data_%s_all.deb" % v)
            self.assertTrue(os.path.exists(path), "apply deleted %s" % path)
        self.assertFalse(
            os.path.exists(os.path.join(bindir, "foo_1.0-1_all.deb")))
        self.assertTrue(
            os.path.exists(os.path.join(bindir, "foo_1.0-3_all.deb")))

    def test_protect_glob_keeps_matching_marco_sources(self):
        bindir, srcdir = self.suite()
        make_deb(bindir, "spaced-meta", "1.0-1", "all")
        make_deb(bindir, "libmarco-private2", "1.26.1-1", "amd64")
        make_deb(bindir, "libmarco-private2", "1.26.2-6", "amd64")
        for name in ("marco_1.26.1-1.dsc", "marco_1.26.1.orig.tar.xz",
                     "marco_1.26.1-1.debian.tar.xz",
                     "marco_1.26.2-6.dsc", "marco_1.26.2.orig.tar.xz",
                     "marco_1.26.2-6.debian.tar.xz"):
            write(os.path.join(srcdir, name), "source fixture\n")
        # Without protection (--keep 1): libmarco-private2 1.26.1-1 and the Marco
        # sources matching only that version prune.
        base = listed_would_delete(run_prune(["--keep", "1", self.repo]).stdout)
        self.assertIn("libmarco-private2_1.26.1-1_amd64.deb", base)
        self.assertIn("marco_1.26.1.orig.tar.xz", base)
        # Protected: every libmarco-* version survives, and its versions join
        # the kept Marco versions, so the matching source archives survive too.
        prot = run_prune(["--keep", "1", "--protect", "libmarco-*", self.repo])
        self.assertEqual(prot.returncode, 0)
        protected = listed_would_delete(prot.stdout)
        for name in ("libmarco-private2_1.26.1-1_amd64.deb",
                     "libmarco-private2_1.26.2-6_amd64.deb",
                     "marco_1.26.1-1.dsc", "marco_1.26.1.orig.tar.xz",
                     "marco_1.26.1-1.debian.tar.xz"):
            self.assertNotIn(name, protected, "%s must survive" % name)

    def test_protect_from_manifest_and_protect_combine(self):
        bindir, _ = self._build()
        manifest = os.path.join(self.work, "dependency.json")
        write(manifest, json.dumps({
            "projectDependencies": {
                "externalArtifacts": [
                    {"name": "xkb-data", "version": "2.47-1",
                     "stagingScript": "scripts/iso/stage-transition-packages.sh",
                     "reason": "fixture transition pin"},
                ],
            },
        }))
        # --protect-from protects the manifest names; --protect adds globs on
        # top of them (both feed the same protection check).
        dry = run_prune(["--protect-from", manifest, "--protect", "bar",
                         self.repo])
        self.assertEqual(dry.returncode, 0)
        doomed = listed_would_delete(dry.stdout)
        for name in ("xkb-data_2.46-1_all.deb", "xkb-data_2.47-1_all.deb",
                     "xkb-data_2.48-1_all.deb",
                     "bar_1.0-1_all.deb", "bar_1.0-2_all.deb",
                     "bar_1.0-3_all.deb"):
            self.assertNotIn(name, doomed, "%s must survive" % name)
        self.assertIn("foo_1.0-1_all.deb", doomed)

    def test_missing_manifest_exits_one_and_deletes_nothing(self):
        bindir, _ = self._build()
        missing = os.path.join(self.work, "no-such-dependency.json")
        proc = run_prune(["--protect-from", missing, "--apply", self.repo])
        self.assertEqual(proc.returncode, 1)
        self.assertIn("Error", proc.stderr)
        self.assertIn("--protect-from", proc.stderr)
        for name in ("xkb-data_2.46-1_all.deb", "foo_1.0-1_all.deb",
                     "bar_1.0-1_all.deb", "spaced-meta_1.0-1_all.deb"):
            self.assertTrue(os.path.exists(os.path.join(bindir, name)))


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
