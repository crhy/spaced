"""#619: every theme gives the Brhysk menu the layout of the system it recreates."""
import json
import subprocess
import unittest

from test_theme_switcher_extras import ROOT, SwitcherHarness

LAYOUTS = {"default", "macos", "win311", "winxp", "win7", "ubuntu", "mint", "win11",
           "geoworks", "android"}
KEY = "set com.solus-project.brisk-menu layout"


class MenuLayoutTests(SwitcherHarness):
    def layout_writes(self):
        return [w for w in self.writes() if w.startswith(KEY)]

    def login(self, theme):
        (self.state / "settings-writes").unlink(missing_ok=True)
        result = subprocess.run(["bash", str(self.script), theme, "--login"], env=self.env,
                                capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_every_theme_names_a_layout_brhysk_has(self):
        themes = json.loads((ROOT / "overlays/usr/share/spaced-themes/themes.json")
                            .read_text())["themes"]
        for theme in themes:
            with self.subTest(theme=theme["id"]):
                self.assertIn(theme.get("menu_layout"), LAYOUTS)

    def test_switching_applies_the_themes_layout(self):
        for theme, layout in (("winxp", "winxp"), ("linux-dark", "default"),
                              ("win11-dark", "win11")):
            with self.subTest(theme=theme):
                (self.state / "settings-writes").unlink(missing_ok=True)
                self.assertEqual(self.switch(theme).returncode, 0)
                self.assertEqual(self.layout_writes(), [f"{KEY} {layout}"])

    def test_an_updated_system_takes_the_layout_once_then_it_is_the_users(self):
        self.assertEqual(self.switch("winxp").returncode, 0)
        (self.config / "spaced/menu-layout-applied").unlink()  # as on 12.26
        self.login("winxp")
        self.assertEqual(self.layout_writes(), [f"{KEY} winxp"])
        self.login("winxp")
        self.assertEqual(self.layout_writes(), [])


if __name__ == "__main__":
    unittest.main()
