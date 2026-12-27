"""Run under xvfb-run -s '-screen 0 640x480x24' for small-screen coverage."""
from pathlib import Path
import unittest

try:
    import gi
    gi.require_version("Gtk", "3.0")
    from gi.repository import Gtk, Gdk
except ImportError:
    Gtk = None


@unittest.skipUnless(Gtk and Gdk.Display.get_default(), "GTK display required")
class DesktopTests(unittest.TestCase):
    def test_keyboard_focus_matches_hover(self):
        themes = Path(__file__).resolve().parents[1] / "overlays/usr/share/themes"
        for name in ("Hyprland", "HyprSpaced", "Clear", "Win7", "Win7Aero-Dark"):
            with self.subTest(theme=name):
                window = Gtk.Window()
                window.get_style_context().add_class("brisk-menu")
                apps = Gtk.ListBox()
                for style in ("apps-list", "content-view", "view"):
                    apps.get_style_context().add_class(style)
                window.add(apps)
                button = Gtk.Button(label="Test")
                button.get_style_context().add_class("flat")
                apps.add(button)
                css = Gtk.CssProvider()
                css.load_from_path(str(themes / f"Spaced-{name}/gtk-3.0/gtk.css"))
                screen = window.get_screen()
                Gtk.StyleContext.add_provider_for_screen(screen, css, 800)
                try:
                    window.show_all()
                    context = button.get_style_context()
                    colors = []
                    for state in (Gtk.StateFlags.FOCUSED, Gtk.StateFlags.PRELIGHT):
                        context.set_state(state)
                        color = context.get_property("background-color", state)
                        self.assertGreater(color.alpha, 0.5)
                        colors.append(color.to_string())
                    self.assertEqual(*colors)
                finally:
                    Gtk.StyleContext.remove_provider_for_screen(screen, css)
                    window.destroy()
