"""Windows on the cube have no drawn edges: on its far side Compiz put them
beside the window, as loose dark lines (rhY, 2027-01-01)."""
import importlib.util
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.dont_write_bytecode = True
SEED = ROOT / "overlays/etc/skel/.config/compiz/compizconfig/Default.ini"
spec = importlib.util.spec_from_file_location(
    "migration", ROOT / "overlays/usr/lib/spaced-linux/migrate-desktop.py")
migration = importlib.util.module_from_spec(spec)
spec.loader.exec_module(migration)


class WindowDepthTests(unittest.TestCase):
    def depth(self, profile):
        return migration.read_ini(profile).get("3d", "s0_width", fallback=None)

    def test_new_accounts_have_no_depth(self):
        self.assertEqual(float(self.depth(SEED)), 0)

    def test_only_the_old_spaced_depth_is_changed(self):
        with tempfile.TemporaryDirectory() as folder:
            profile = Path(folder) / "Default.ini"
            for before, after in (("0.100000", "0.000000"), ("0.500000", "0.500000")):
                profile.write_text(f"[core]\ns0_hsize = 4\n\n[3d]\ns0_width = {before}\n", encoding="utf-8")
                migration.migrate_window_depth(profile)
                self.assertEqual(self.depth(profile), after)
            profile.write_text("[core]\ns0_hsize = 4\n", encoding="utf-8")
            migration.migrate_window_depth(profile)
            self.assertIsNone(self.depth(profile))


if __name__ == "__main__":
    unittest.main()
