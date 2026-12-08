"""Issue #449 part 1: a restore point before every update, and "Undo last update".

The helper is exercised against a fake `timeshift` on PATH that really creates
snapshot directories under SPACED_UPDATE_TEST_SNAPSHOT_DIR, so retention and
the undo pick are checked against what the helper reads back. Spaced is Devuan
+ sysvinit: nothing here may call systemctl or install a systemd unit.

The desktop-application facts are read from the source with the AST (the
pattern tests/test_f620_update_status.py uses), so they hold without a
display and without PyGObject.
"""
import ast
import os
import subprocess
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
HELPER = ROOT / "overlays/usr/lib/spaced-linux/spaced-update-helper"
GUI = ROOT / "overlays/usr/lib/spaced-linux/spaced-update.py"

FAKE_TIMESHIFT = r"""#!/bin/bash
printf 'timeshift %s\n' "$*" >> "$TEST_STATE/commands"
snapdir="$SPACED_UPDATE_TEST_SNAPSHOT_DIR"
mkdir -p "$snapdir"
mode='' name='' comment=''
while (( $# )); do
    case "$1" in
        --create) mode=create ;;
        --restore) mode=restore ;;
        --delete) mode=delete ;;
        --comments) comment="$2"; shift ;;
        --snapshot) name="$2"; shift ;;
    esac
    shift
done
case "$mode" in
    create)
        if (( FAKE_TIMESHIFT_STATUS != 0 )); then
            printf 'timeshift: could not create the snapshot\n' >&2
            exit "$FAKE_TIMESHIFT_STATUS"
        fi
        seq_file="$snapdir/.seq"
        number=$(cat "$seq_file" 2>/dev/null || printf 0)
        number=$((number + 1))
        printf '%s\n' "$number" > "$seq_file"
        stamp=$(date -d "@$((SEED_EPOCH + number))" +%Y-%m-%d_%H-%M-%S)
        mkdir -p "$snapdir/$stamp"
        printf '{\n  "comments": "%s"\n}\n' "$comment" > "$snapdir/$stamp/info.json"
        ;;
    restore)
        [[ -n $name ]] || { printf 'timeshift: --restore without a snapshot\n' >&2; exit 2; }
        [[ -d "$snapdir/$name" ]] || { printf 'timeshift: no such snapshot %s\n' "$name" >&2; exit 1; }
        (( FAKE_TIMESHIFT_STATUS == 0 )) || exit "$FAKE_TIMESHIFT_STATUS"
        ;;
    delete)
        rm -rf "$snapdir/$name"
        ;;
esac
exit 0
"""


class SnapshotUndoTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.state = Path(self.temp.name)
        self.fakebin = self.state / "bin"
        self.fakebin.mkdir()
        self.snapshots = self.state / "snapshots"
        self.snapshots.mkdir()
        self.log = self.state / "commands"
        self.guard = self.state / "spaced-update-apt-guard"
        self.guard.write_text("#!/bin/bash\nexit 0\n")
        self.guard.chmod(0o755)

        self.command("timeshift", FAKE_TIMESHIFT)
        self.command("apt-get", r"""
printf 'apt-get %s\n' "$*" >> "$TEST_STATE/commands"
exit 0
""")
        self.command("apt", r"""
printf 'apt %s\n' "$*" >> "$TEST_STATE/commands"
if [[ "$1" == list ]]; then
    for ((i = 0; i < FAKE_UPGRADABLE; i++)); do
        printf 'libfoo%d/stable %s [upgradable from: 1.0]\n' "$i" "1.$i"
    done
fi
exit 0
""")
        self.command("dpkg", 'printf \'dpkg %s\\n\' "$*" >> "$TEST_STATE/commands"\nexit 0')
        self.command("dpkg-query", "printf 'installed\\n'")
        self.command("apt-mark", "exit 0")
        self.command("uname", "printf '6.1.0-99-amd64\\n'")
        self.command("update-initramfs", "exit 0")
        self.command("update-grub", "exit 0")
        self.command("flatpak", "exit 0")
        self.command("findmnt", r"""
case " $* " in
    *" FSTYPE "*) printf '%s\n' "$ROOT_FSTYPE" ;;
    *" SOURCE "*) printf '%s\n' /dev/vda1 ;;
    *) exit 1 ;;
esac
""")

        self.env = dict(
            os.environ,
            PATH=str(self.fakebin) + os.pathsep + os.environ["PATH"],
            TEST_STATE=str(self.state),
            SPACED_UPDATE_TEST="1",
            SPACED_UPDATE_TEST_GUARD=str(self.guard),
            SPACED_UPDATE_TEST_SNAPSHOT_DIR=str(self.snapshots),
            SPACED_UPDATE_TEST_SESSION_PAYLOAD=str(
                ROOT / "overlays/usr/lib/spaced-linux/spaced-policy-rc.d"
            ),
            SPACED_UPDATE_TEST_SESSION_POLICY=str(self.state / "policy-rc.d"),
            ROOT_FSTYPE="ext4",
            FAKE_TIMESHIFT_STATUS="0",
            FAKE_UPGRADABLE="4",
            # 2026-02-01, so a snapshot the fake timeshift creates is newer
            # than every snapshot a test plants by hand.
            SEED_EPOCH="1769904000",
        )

    def command(self, name, body):
        path = self.fakebin / name
        path.write_text("#!/bin/bash\n" + body + "\n")
        path.chmod(0o755)

    def run_helper(self, *args, **overrides):
        env = dict(self.env, **overrides)
        return subprocess.run(
            ["bash", str(HELPER), *args],
            env=env,
            capture_output=True,
            text=True,
            timeout=60,
        )

    def commands(self):
        if not self.log.exists():
            return []
        return self.log.read_text().splitlines()

    def make_snapshot(self, name, comment):
        directory = self.snapshots / name
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "info.json").write_text(
            '{\n  "comments": "%s"\n}\n' % comment
        )

    def update_snapshots(self):
        """Names of the surviving "Before update" snapshots, newest first."""
        names = []
        for directory in sorted(self.snapshots.iterdir(), reverse=True):
            info = directory / "info.json"
            if not info.is_file():
                continue
            comment = info.read_text().split('"comments": "')[1].split('"')[0]
            if comment.startswith("Before update "):
                names.append(directory.name)
        return names

    def test_restore_point_is_taken_before_the_first_package_transaction(self):
        result = self.run_helper("all")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        lines = self.commands()
        created = next(index for index, line in enumerate(lines)
                       if line.startswith("timeshift --create"))
        planned = next(index for index, line in enumerate(lines)
                       if "--simulate" in line and "dist-upgrade" in line)
        installed = next(index for index, line in enumerate(lines)
                         if "-y" in line and "dist-upgrade spaced-meta" in line)
        self.assertLess(created, planned)
        self.assertLess(created, installed)
        self.assertIn("Restore point saved: Before update ", result.stdout)
        self.assertIn("SPACED_STEP:2:Taking a restore point", result.stdout)

    def test_restore_point_comment_counts_the_upgradable_packages(self):
        self.run_helper("all", FAKE_UPGRADABLE="7")
        created = next(line for line in self.commands()
                       if line.startswith("timeshift --create"))
        self.assertRegex(created, r"--comments Before update \d{4}-\d{2}-\d{2}, 7 packages")

    def test_selected_install_also_takes_a_restore_point(self):
        result = self.run_helper("apt-install", "libfoo")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        lines = self.commands()
        created = next(index for index, line in enumerate(lines)
                       if line.startswith("timeshift --create"))
        installed = next(index for index, line in enumerate(lines)
                         if "--only-upgrade" in line and "install libfoo" in line)
        self.assertLess(created, installed)
        created_line = next(line for line in lines
                            if line.startswith("timeshift --create"))
        self.assertIn("--comments Before update", created_line)
        self.assertIn(", 1 packages", created_line)

    def test_retention_keeps_three_update_snapshots_and_never_touches_others(self):
        self.make_snapshot("2026-01-01_00-00-01", "Fresh install")
        for day in range(2, 6):
            self.make_snapshot("2026-01-0%d_00-00-01" % day,
                               "Before update 2026-01-0%d, 3 packages" % day)
        result = self.run_helper("all")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        kept = self.update_snapshots()
        self.assertEqual(len(kept), 3, kept)
        self.assertIn("2026-01-04_00-00-01", kept)
        self.assertIn("2026-01-05_00-00-01", kept)
        self.assertNotIn("2026-01-02_00-00-01", kept)
        self.assertNotIn("2026-01-03_00-00-01", kept)
        self.assertTrue((self.snapshots / "2026-01-01_00-00-01").is_dir(),
                        "the Fresh install snapshot must survive")

    def test_a_failed_restore_point_stops_before_any_package_change(self):
        result = self.run_helper("all", FAKE_TIMESHIFT_STATUS="1")
        self.assertEqual(result.returncode, 4, result.stdout + result.stderr)
        self.assertIn("could not save a restore point", result.stdout)
        self.assertNotIn("-y dist-upgrade spaced-meta", "\n".join(self.commands()))
        self.assertNotIn("--simulate", "\n".join(self.commands()))

    def test_the_user_can_opt_out_and_the_update_then_runs(self):
        result = self.run_helper("all", "--without-restore-point")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("Updating without a restore point, as chosen.", result.stdout)
        self.assertNotIn("timeshift --create", "\n".join(self.commands()))
        self.assertIn("-y dist-upgrade spaced-meta", "\n".join(self.commands()))

    def test_the_opt_out_flag_is_accepted_for_selected_installs(self):
        result = self.run_helper("apt-install", "--without-restore-point", "libfoo")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertNotIn("timeshift --create", "\n".join(self.commands()))
        self.assertIn("install libfoo", "\n".join(self.commands()))

    def test_undo_restores_the_newest_update_snapshot(self):
        self.make_snapshot("2026-01-05_00-00-01", "Fresh install")
        self.make_snapshot("2026-01-02_00-00-01", "Before update 2026-01-02, 3 packages")
        self.make_snapshot("2026-01-04_00-00-01", "Before update 2026-01-04, 5 packages")
        result = self.run_helper("undo-last")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        restored = next(line for line in self.commands()
                        if line.startswith("timeshift --restore"))
        self.assertIn("--snapshot 2026-01-04_00-00-01", restored)
        self.assertIn("--skip-grub", restored)
        self.assertIn("--yes", restored)
        self.assertIn("SPACED_STEP:100:System files restored", result.stdout)

    def test_undo_reports_when_there_is_nothing_to_undo(self):
        self.make_snapshot("2026-01-01_00-00-01", "Fresh install")
        result = self.run_helper("undo-last")
        self.assertEqual(result.returncode, 1)
        self.assertIn("no restore point taken before an update was found",
                      result.stdout)
        self.assertNotIn("timeshift --restore", "\n".join(self.commands()))

    def test_undo_failure_is_reported(self):
        self.make_snapshot("2026-01-02_00-00-01", "Before update 2026-01-02, 3 packages")
        result = self.run_helper("undo-last", FAKE_TIMESHIFT_STATUS="1")
        self.assertEqual(result.returncode, 1)
        self.assertIn("could not be restored", result.stdout)

    def test_a_live_session_never_snapshots(self):
        result = self.run_helper("all", ROOT_FSTYPE="overlay")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("Skipping the restore point for the live session.",
                      result.stdout)
        self.assertNotIn("timeshift --create", "\n".join(self.commands()))

    def test_nothing_here_reaches_for_systemd(self):
        """Devuan is sysvinit: no systemctl call and no systemd unit anywhere."""
        for path in (HELPER, GUI):
            source = path.read_text()
            self.assertNotIn("systemctl", source, path.name)
            self.assertNotIn("systemd-run", source, path.name)
        self.assertNotIn("systemd", GUI.read_text(), "the GUI must not name systemd")
        # The helper's only systemd words are the sysvinit refusal list.
        for line in HELPER.read_text().splitlines():
            if "systemd" in line:
                self.assertTrue(
                    "Inst:" in line or "Remv:" in line or "Refusing" in line,
                    line,
                )
        for unit in (ROOT / "overlays").rglob("*.service"):
            self.fail("a systemd unit is installed: %s" % unit)


