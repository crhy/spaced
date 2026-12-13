"""Issue #463: the MATE background chooser builds its list from the shipped
XML catalogs only, keyed by the literal <filename> string, so two different
paths to the same image show twice. The .png alias symlinks that
scripts/iso/optimize-wallpapers.sh used to create are gone (#443), and every
wallpaper group has a slideshow-stack entry like the Cosmos one; the GRUB
wallpaper stays a single picture."""
import importlib.util
from pathlib import Path
import unittest
import xml.etree.ElementTree as ET


ROOT = Path(__file__).resolve().parents[1]
USERSHARE = ROOT / "overlays/usr/share"


def shipped(path):
    """Map an absolute installed path onto the overlays tree."""
    return ROOT / "overlays" / path.lstrip("/")
WALLPAPER_DIR = USERSHARE / "backgrounds/spaced"
SLIDESHOW_DIR = WALLPAPER_DIR / "slideshows"
CATALOG = USERSHARE / "mate-background-properties/spaced-linux.xml"
GRUB_WALLPAPER = "/usr/share/backgrounds/spaced/SimpleBackb.png"

spec = importlib.util.spec_from_file_location(
    "migration", ROOT / "overlays/usr/lib/spaced-linux/migrate-desktop.py")
migration = importlib.util.module_from_spec(spec)
spec.loader.exec_module(migration)


def catalog_entries():
    tree = ET.parse(CATALOG)
    return [(wp.findtext("name"), wp.findtext("filename"))
            for wp in tree.getroot().findall("wallpaper")]


class DedupeTests(unittest.TestCase):
    def test_no_symlinks_under_the_wallpaper_root(self):
        # The aliases were the duplicate source; nothing under the wallpaper
        # directory may be a symlink again.
        for path in WALLPAPER_DIR.rglob("*"):
            self.assertFalse(path.is_symlink(), f"{path} is a symlink")

    def test_the_historical_alias_paths_are_not_shipped(self):
        for alias in migration.BACKGROUND_ALIAS_JPGS:
            self.assertFalse(shipped(alias).exists(),
                             f"{alias} is still shipped")

    def test_the_canonical_jpgs_are_shipped(self):
        for jpg in migration.BACKGROUND_ALIAS_JPGS.values():
            path = shipped(jpg)
            self.assertTrue(path.is_file(), f"{jpg} is missing")

    def test_the_catalog_lists_every_path_once(self):
        filenames = [filename for _, filename in catalog_entries()]
        self.assertEqual(len(filenames), len(set(filenames)))

    def test_every_catalog_path_exists(self):
        for _, filename in catalog_entries():
            self.assertTrue(shipped(filename).is_file(),
                            f"{filename} is missing")


class SlideshowTests(unittest.TestCase):
    def setUp(self):
        self.entries = catalog_entries()
        self.slideshow_files = sorted(SLIDESHOW_DIR.glob("*.xml"))
        self.slideshow_images = {}
        for path in self.slideshow_files:
            tree = ET.parse(path)
            self.slideshow_images[path] = [
                st.findtext("file")
                for st in tree.getroot().findall("static")]

    def test_every_slideshow_file_is_registered_once(self):
        registered = [filename for name, filename in self.entries
                      if filename.endswith(".xml")]
        expected = [f"/usr/share/backgrounds/spaced/slideshows/{p.name}"
                    for p in self.slideshow_files]
        self.assertEqual(sorted(registered), sorted(expected))

    def test_each_slideshow_has_at_least_two_images(self):
        for path, images in self.slideshow_images.items():
            self.assertGreaterEqual(len(images), 2, f"{path.name}")

    def test_slideshow_timings_match_the_cosmos_stack(self):
        for path in self.slideshow_files:
            tree = ET.parse(path)
            root = tree.getroot()
            statics = root.findall("static")
            transitions = root.findall("transition")
            self.assertEqual(len(statics), len(transitions))
            for static in statics:
                self.assertEqual(static.findtext("duration"), "1795.0")
            for transition in transitions:
                self.assertEqual(transition.findtext("duration"), "5.0")

    def test_the_last_transition_loops_back_to_the_first_image(self):
        for path, images in self.slideshow_images.items():
            tree = ET.parse(path)
            transitions = tree.getroot().findall("transition")
            self.assertEqual(transitions[-1].findtext("to"), images[0])

    def test_every_slideshow_image_exists(self):
        for path, images in self.slideshow_images.items():
            for image in images:
                self.assertTrue(shipped(image).is_file(),
                                f"{image} (in {path.name}) is missing")

    def test_every_non_grub_wallpaper_is_in_a_slideshow(self):
        covered = {image for images in self.slideshow_images.values()
                   for image in images}
        for name, filename in self.entries:
            if filename.endswith(".xml") or filename == GRUB_WALLPAPER:
                continue
            self.assertIn(filename, covered, f"{name} is in no slideshow")

    def test_the_grub_wallpaper_stays_a_single_picture(self):
        for images in self.slideshow_images.values():
            self.assertNotIn(GRUB_WALLPAPER, images)

    def test_slideshows_only_group_the_shipped_wallpapers(self):
        # No slideshow may pull in icons, GRUB art or skyboxes.
        for path, images in self.slideshow_images.items():
            for image in images:
                self.assertTrue(
                    image.startswith("/usr/share/backgrounds/spaced/"),
                    f"{path.name} references {image}")
                self.assertNotIn(image, {
                    GRUB_WALLPAPER,
                    "/usr/share/backgrounds/spaced/SpacedIconb.png",
                    "/usr/share/backgrounds/spaced/spaced.png"})


if __name__ == "__main__":
    unittest.main()