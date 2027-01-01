"""The theme photographer must show each theme with its own icons and frames."""
import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/vm/qemu/website-theme-shots.sh"


class WebsiteThemeShots(unittest.TestCase):
    def test_the_switch_sets_icons_pointer_and_frames_of_the_theme(self):
        helper = re.search(r"cat > /usr/local/bin/spaced-shot-theme <<'EOT'\n(.*?)\nEOT\n",
                           SCRIPT.read_text(), re.S).group(1)
        helper = helper.replace("/usr/share/", f"{ROOT}/overlays/usr/share/")
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            log = home / "log"
            fake = home / "gsettings"
            fake.write_text(f'#!/bin/sh\necho "$@" >> "{log}"\n')
            fake.chmod(0o755)
            (home / ".config/spaced").mkdir(parents=True)
            (home / ".config/spaced/applied-theme").write_text("win7\n")
            subprocess.run(["sh", "-c", helper, "sh", "win7"], check=True, timeout=10,
                           env={**os.environ, "HOME": tmp, "PATH": f"{tmp}:{os.environ['PATH']}"})
            calls = log.read_text().splitlines()
        self.assertEqual(calls, [
            "set org.mate.interface icon-theme Spaced-Icons-Win7",
            "set org.mate.peripherals-mouse cursor-theme Spaced-Cursors",
            "set org.mate.Marco.general theme Spaced-Win7",
            "set org.mate.interface gtk-theme Spaced-Win7",
        ])


if __name__ == "__main__":
    unittest.main()