class DesktopApplicationTests(unittest.TestCase):
    """The GUI side: the undo button, the restore-point stage and the opt-out."""

    @classmethod
    def setUpClass(cls):
        cls.source = GUI.read_text()
        cls.tree = ast.parse(cls.source)

    def helpers(self, name):
        return [node for node in ast.walk(self.tree)
                if isinstance(node, ast.FunctionDef) and node.name == name]

    def test_the_undo_button_exists_and_asks_before_restoring(self):
        self.assertIn('Gtk.Button(label="Undo Last Update…")', self.source)
        self.assertIn('self.undobtn.connect("clicked", self.do_undo_update)',
                      self.source)
        self.assertIn("UNDO_UPDATE_TEXT", self.source)
        self.assertIn("home folders are never touched", self.source)
        self.assertIn("Restart your computer", self.source)

    def test_the_undo_runs_the_helper_without_a_gui_timeout(self):
        worker = self.helpers("_undo_worker")
        self.assertEqual(len(worker), 1)
        body = ast.get_source_segment(self.source, worker[0])
        self.assertIn('"undo-last"', body)
        self.assertIn("pkexec", body)
        self.assertNotIn("timeout=", body)
        self.assertNotIn(".kill(", body)

    def test_the_restore_point_stage_precedes_the_install(self):
        worker = self.helpers("_install_worker")
        self.assertEqual(len(worker), 1)
        body = ast.get_source_segment(self.source, worker[0])
        self.assertIn('"Making a restore point"', body)
        self.assertIn("SNAPSHOT_FAILED_STATUS", body)
        self.assertIn("--without-restore-point", body)

    def test_the_full_update_offers_the_opt_out_too(self):
        worker = self.helpers("_os_update_worker")
        self.assertEqual(len(worker), 1)
        body = ast.get_source_segment(self.source, worker[0])
        self.assertIn("--without-restore-point", body)
        self.assertIn("SNAPSHOT_FAILED_STATUS", body)

    def test_the_opt_out_dialog_keeps_the_restore_point_the_default(self):
        handler = self.helpers("_on_restore_point_response")
        self.assertEqual(len(handler), 1)
        body = ast.get_source_segment(self.source, handler[0])
        self.assertIn("ResponseType.APPLY", body)
        self.assertIn("set_default_response(Gtk.ResponseType.CANCEL)",
                      ast.get_source_segment(self.source,
                                             self.helpers("_restore_point_failed")[0]))

    def test_the_gui_and_the_helper_agree_on_the_failure_status(self):
        gui_value = None
        helper_value = None
        for node in self.tree.body:
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name) and target.id == "SNAPSHOT_FAILED_STATUS":
                        gui_value = node.value.value
        helper_source = HELPER.read_text()
        for line in helper_source.splitlines():
            if line.startswith("SNAPSHOT_FAILED_STATUS="):
                helper_value = int(line.split("=", 1)[1])
        self.assertEqual(gui_value, helper_value)


if __name__ == "__main__":
    unittest.main()