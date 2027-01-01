"""#680: the layout of spaced-tiling, the Hyprland theme's tiles. What it does
with real windows needs Compiz and is checked in a virtual machine."""
import importlib.machinery
import importlib.util
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
loader = importlib.machinery.SourceFileLoader(
    "spaced_tiling", str(ROOT / "overlays/usr/lib/spaced-linux/spaced-tiling"))
tiling = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
loader.exec_module(tiling)
AREA = (10, 30, 1900, 1000)


def tree(*windows, area=AREA):
    made = tiling.Tree()
    for number, window in enumerate(windows):
        made.insert(window, windows[number - 1] if number else None, area)
    return made


class TreeTests(unittest.TestCase):
    def assert_filled(self, made, area=AREA):
        """The tiles cover the whole area and never each other."""
        places = made.place(area, 0)
        self.assertEqual(sum(w * h for _x, _y, w, h in places.values()), area[2] * area[3])
        boxes = list(places.values())
        for n, (x, y, w, h) in enumerate(boxes):
            self.assertTrue(w > 0 and h > 0)
            self.assertTrue(area[0] <= x and x + w <= area[0] + area[2])
            self.assertTrue(area[1] <= y and y + h <= area[1] + area[3])
            for ox, oy, ow, oh in boxes[n + 1:]:
                self.assertFalse(x < ox + ow and ox < x + w and y < oy + oh and oy < y + h)

    def test_a_new_window_halves_the_focused_tile_along_its_longer_side(self):
        places = tree("a", "b", "c").place(AREA, 0)
        self.assertEqual(places, {"a": (10, 30, 950, 1000), "b": (960, 30, 950, 500),
                                  "c": (960, 530, 950, 500)})
        beside = tree("a", "b")
        beside.insert("c", "a", AREA)
        self.assertEqual(beside.place(AREA, 0)["b"], (960, 30, 950, 1000))

    def test_a_portrait_screen_starts_stacked(self):
        area = (0, 0, 1080, 1920)
        self.assertEqual(tree("a", "b", area=area).place(area, 0)["b"], (0, 960, 1080, 960))

    def test_gaps_lie_between_the_tiles(self):
        places = tree("a", "b").place(AREA)
        x, _y, width, _h = places["a"]
        self.assertEqual(places["b"][0] - (x + width), 2 * tiling.GAP_IN)

    def test_any_closing_order_leaves_no_hole(self):
        windows = "abcdefg"
        for start in range(len(windows)):
            made = tree(*windows)
            for window in windows[start:] + windows[:start]:
                made.remove(window)
                if made.root:
                    self.assert_filled(made)
            self.assertIsNone(made.root)
        made.remove("a")   # not there any more

    def test_swap_flip_and_size_keep_the_screen_filled(self):
        made = tree(*"abcd")
        before = made.place(AREA, 0)
        made.swap("a", "d")
        self.assertEqual(made.place(AREA, 0)["a"], before["d"])
        made.flip("a")
        self.assert_filled(made)
        for _ in range(40):
            made.grow("a", True, 100, AREA)
            made.grow("a", False, -100, AREA)
            self.assert_filled(made)

    def test_wider_moves_the_divider_by_that_many_pixels(self):
        made = tree("a", "b")
        for window, width in (("a", 1050), ("b", 950)):
            self.assertTrue(made.grow(window, True, 100, AREA))
            self.assertEqual(made.place(AREA, 0)["a"][2], width)
        self.assertFalse(made.grow("a", False, 100, AREA))

    def test_a_pulled_edge_without_a_divider_changes_nothing(self):
        made = tree("a", "b")
        self.assertFalse(made.grow("a", True, 100, AREA, "second"))   # its left edge
        self.assertTrue(made.grow("a", True, 100, AREA, "first"))


class PlaceTests(unittest.TestCase):
    def test_focus_goes_to_the_window_that_lies_there(self):
        places = tree("a", "b", "c", "d").place(AREA)
        self.assertEqual(tiling.neighbour(places, "a", "right"), "b")
        self.assertEqual(tiling.neighbour(places, "b", "left"), "a")
        self.assertEqual(tiling.neighbour(places, "b", "down"), "c")
        self.assertEqual(tiling.neighbour(places, "d", "left"), "c")
        self.assertIsNone(tiling.neighbour(places, "a", "left"))
        self.assertIsNone(tiling.neighbour(places, "a", "up"))
        self.assertIsNone(tiling.neighbour({}, "a", "up"))

    def test_panels_keep_their_edge_on_their_own_screen_only(self):
        screen = (0, 0, 1920, 1080)
        self.assertEqual(tiling.usable_area(screen, [("top", 26, 0, 1920)]), (0, 26, 1920, 1054))
        self.assertEqual(tiling.usable_area(screen, [("left", 60, 0, 1080), ("bottom", 40, 0, 1920)]),
                         (60, 0, 1860, 1040))
        self.assertEqual(tiling.usable_area(screen, [("top", 26, 1920, 3840)]), screen)


class KeyTests(unittest.TestCase):
    def test_no_key_twice_and_every_action_known(self):
        chords = [k[0].lower() for k in tiling.KEYS]
        self.assertEqual(len(chords), len(set(chords)))
        source = (ROOT / "overlays/usr/lib/spaced-linux/spaced-tiling").read_text()
        for _chord, text, action in tiling.KEYS:
            self.assertTrue(text)
            if not action.startswith("!"):
                self.assertIn(f'"{action.split()[0]}"', source.split("def run(")[1])

    def test_compiz_and_the_tiles_do_not_want_the_same_key(self):
        opacity = importlib.machinery.SourceFileLoader(
            "tiling_opacity", str(ROOT / "overlays/usr/local/bin/spaced-theme-opacity"))
        motion = importlib.util.module_from_spec(
            importlib.util.spec_from_loader(opacity.name, opacity))
        opacity.exec_module(motion)
        compiz = {motion.chord_of(v) for k, v in motion.MOTION["hyprland"].items() if k.endswith("_key")}
        # Spaced's own keys of every theme, and the lock key of the settings daemon.
        compiz |= {motion.chord_of(v) for v in (
            "<Super>e", "<Super>n", "<Shift><Super>Up", "<Shift><Super>Down", "<Control><Alt>l")}
        for chord, _text, _action in tiling.KEYS:
            own = motion.chord_of(re.sub(r"(\w+)\+", r"<\1>", chord.replace("Ctrl", "Control")))
            self.assertNotIn(own, compiz, chord)


if __name__ == "__main__":
    unittest.main()
