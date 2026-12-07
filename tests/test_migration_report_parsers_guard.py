"""Direct guards for the never-tested pure helpers of the migration report.

test_migration_report.py only drives the whole script through subprocess and
never names normalize, flatpak_id or parse_desktop, so those three never show
up in any test name-search. Here the pure-helper head of the script
(everything before SNAPSHOT=0: only function definitions and variable
assignments) is cut into a temp file and sourced, and the helpers are called
directly. The script body is never run: no $APP_SET, no flatpak, no apt, no
network, no real $HOME inventory.
"""

from pathlib import Path
import shlex
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "overlays/usr/local/bin/spaced-migration-report"


class MigrationReportParsersGuardTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        head = subprocess.run(
            ["sed", "/^SNAPSHOT=0/,$d", str(SCRIPT)],
            capture_output=True, text=True, check=True,
        ).stdout
        self.head = self.root / "head.sh"
        self.head.write_text(head, encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def call(self, command):
        """Run one helper in a sourced head; returns (stdout, returncode)."""
        result = subprocess.run(
            ["bash", "-c", f"set +e; . {shlex.quote(str(self.head))}; {command}"],
            capture_output=True, text=True, check=False,
        )
        return result.stdout, result.returncode

    # normalize: tr 'A-Z-_' 'a-z  ' then tr -d '[:punct:][:space:]' - the
    # newline of the printf line is dropped with every other space, so the
    # stdout is exactly the name (no trailing newline), even for the empty
    # name.
    def test_normalize_pins_the_case_and_punctuation_fold(self):
        for raw, want in [
            ("Firefox", "firefox"),
            ("X-Cart", "xcart"),
            ("My App!!", "myapp"),
            ("  Spaces  ", "spaces"),
            ("a.b/c", "abc"),
            ("firefox_wm", "firefoxwm"),
            ("", ""),
        ]:
            with self.subTest(raw=raw):
                out, rc = self.call(f"normalize {shlex.quote(raw)}")
                self.assertEqual(rc, 0)
                self.assertEqual(out, want)

    # flatpak_id: the first "flatpak run" argument that has a dot and is not
    # a flag; else the source basename minus .desktop when it has a dot;
    # else rc 1 with no stdout.
    def test_flatpak_id_pins_the_run_id_and_source_fallback(self):
        out, rc = self.call("flatpak_id 'flatpak run org.gimp.GIMP --foo' src")
        self.assertEqual(rc, 0)
        self.assertEqual(out, "org.gimp.GIMP\n")
        out, rc = self.call(
            "flatpak_id 'not-flatpak gedit' "
            "'/usr/share/applications/org.vim.gvim.desktop'")
        self.assertEqual(rc, 0)
        self.assertEqual(out, "org.vim.gvim\n")
        out, rc = self.call(
            "flatpak_id 'flatpak run --sandbox' '/path/firejail.app.desktop'")
        self.assertEqual(rc, 0)
        self.assertEqual(out, "firejail.app\n")
        out, rc = self.call(
            "flatpak_id gedit '/usr/share/applications/gedit.desktop'")
        self.assertEqual(rc, 1)
        self.assertEqual(out, "")
        out, rc = self.call("flatpak_id '' src")
        self.assertEqual(rc, 1)
        self.assertEqual(out, "")

    # parse_desktop: name<TAB>exec<TAB>file only from the [Desktop Entry]
    # section, and only when it has BOTH Name= and Exec=.
    def test_parse_desktop_pins_the_section_scope_and_both_keys_required(self):
        full = self.root / "gimp.desktop"
        full.write_text(
            "[Desktop Entry]\n"
            "Name=GIMP\n"
            "Exec=flatpak run org.gimp.GIMP\n"
            "[Other]\n"
            "Name=Ignored\n",
            encoding="utf-8",
        )
        out, rc = self.call(f"parse_desktop {shlex.quote(str(full))}")
        self.assertEqual(rc, 0)
        self.assertEqual(out,
                         f"GIMP\tflatpak run org.gimp.GIMP\t{full}\n")
        no_exec = self.root / "no-exec.desktop"
        no_exec.write_text("Name=GIMP\n", encoding="utf-8")
        out, rc = self.call(f"parse_desktop {shlex.quote(str(no_exec))}")
        self.assertEqual(rc, 1)
        self.assertEqual(out, "")
        out, rc = self.call("parse_desktop /nonexistent")
        self.assertEqual(rc, 1)
        self.assertEqual(out, "")


if __name__ == "__main__":
    unittest.main()
