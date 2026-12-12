"""12.26.2 ships every wallpaper at 4K: 4K screens draw the desktop at
3840 px wide, so nothing may be narrower than that (except SimpleBackb.png,
which has no 4K version yet, and the brand logos). The Euclid imagery is
gone, rhY's three new nebulae are registered, and the optimizer caps at
3840 instead of 2560."""
import subprocess
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
OVERLAY = ROOT / "overlays"
WALLPAPER_ROOT = OVERLAY / "usr/share/backgrounds/spaced"
CATALOG = OVERLAY / "usr/share/mate-background-properties/spaced-linux.xml"
OPTIMIZER = ROOT / "scripts/iso/optimize-wallpapers.sh"

# SimpleBackb.png has no new version (rhY decides later); the two brand
# assets are logos, not wallpapers.
NOT_WALLPAPERS = {"SimpleBackb.png", "spaced.png", "SpacedIconb.png"}
NEW_WALLPAPERS = ("roman-orion-nebula.jpg", "roman-carina-nebula.jpg",
                  "spaced-oxidized-s-nebula.jpg")


def image_width(path):
    out = subprocess.run(["identify", "-format", "%w", str(path)],
                         capture_output=True, text=True, check=True)
    return int(out.stdout.strip())


class Wallpaper4KTests(unittest.TestCase):
    def test_every_shipped_wallpaper_is_3840_px_wide(self):
        for path in sorted(WALLPAPER_ROOT.iterdir()):
            if path.is_symlink() or path.is_dir() or path.name in NOT_WALLPAPERS:
                continue
            with self.subTest(wallpaper=path.name):
                self.assertEqual(image_width(path), 3840)

    def test_the_euclid_imagery_is_gone(self):
        for path in WALLPAPER_ROOT.iterdir():
            self.assertNotIn("euclid", path.name.lower(), path.name)
        self.assertNotIn("euclid", CATALOG.read_text(encoding="utf-8").lower())
        tracked = subprocess.run(["git", "ls-files"], capture_output=True,
                                 text=True, check=True, cwd=ROOT)
        for name in tracked.stdout.splitlines():
            self.assertNotIn("euclid", name.lower(), name)

    def test_the_three_new_nebulae_are_registered(self):
        root = ET.fromstring(CATALOG.read_text(encoding="utf-8"))
        filenames = {(entry.findtext("filename") or "").strip()
                     for entry in root.findall("wallpaper")}
        for name in NEW_WALLPAPERS:
            with self.subTest(wallpaper=name):
                self.assertTrue((WALLPAPER_ROOT / name).is_file())
                self.assertIn(f"/usr/share/backgrounds/spaced/{name}",
                              filenames)

    def test_the_optimizer_caps_at_3840(self):
        script = OPTIMIZER.read_text(encoding="utf-8")
        self.assertIn("-resize '3840x3840>'", script)
        self.assertNotIn("2560x2560", script)


if __name__ == "__main__":
    unittest.main()