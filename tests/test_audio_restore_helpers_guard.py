"""Direct guard for the never-tested pure helper of the audio restore script.

test_audio_restore.py only drives the whole script through subprocess and
never names valid_profile_token, so it never shows up in any test name-search
(`git grep -cw valid_profile_token -- tests` is empty). Here the pure-helper
head of the script (everything before the `command -v pactl` guard on line
108: only function definitions and variable assignments) is cut into a temp
file and sourced, and the helper is called directly. The script body is never
run: no pactl, no sleep, no pulse loop, no real $HOME/.config/spaced writes.

valid_profile_token never writes stdout or stderr - only its exit code is
meaningful - so the harness echoes rc=$? and asserts stdout is exactly that
one line. The prelude (state_dir=${XDG_CONFIG_HOME:-$HOME/.config}/spaced)
runs at source time and needs HOME set under the script's `set -u`, so the
harness exports HOME into a temp dir. LC_ALL=C pins the ASCII-only bracket
class. Only valid_profile_token is ever called; read_current,
read_current_profiles, restore_profiles, save_profiles, save_current,
save_state and wait_for_pulse touch pactl, sleep or files and stay untouched.
"""

from pathlib import Path
import shlex
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "overlays/usr/local/bin/spaced-audio-restore"


class AudioRestoreHelpersGuardTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        head = subprocess.run(
            ["sed", "/^command -v pactl/,$d", str(SCRIPT)],
            capture_output=True, text=True, check=True,
        ).stdout
        self.head = self.root / "head.sh"
        self.head.write_text(head, encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def call(self, token):
        """Source the head and run valid_profile_token on one token.

        Returns (helper_rc, helper_stderr); the only stdout allowed is the
        harness's own rc=N line, which is asserted here. The token is passed
        as a positional argument, never interpolated into the shell, so any
        byte (spaces, TAB, newline, empty) is safe.
        """
        result = subprocess.run(
            ["env", f"HOME={self.root}", "LC_ALL=C", "bash", "-c",
             f"set +e; . {shlex.quote(str(self.head))}; "
             'valid_profile_token "$1"; echo rc=$?',
             "_", token],
            capture_output=True, text=True, check=False,
        )
        want_rc = result.stdout.splitlines()[0] if result.stdout else ""
        self.assertTrue(result.stdout.startswith("rc=") and
                        result.stdout.count("\n") == 1,
                        f"helper wrote unexpected stdout: {result.stdout!r}")
        return int(want_rc[3:]), result.stderr

    # Regex contract: [[ "$1" =~ ^[A-Za-z0-9_.:+-]+$ ]] - a full-string match
    # of the ASCII class only; empty fails, any space, slash, star, comma,
    # semicolon, '?' or non-ASCII byte fails.
    def test_valid_profile_token_accepts_the_class(self):
        for token in [
            "analog-stereo",
            "output:analog-stereo+input:analog-stereo",
            "+hw:0",
            "a.b:c+d-e_f",
            "Analog+HiFi",
            "a1+2",
            "+-",
            ".",
            ":",
            "_",
            "-",
            "a+b+c",
            "a.b.c",
            "a-b-c",
            "a_b_c",
            "-leading-dash",
        ]:
            with self.subTest(token=token):
                rc, err = self.call(token)
                self.assertEqual(rc, 0)
                self.assertEqual(err, "")

    def test_valid_profile_token_rejects_everything_else(self):
        for token in [
            "with space",
            "with/slash",
            "with*star",
            "a,b",
            "a;b",
            "a b c",
            "?",
            "unicode-héllo",
            "\t",
            "a\nb",
            "",
            " ",
            "\t",
            " a",
            "a ",
        ]:
            with self.subTest(token=token):
                rc, err = self.call(token)
                self.assertEqual(rc, 1)
                self.assertEqual(err, "")


if __name__ == "__main__":
    unittest.main()
