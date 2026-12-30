"""The Users app has no password restrictions (#669).

mate-user-admin 1.7.0 enabled the Confirm field only when libpwquality had no
complaint, so a password with a dictionary word could never be set. Spaced
rebuilds it with the strength check as advice only.
"""
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PATCH = ROOT / "patches/mate-user-admin/0001-password-strength-is-advice.patch"


class UserAdminPasswordAdviceTests(unittest.TestCase):
    def added_and_removed(self, filename):
        text = PATCH.read_text(encoding="utf-8")
        section = text.split(f"+++ b/src/{filename}", 1)[1].split("\n--- a/", 1)[0]
        added = "\n".join(l[1:] for l in section.splitlines() if l.startswith("+"))
        removed = "\n".join(l[1:] for l in section.splitlines() if l.startswith("-"))
        return added, removed

    def test_new_user_dialog_always_allows_confirming(self):
        added, removed = self.added_and_removed("user-admin.c")
        self.assertIn("gtk_widget_set_sensitive (dialog->priv->check_entry, TRUE);", added)
        self.assertIn("ComparePassword (dialog);", added)
        # The hard block (red hint, success = FALSE) is gone.
        self.assertIn('"red", 10, Message', removed)
        self.assertNotIn('"red"', added)
        self.assertNotIn("success = FALSE", added)

    def test_change_password_dialog_always_allows_confirming(self):
        added, removed = self.added_and_removed("user-password.c")
        self.assertIn("dialog->sensitive = TRUE;", added)
        self.assertNotIn("dialog->sensitive = FALSE;", added)
        self.assertIn("dialog->sensitive = FALSE;", removed)
        self.assertNotIn('"red"', added)

    def test_the_build_uses_the_patch_and_the_pinned_sources(self):
        build = (ROOT / "scripts/iso/build-mate-user-admin.sh").read_text(encoding="utf-8")
        self.assertIn('PATCHES="$ROOT/patches/mate-user-admin"', build)
        self.assertIn("VERSION=1.7.0-2+spaced27.1", build)
        sums = (ROOT / "patches/mate-user-admin/sources.sha256").read_text(encoding="utf-8")
        self.assertEqual(3, len([l for l in sums.splitlines() if re.fullmatch(r"[0-9a-f]{64}  \S+", l)]))
        chroot = (ROOT / "scripts/iso/build-marco-chroot.sh").read_text(encoding="utf-8")
        self.assertIn("build-mate-user-admin.sh --build", chroot)
        self.assertIn("stage-mate-user-admin.sh --check", (ROOT / "Makefile").read_text(encoding="utf-8"))
        self.assertIn("stage-mate-user-admin.sh", (ROOT / "scripts/iso/build-local-packages.sh").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
