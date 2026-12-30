import os
from pathlib import Path
import subprocess
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "overlays/usr/local/bin/spaced-open-target"


class OpenTargetTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.home = self.root / "home"
        self.applications = self.home / ".local/share/applications"
        self.applications.mkdir(parents=True)
        self.log = self.root / "calls.log"
        for name in ("gtk-launch", "gio", "xdg-open", "notify-send"):
            fake = self.bin / name
            fake.write_text(
                "#!/bin/sh\n"
                f'printf \'%s\\n\' "{name} $*" >> "{self.log}"\n'
            )
            fake.chmod(0o755)
        self.env = os.environ | {
            "PATH": f"{self.bin}:{os.environ['PATH']}",
            "HOME": str(self.home),
        }

        self.env.pop("XDG_DATA_HOME", None)
        self.env.pop("XDG_DATA_DIRS", None)

    def tearDown(self):
        self.tmp.cleanup()

    def invoke(self, *args, cwd=None):
        return subprocess.run(
            ["bash", str(SCRIPT), *args], env=self.env, cwd=cwd,
            text=True, capture_output=True, check=False,
        )

    def calls(self):
        return self.log.read_text().splitlines() if self.log.exists() else []

    def marker(self, name):
        path = self.root / name
        return path.exists() and path.read_text().strip() == "ran"

    def test_no_argument_prints_usage(self):
        result = self.invoke()
        self.assertEqual(result.returncode, 2)
        self.assertIn("Usage:", result.stderr)
        self.assertEqual(self.calls(), [])

    def test_desktop_under_applications_uses_gtk_launch(self):
        desktop = self.applications / "myapp.desktop"
        desktop.write_text("[Desktop Entry]\nName=My App\nType=Application\nExec=x\n")
        self.invoke(str(desktop))
        self.assertEqual(self.calls(), ["gtk-launch myapp"])

    def test_desktop_outside_applications_uses_gio(self):
        desktop = self.root / "elsewhere/other.desktop"
        desktop.parent.mkdir()
        desktop.write_text("[Desktop Entry]\nName=Other\nType=Application\nExec=x\n")
        self.invoke(str(desktop))
        self.assertEqual(self.calls(), ["gio launch " + str(desktop)])

    def test_unregistered_applications_directory_uses_selected_file(self):
        desktop = self.root / "backup/applications/editor.desktop"
        desktop.parent.mkdir(parents=True)
        desktop.touch()
        (self.applications / desktop.name).touch()
        self.invoke(str(desktop))
        self.assertEqual(self.calls(), ["gio launch " + str(desktop)])

    def test_bare_id_known_to_gtk_launch(self):
        (self.applications / "knownapp.desktop").write_text(
            "[Desktop Entry]\nName=Known\nType=Application\nExec=x\n"
        )
        self.invoke("knownapp")
        self.assertEqual(self.calls(), ["gtk-launch knownapp"])

    def test_desktop_id_with_suffix_is_resolved_once(self):
        name = "org.example.Editor.desktop"
        (self.applications / name).touch()
        self.invoke(name, cwd=self.root)
        self.assertEqual(self.calls(), ["gtk-launch org.example.Editor"])
        # An explicit local file still wins over the installed ID.
        (self.root / name).touch()
        self.invoke(name, cwd=self.root)
        self.assertEqual(self.calls()[-1], "gio launch " + name)

    def test_bare_ids_follow_custom_data_search_paths(self):
        data = self.root / "user data"
        shared = self.root / "shared apps"
        self.env.update(XDG_DATA_HOME=str(data), XDG_DATA_DIRS=f"/missing::{shared}")
        for name, base in (("native", data), ("sandbox", data / "flatpak/exports/share"),
                           ("shared", shared)):
            applications = base / "applications"
            applications.mkdir(parents=True)
            (applications / f"{name}.desktop").touch()
            self.invoke(name)
        self.assertEqual(self.calls(), ["gtk-launch native", "gtk-launch sandbox",
                                        "gtk-launch shared"])

    def test_executable_file_runs_directly(self):
        script = self.root / "runnable.sh"
        script.write_text("#!/bin/sh\nprintf 'ran\\n' > " + str(self.root / "marker-exec") + "\n")
        script.chmod(0o755)
        self.invoke(str(script))
        self.assertTrue(self.marker("marker-exec"))
        self.assertEqual(self.calls(), [])

    def test_tilde_path_expands_to_home(self):
        # MATE runs shortcut commands without a shell, so "~" arrives literally.
        script = self.home / "my script.sh"
        script.write_text("#!/bin/sh\nprintf 'ran\\n' > " + str(self.root / "marker-tilde") + "\n")
        script.chmod(0o755)
        self.invoke("~/my script.sh")
        self.assertTrue(self.marker("marker-tilde"))

    def test_non_executable_shebang_script_runs_via_interpreter(self):
        script = self.root / "plain.sh"
        script.write_text("#!/bin/sh\nprintf 'ran\\n' > " + str(self.root / "marker-plain") + "\n")
        script.chmod(0o644)
        self.invoke(str(script))
        self.assertTrue(self.marker("marker-plain"))
        self.assertEqual(self.calls(), [])

    def test_non_executable_script_with_crlf_shebang(self):
        script = self.root / "windows script.py"
        script.write_bytes(b"#!/usr/bin/env python3\r\nprint('ready')\r\n")
        result = self.invoke(str(script))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "ready\n")

    def test_plain_file_opens_with_xdg(self):
        document = self.root / "notes.txt"
        document.write_text("just text\n")
        self.invoke(str(document))
        self.assertEqual(self.calls(), ["xdg-open " + str(document)])

    def test_directory_opens_with_xdg(self):
        folder = self.root / "a-folder"
        folder.mkdir()
        self.invoke(str(folder))
        self.assertEqual(self.calls(), ["xdg-open " + str(folder)])

    def test_relative_name_in_cwd_runs_from_cwd_not_path(self):
        # A bare name that exists here must run here; bash would otherwise
        # search PATH and the helper would die with status 127.
        decoy = self.bin / "rel.sh"
        decoy.write_text("#!/bin/sh\nprintf 'ran\n' > " + str(self.root / "marker-decoy") + "\n")
        decoy.chmod(0o755)
        script = self.root / "rel.sh"
        script.write_text("#!/bin/sh\nprintf 'ran\n' > " + str(self.root / "marker-relative") + "\n")
        script.chmod(0o755)
        result = self.invoke("rel.sh", cwd=self.root)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(self.marker("marker-relative"))
        self.assertFalse(self.marker("marker-decoy"))
        self.assertEqual(self.calls(), [])

    def test_missing_target_notifies_and_fails(self):
        result = self.invoke("does-not-exist")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(
            self.calls(),
            ["notify-send Shortcut target not found does-not-exist"],
        )


if __name__ == "__main__":
    unittest.main()
