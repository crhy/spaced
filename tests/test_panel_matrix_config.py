"""Issue #601 gate: config/panel-matrix.txt must cover exactly all seven modes
for every theme id spaced-switch-theme knows, and nothing else."""
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODES = {
    ("1366x768", "1"), ("1600x900", "1"), ("1920x1080", "1"),
    ("2560x1440", "1"), ("2560x1440", "2"),
    ("3840x2160", "1"), ("3840x2160", "2"),
}


def theme_ids():
    data = json.loads((ROOT / "overlays/usr/share/spaced-themes/themes.json").read_text())
    return [theme["id"] for theme in data["themes"]]


def parsed_cases():
    cases = []
    for line in (ROOT / "config/panel-matrix.txt").read_text().splitlines():
        line = line.split("#", 1)[0].strip()
        if not line:
            continue
        parts = line.split()
        assert len(parts) == 3, f"bad case line: {line!r}"
        cases.append((parts[0], parts[1], parts[2]))
    return cases


class TestPanelMatrixConfig(unittest.TestCase):
    def test_covers_every_mode_for_every_theme(self):
        expected = {(mode, scale, theme) for mode, scale in MODES for theme in theme_ids()}
        actual = set(parsed_cases())
        self.assertFalse(expected - actual, f"missing cases: {sorted(expected - actual)}")
        self.assertFalse(actual - expected, f"unexpected cases: {sorted(actual - expected)}")

    def test_no_duplicate_cases(self):
        cases = parsed_cases()
        self.assertEqual(len(cases), len(set(cases)), "duplicate cases in config/panel-matrix.txt")

    def test_scale_is_one_or_two(self):
        for mode, scale, theme in parsed_cases():
            self.assertIn(scale, ("1", "2"), f"bad scale for {mode} {theme}: {scale}")


if __name__ == "__main__":
    unittest.main()