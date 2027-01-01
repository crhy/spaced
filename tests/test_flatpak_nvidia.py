"""Flatpak apps get the graphics files of the NVIDIA driver that is loaded."""
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "overlays/usr/local/bin/spaced-flatpak-nvidia"
RUNTIME = "org.freedesktop.Platform.GL.nvidia-620-70-10"


class FlatpakNvidiaTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.bin = self.home / "bin"
        self.bin.mkdir()
        (self.home / "version").write_text("NVRM version")
        (self.home / "apps").write_text("org.videolan.VLC\n")
        (self.home / "runtimes").write_text("org.freedesktop.Platform.GL.nvidia-610-43-02\n")
        self.fake("flatpak", 'echo "$*" >> "$HOME/calls"\n'
                  'case "$*" in\n'
                  '  --gl-drivers) printf "nvidia-620-70-10\\ndefault\\nhost\\n" ;;\n'
                  '  "list --runtime"*) cat "$HOME/runtimes" ;;\n'
                  '  "list --app"*) cat "$HOME/apps" ;;\n'
                  '  install*) [ ! -e "$HOME/offline" ] || { echo "error: no network"; exit 1; }\n'
                  f'    echo {RUNTIME} >> "$HOME/runtimes" ;;\n'
                  'esac')
        self.fake("notify-send", 'echo "$*" >> "$HOME/notices"')
        self.fake("logger", 'echo "$*" >> "$HOME/log"')

    def fake(self, name, body):
        path = self.bin / name
        path.write_text(f"#!/bin/bash\n{body}\n")
        path.chmod(0o755)

    def read(self, name):
        path = self.home / name
        return path.read_text() if path.exists() else ""

    def run_script(self, groups="rhy sudo"):
        env = dict(os.environ, HOME=str(self.home), XDG_CONFIG_HOME=str(self.home / "config"),
                   PATH=f"{self.bin}:{os.environ['PATH']}", SPACED_FLATPAK_REAL=str(self.bin / "flatpak"),
                   SPACED_NVIDIA_VERSION_FILE=str(self.home / "version"), SPACED_USER_GROUPS=groups,
                   SPACED_FLATPAK_NVIDIA_WAITS="0 0")
        return subprocess.run(["bash", str(SCRIPT)], env=env, timeout=30).returncode

    def test_a_new_driver_gets_its_runtime_for_everyone(self):
        self.assertEqual(self.run_script(), 0)
        self.assertIn(f"install --system -y --noninteractive flathub runtime/{RUNTIME}//1.4", self.read("calls"))
        self.assertIn("ready", self.read("notices"))

    def test_a_standard_user_gets_it_without_a_password(self):
        self.assertEqual(self.run_script("guest"), 0)
        self.assertIn("install --user ", self.read("calls"))

    def test_nothing_happens_when_there_is_nothing_to_do(self):
        for case in ("present", "no apps", "no nvidia"):
            with self.subTest(case):
                (self.home / "calls").unlink(missing_ok=True)
                if case == "present":
                    (self.home / "runtimes").write_text(RUNTIME + "\n")
                elif case == "no apps":
                    (self.home / "runtimes").write_text("")
                    (self.home / "apps").write_text("")
                else:
                    (self.home / "version").unlink()
                self.assertEqual(self.run_script(), 0)
                self.assertNotIn("install", self.read("calls"))
                self.assertEqual(self.read("notices"), "")

    def test_a_failure_is_logged_every_time_and_shown_once(self):
        (self.home / "offline").touch()
        self.assertEqual([self.run_script(), self.run_script()], [1, 1])
        self.assertEqual(self.read("log").count("no network"), 2)
        self.assertEqual(self.read("notices").count("cannot use the NVIDIA card"), 1)
        (self.home / "offline").unlink()
        self.assertEqual(self.run_script(), 0)

    def test_it_ships_and_runs_at_login(self):
        name = "etc/xdg/autostart/spaced-flatpak-nvidia.desktop"
        self.assertIn("Exec=/usr/local/bin/spaced-flatpak-nvidia\n", (ROOT / "overlays" / name).read_text())
        self.assertIn(name, (ROOT / "scripts/iso/build-local-packages.sh").read_text())
        self.assertTrue(os.access(SCRIPT, os.X_OK))


if __name__ == "__main__":
    unittest.main()
