"""CJK text renders natively in Brave and Caja: fonts-noto-cjk ships (issue #456)."""
import re
import shutil
import subprocess
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
PACKAGES = ROOT / "config/packages.yaml"
META_CONTROL = ROOT / "packages/spaced-meta/DEBIAN/control"
CJK_FONT = "fonts-noto-cjk"
LIVE_ONLY_GROUPS = {"installer", "live", "rescue"}


def fc_match(pattern):
    return subprocess.run(
        ["fc-match", pattern], capture_output=True, text=True, check=True
    ).stdout


def noto_cjk_installed():
    out = subprocess.run(["fc-list", ":", "family"], capture_output=True, text=True)
    return out.returncode == 0 and re.search(r"Noto.*CJK", out.stdout) is not None


class CjkFontTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        groups = yaml.safe_load(PACKAGES.read_text(encoding="utf-8"))
        cls.groups = groups
        cls.packages = [package for values in groups.values() for package in values]

    def test_cjk_font_is_listed_in_the_iso_package_list_exactly_once(self):
        self.assertEqual(self.packages.count(CJK_FONT), 1)

    def test_cjk_font_is_in_a_runtime_group_so_spaced_meta_pulls_it_in(self):
        # scripts/iso/build-local-packages.sh generates spaced-meta Depends
        # from every group except installer/live/rescue, so the font reaches
        # installed systems on the next spaced-meta upgrade (issue #456).
        runtime = [
            name
            for name, values in self.groups.items()
            if CJK_FONT in values and name not in LIVE_ONLY_GROUPS
        ]
        self.assertTrue(
            runtime, f"{CJK_FONT} must be in a runtime group of config/packages.yaml"
        )

    def test_spaced_meta_recommends_the_cjk_font(self):
        control = META_CONTROL.read_text(encoding="utf-8")
        recommends = re.search(r"^Recommends: (.+)$", control, re.M)
        self.assertIsNotNone(
            recommends, "spaced-meta must Recommend the CJK font (issue #456)"
        )
        self.assertIn(CJK_FONT, recommends.group(1))

    @unittest.skipUnless(
        shutil.which("fc-match") and noto_cjk_installed(),
        "fontconfig or fonts-noto-cjk is not installed on this machine",
    )
    def test_fc_match_prefers_noto_cjk_for_cjk_languages(self):
        for lang in ("ja", "zh-cn", "zh-tw", "ko"):
            family = fc_match(f":lang={lang}")
            self.assertIn(
                "CJK", family, f"fc-match :lang={lang} did not pick a Noto CJK font"
            )

    @unittest.skipUnless(
        shutil.which("fc-match") and noto_cjk_installed(),
        "fontconfig or fonts-noto-cjk is not installed on this machine",
    )
    def test_latin_rendering_is_unchanged(self):
        # The package's own conf.d rules prepend Noto CJK only for zh/ja/ko,
        # so Latin text keeps the shipped Latin fonts (issue #456).
        latin = subprocess.run(
            ["fc-list", ":", "family"], capture_output=True, text=True
        ).stdout
        if not any(name in latin for name in ("DejaVu", "Roboto")):
            self.skipTest("no Latin font installed; cannot check Latin rendering")
        self.assertNotIn("CJK", fc_match("sans-serif"))


if __name__ == "__main__":
    unittest.main()