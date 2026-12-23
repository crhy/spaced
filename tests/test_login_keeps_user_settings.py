"""Issue #509: a login must not undo the user's own panel and terminal settings."""
import unittest

from test_theme_switcher_extras import ROOT, SwitcherHarness


class LoginTests(SwitcherHarness):
    def panel_writes(self):
        return [w for w in self.writes() if 'toplevel' in w or 'picture-filename' in w]

    def login(self, theme):
        import subprocess
        (self.state / 'settings-writes').unlink(missing_ok=True)
        result = subprocess.run(['bash', str(self.script), theme, '--login'], env=self.env,
                                capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_a_theme_that_was_applied_leaves_the_panel_alone_at_login(self):
        self.assertEqual(self.switch('linux-dark').returncode, 0)
        self.assertTrue(self.panel_writes())
        for _ in range(2):
            self.login('linux-dark')
            self.assertEqual(self.panel_writes(), [])

    def test_choosing_the_theme_again_still_applies_all_of_it(self):
        self.switch('linux-dark')
        (self.state / 'settings-writes').unlink()
        self.switch('linux-dark')
        self.assertTrue(self.panel_writes())

    def test_a_first_login_and_another_theme_are_applied_completely(self):
        self.login('linux-dark')
        self.assertTrue(self.panel_writes())
        self.login('macos')
        self.assertTrue(self.panel_writes())

    def test_the_first_login_after_the_update_keeps_the_settings_too(self):
        import json
        themes = json.loads((self.themes_dir / 'themes.json').read_text())['themes']
        gtk = next(t['gtk_theme'] for t in themes if t['id'] == 'linux-dark')
        (self.config / 'spaced').mkdir()
        (self.config / 'spaced/gtk-theme').write_text(f"'{gtk}'\n")
        self.login('linux-dark')
        self.assertEqual(self.panel_writes(), [])


class WiringTests(unittest.TestCase):
    def test_a_theme_that_had_to_be_restored_is_applied_completely(self):
        monitor = (ROOT / 'overlays/usr/local/bin/spaced-theme-monitor').read_text()
        self.assertIn('[ "$before_restore" = "$LAST" ] || login_mode=\'\'', monitor)


if __name__ == '__main__':
    unittest.main()
