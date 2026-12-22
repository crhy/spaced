"""Live installer launcher checks for roadmap rows A06-4 and A06-5.

overlays/usr/local/bin/install-spaced-linux renames the live session's
/etc/fstab away for Calamares and puts it back from its EXIT trap. A06-4: a
run killed by an untrappable signal leaves /etc/fstab.orig.calamares behind,
and the next launch must restore it before the rename, or the session runs
without /etc/fstab for the rest of its life. A06-5: early exits must reach
the user through a zenity --error dialog (xmessage fallback), because the
desktop launcher has no terminal (issue #218).

Every run happens inside a private user+mount namespace (unshare) with a
throwaway /etc bind-mounted over the host's, a fake /usr/bin tree with a stub
calamares, and PATH shims for sudo/xhost/pgrep/findmnt/umount/swapoff/zenity/
xmessage. Nothing touches the host's /etc, services or display.

sysvinit-only project: nothing systemd here.
"""
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LAUNCHER = ROOT / "overlays/usr/local/bin/install-spaced-linux"


class InstallerLauncherTests(unittest.TestCase):
    def run_launcher(self, etc_files, pgrep_rc, findmnt_out, zenity=True):
        tmp = Path(tempfile.mkdtemp(prefix="launcher-"))
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        shim = tmp / "shim"
        etc = tmp / "etc"
        fakebin = tmp / "bin"
        calls = tmp / "calls.log"
        marker = tmp / "calamares-ran"
        for directory in (shim, etc, fakebin):
            directory.mkdir()
        for name, content in etc_files.items():
            (etc / name).write_text(content)

        def write(name, body):
            path = shim / name
            path.write_text("#!/bin/sh\n" + body)
            path.chmod(0o755)

        # sudo runs its command directly: inside the namespace this test is
        # root, so no credential path is needed. Leading sudo options are
        # skipped (--preserve-env=... is passed straight through by the real
        # sudo to the live session's command).
        write("sudo", 'while [ "${1#-}" != "$1" ]; do shift; done\nexec "$@"')
        write("xhost", "exit 0")
        write("pgrep", f"exit {pgrep_rc}")
        write("findmnt", f"printf '%s\\n' '{findmnt_out}'")
        write("umount", "exit 1")
        write("swapoff", "exit 0")
        write("xmessage", f'printf "xmessage %s\\n" "$@" >> {calls}')
        if zenity:
            write("zenity", f'printf "zenity %s\\n" "$@" >> {calls}')
        for tool in ("env", "awk", "sort", "mv"):
            shutil.copy(shutil.which(tool), shim / tool)
        shutil.copy(shutil.which("bash"), fakebin / "bash")
        shutil.copy("/bin/sh", fakebin / "sh")
        calamares = fakebin / "calamares"
        calamares.write_text('#!/bin/bash\nprintf ran > "$MARKER"\nexit 0\n')
        calamares.chmod(0o755)

        script = f"""
set -eu
mount --bind {etc} /etc
mount --bind {fakebin} /usr/bin
export PATH={shim}
export MARKER={marker} CALLS={calls}
/bin/bash {LAUNCHER}
"""
        result = subprocess.run(
            ["unshare", "--user", "--map-root-user", "--mount",
             "--propagation", "private", "bash", "-c", script],
            text=True, capture_output=True, timeout=120,
        )
        calls_log = calls.read_text() if calls.exists() else ""
        return result, etc, marker, calls_log

    def test_launcher_parses(self):
        result = subprocess.run(["bash", "-n", str(LAUNCHER)],
                                text=True, capture_output=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_leftover_orig_fstab_is_restored_before_the_rename(self):
        # A06-4: the previous run was killed by an untrappable signal, so its
        # cleanup never ran and the saved fstab is still there beside no fstab.
        # The next launch must put it back; the run then saves and restores it
        # again, leaving the same content in place.
        result, etc, marker, _ = self.run_launcher(
            {"fstab.orig.calamares": "ORIG"}, 1, "")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(marker.exists(), "calamares did not run")
        self.assertEqual((etc / "fstab").read_text(), "ORIG")
        self.assertFalse((etc / "fstab.orig.calamares").exists())

    def test_normal_fstab_path_is_unchanged(self):
        result, etc, marker, _ = self.run_launcher({"fstab": "CUR"}, 1, "")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(marker.exists(), "calamares did not run")
        self.assertEqual((etc / "fstab").read_text(), "CUR")
        self.assertFalse((etc / "fstab.orig.calamares").exists())

    def test_already_running_shows_a_zenity_error_dialog(self):
        result, _, _, calls = self.run_launcher({"fstab": "CUR"}, 0, "")
        self.assertEqual(result.returncode, 1)
        self.assertIn("already running", result.stderr)
        self.assertIn("--error", calls)
        self.assertIn("--text=The Spaced Linux installer is already running.",
                      calls)

    def test_mount_reset_failure_shows_a_zenity_error_dialog(self):
        result, _, _, calls = self.run_launcher(
            {"fstab": "CUR"}, 1, "/tmp/calamares-root-abc")
        self.assertEqual(result.returncode, 1)
        self.assertIn("--error", calls)
        self.assertIn("Could not release stale installer mount: /tmp/calamares-root-abc",
                      calls)

    def test_xmessage_is_the_fallback_when_zenity_is_missing(self):
        result, _, _, calls = self.run_launcher({"fstab": "CUR"}, 0, "",
                                                zenity=False)
        self.assertEqual(result.returncode, 1)
        self.assertIn("xmessage The Spaced Linux installer is already running.",
                      calls)


if __name__ == "__main__":
    unittest.main()