"""USB media eject works from Caja and udisks: the eject package ships (issue #481)."""
import re
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
PACKAGES = ROOT / "config/packages.yaml"
META_CONTROL = ROOT / "packages/spaced-meta/DEBIAN/control"
EJECT = "eject"
LIVE_ONLY_GROUPS = {"installer", "live", "rescue"}


class UsbEjectTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.groups = yaml.safe_load(PACKAGES.read_text(encoding="utf-8"))
        cls.packages = [package for values in cls.groups.values() for package in values]

    def test_eject_is_listed_in_the_iso_package_list_exactly_once(self):
        self.assertEqual(self.packages.count(EJECT), 1)

    def test_eject_is_in_a_runtime_group_so_spaced_meta_pulls_it_in(self):
        # scripts/iso/build-local-packages.sh generates spaced-meta Depends
        # from every group except installer/live/rescue, so eject reaches
        # installed systems on the next spaced-meta upgrade (issue #481).
        runtime = [
            name
            for name, values in self.groups.items()
            if EJECT in values and name not in LIVE_ONLY_GROUPS
        ]
        self.assertTrue(
            runtime, f"{EJECT} must be in a runtime group of config/packages.yaml"
        )

    def test_spaced_meta_depends_on_eject(self):
        control = META_CONTROL.read_text(encoding="utf-8")
        depends = re.search(r"^Depends: (.+)$", control, re.M)
        self.assertIsNotNone(depends, "spaced-meta control must declare Depends")
        names = {item.strip().split()[0] for item in depends.group(1).split(",")}
        self.assertIn(
            EJECT, names,
            "spaced-meta must Depend on eject, or USB eject fails with "
            '"eject" not found on installed systems (issue #481)',
        )


if __name__ == "__main__":
    unittest.main()