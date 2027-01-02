import re
import unittest
from pathlib import Path

OVERLAYS = Path(__file__).resolve().parents[1] / "overlays"
IMPORT = re.compile(r"^\s*from gi\.repository import (.+)$", re.MULTILINE)


def unpinned(text):
    """Gdk and Gtk names a script imports without gi.require_version for each."""
    names = {name.split(" as ")[0].strip(" ()\\") for line in IMPORT.findall(text)
             for name in line.split("#")[0].split(",")}
    return sorted(name for name in names & {"Gdk", "Gtk"}
                  if not re.search(rf"""require_version\(\s*['"]{name}['"]""", text))


class GiVersionsPinnedTests(unittest.TestCase):
    def test_a_script_that_imports_gdk_pins_it(self):
        # With the GTK 4 typelibs installed an unpinned Gdk loads as 4.0, and
        # Gtk 3.0 then refuses to load: the keys window of the Hyprland theme
        # did not open (#680).
        broken = 'gi.require_version("Gtk", "3.0")\nfrom gi.repository import Gdk, Gtk\n'
        self.assertEqual(unpinned(broken), ["Gdk"])
        self.assertEqual(unpinned('gi.require_version("Gdk", "3.0")\n' + broken), [])
        found = {}
        for path in sorted(OVERLAYS.rglob("*")):
            if path.is_symlink() or not path.is_file():
                continue
            try:
                text = path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                continue
            if missing := unpinned(text):
                found[str(path.relative_to(OVERLAYS))] = missing
        self.assertEqual(found, {})


if __name__ == "__main__":
    unittest.main()
