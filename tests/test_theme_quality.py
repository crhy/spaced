import importlib.util
import json
import hashlib
import math
import re
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
OVERLAY = ROOT / "overlays"
THEME_ROOT = OVERLAY / "usr/share/themes"
WALLPAPER_ROOT = OVERLAY / "usr/share/backgrounds/spaced"
REGISTRY = OVERLAY / "usr/share/spaced-themes/themes.json"


def relative_luminance(color):
    channels = [int(color[index:index + 2], 16) / 255 for index in (1, 3, 5)]
    channels = [value / 12.92 if value <= 0.04045
                else math.pow((value + 0.055) / 1.055, 2.4)
                for value in channels]
    return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2]


def contrast(first, second):
    light, dark = sorted((relative_luminance(first), relative_luminance(second)),
                         reverse=True)
    return (light + 0.05) / (dark + 0.05)



# #680: the design layers a theme's icons may inherit, and whether that layer comes before the
# Spaced menu layer (HyprSpaced uses the Spaced Clear icons as rhY asked) or right after it
# (Mint-Y artwork, with the Spaced menu icons still on top).
DESIGN_LAYERS = {"mint": ("Mint-Y", False), "hyprspaced": ("Spaced-Icons-Clear", True)}

class ThemeQualityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        themes = json.loads(REGISTRY.read_text(encoding="utf-8"))["themes"]
        cls.themes = themes

    def test_registry_is_unique_and_complete(self):
        self.assertEqual(17, len(self.themes))
        for key in ("id", "name", "gtk_theme"):
            values = [theme[key] for theme in self.themes]
            self.assertEqual(len(values), len(set(values)), f"duplicate {key}")
        self.assertIn("win7-aero-dark", {theme["id"] for theme in self.themes})

    def test_registered_assets_exist_and_use_canonical_wallpaper_directory(self):
        for theme in self.themes:
            with self.subTest(theme=theme["id"]):
                theme_root = THEME_ROOT / theme["gtk_theme"]
                for relative in ("index.theme", "gtk-2.0/gtkrc", "gtk-3.0/gtk.css",
                                 "gtk-3.0/index.theme", "metacity-1/metacity-theme-1.xml",
                                 "metacity-1/metacity-theme-3.xml", "preview.png"):
                    self.assertTrue((theme_root / relative).is_file(), relative)
                wallpaper = Path(theme["wallpaper"])
                self.assertEqual(Path("/usr/share/backgrounds/spaced"), wallpaper.parent)
                self.assertTrue((OVERLAY / wallpaper.relative_to("/")).is_file())
                layout = OVERLAY / "usr/share/mate-panel/layouts" / (
                    theme["panel_layout"] + ".layout")
                self.assertTrue(layout.is_file(), layout)

    def test_semantic_color_pairs_meet_normal_text_contrast(self):
        # Text contrast alone does not catch fixed-color inherited icons.
        pairs = (("theme_bg_color", "theme_fg_color"),
                 ("theme_base_color", "theme_text_color"),
                 ("theme_selected_bg_color", "theme_selected_fg_color"),
                 ("theme_tooltip_bg_color", "theme_tooltip_fg_color"),
                 ("panel_bg_color", "panel_fg_color"))
        pattern = re.compile(r"@define-color\s+(\w+)\s+(#[0-9a-fA-F]{6})\s*;")
        for theme in self.themes:
            css = (THEME_ROOT / theme["gtk_theme"] / "gtk-3.0/gtk.css").read_text(
                encoding="utf-8")
            colors = dict(pattern.findall(css))
            for foreground, background in pairs:
                with self.subTest(theme=theme["id"], pair=(foreground, background)):
                    self.assertIn(foreground, colors)
                    self.assertIn(background, colors)
                    ratio = contrast(colors[foreground], colors[background])
                    self.assertGreaterEqual(ratio, 4.5, f"contrast is only {ratio:.2f}:1")

    def test_fallback_icons_match_application_surface(self):
        for theme in self.themes:
            with self.subTest(theme=theme["id"]):
                icon_name = theme["gtk_theme"].replace("Spaced-", "Spaced-Icons-", 1)
                metadata = (OVERLAY / "usr/share/icons" / icon_name / "index.theme").read_text()
                parents = re.search(r"^Inherits=(.+)$", metadata, re.MULTILINE).group(1).split(",")
                panel = "Dark" if theme.get("panel_dark", theme["dark"]) else "Light"
                fallback = ("Papirus-Dark" if theme["dark"] else
                            "Papirus" if panel == "Dark" else "Papirus-Light")
                # #680: a theme may draw its app icons from one named design layer (and only these).
                design = DESIGN_LAYERS.get(theme["id"])
                expected = [f"Spaced-Menu-On-{panel}", fallback, "hicolor"]
                if design is not None:
                    layer, before_menu = design
                    expected.insert(0 if before_menu else 1, layer)
                self.assertEqual(parents, expected)

    def test_icon_comment_matches_the_fallback_variant(self):
        # The Comment records which Papirus variant a theme draws over. When
        # Inherits changed but the Comment did not, the metadata claimed the
        # wrong variant and the icons looked missing or invisible (#461).
        for theme in self.themes:
            with self.subTest(theme=theme["id"]):
                icon_name = theme["gtk_theme"].replace("Spaced-", "Spaced-Icons-", 1)
                metadata = (OVERLAY / "usr/share/icons" / icon_name / "index.theme").read_text()
                parents = re.search(r"^Inherits=(.+)$", metadata, re.MULTILINE).group(1).split(",")
                comment = re.search(r"^Comment=(.+)$", metadata, re.MULTILINE).group(1)
                fallback = parents[-2]  # the Papirus variant, just before hicolor
                self.assertTrue(
                    comment.endswith(f"over {fallback.replace('-', ' ')}"),
                    f"{icon_name}: Comment '{comment}' does not match Inherits '{fallback}'")

    def test_panel_icon_polarity_matches_actual_panel_colors(self):
        # A light application theme can still have a dark panel (XP/GeoWorks).
        # Using only theme.dark makes fixed-color tray icons disappear there.
        for theme in self.themes:
            css = (THEME_ROOT / theme["gtk_theme"] / "gtk-3.0/gtk.css").read_text()
            background = re.search(r"@define-color\s+panel_bg_color\s+(#[0-9a-fA-F]{6})", css).group(1)
            dark_panel = contrast("#ffffff", background) > contrast("#000000", background)
            with self.subTest(theme=theme["id"]):
                self.assertEqual(dark_panel, theme.get("panel_dark", theme["dark"]))

    def test_linux_light_volume_artwork_contrasts_with_its_panel(self):
        css = (THEME_ROOT / "Spaced-Linux-Light/gtk-3.0/gtk.css").read_text()
        background = re.search(r"@define-color\s+panel_bg_color\s+(#[0-9a-fA-F]{6})", css).group(1)
        icons = OVERLAY / "usr/share/icons/Spaced-Icons-Linux-Light/scalable/status"
        for state in ("high", "medium", "low", "muted", "change"):
            with self.subTest(state=state):
                root = ET.parse(icons / f"audio-volume-{state}.svg").getroot()
                # Ignore deliberately translucent inactive waves and highlights.
                solid = [node.get("fill") for node in root
                         if node.tag.endswith("path") and not node.get("opacity")
                         and node.get("fill", "").startswith("#")]
                self.assertTrue(solid)
                for foreground in solid:
                    self.assertGreaterEqual(contrast(foreground, background), 3)

    def test_tray_icons_are_one_size_on_every_panel(self):
        # Programs round the tray's height to an icon size in different ways;
        # only from 24 to 28 px do they agree and load matching drawings
        # (#681). Above 47 px the tray makes rows of 24 px by itself.
        for theme in self.themes:
            size = int(theme["panel_size"])
            css = (THEME_ROOT / theme["gtk_theme"] / "gtk-3.0/gtk.css").read_text()
            rule = re.search(r"^na-tray-applet grid \{\s*padding: (\d+)px 0;", css, re.MULTILINE)
            padding = int(rule.group(1)) if rule else 0
            with self.subTest(theme=theme["id"]):
                if size > 47:
                    self.assertEqual(padding, 0)
                else:
                    self.assertIn(size - 2 * padding, range(24, 29))

    def test_app_icon_sets_leave_the_tray_icons_alone(self):
        # As full-size app pictures these stand out between the tray icons.
        for name in ("audio-volume-high", "nm-device-wired", "nm-device-wireless"):
            self.assertEqual([], list((OVERLAY / "usr/share/icons").glob(
                f"*/scalable/spaced-apps/{name}.svg")))

    def test_folders_look_like_folders(self):
        # The icon packs draw the file manager: a medallion, a filing cabinet, the
        # Finder face, Explorer's stand. A folder is the theme's own folder picture.
        for icons in sorted((OVERLAY / "usr/share/icons").glob("Spaced-Icons-*/scalable")):
            if not (icons / "spaced-apps").is_dir():
                continue
            for name in ("folder", "folder-open", "folder-visiting", "inode-directory"):
                picture = icons / "spaced-apps" / f"{name}.svg"
                self.assertEqual((icons / "places/folder.svg").resolve(), picture.resolve(), f"{icons.parent.name}: {name}")

    def test_the_desktop_folder_does_not_show_a_house(self):
        # The house belongs to the home folder.
        house = "m32 25-15 12 3 4 3-2v14h18V39l3 2 3-4z"
        for picture in (OVERLAY / "usr/share/icons").glob("Spaced-Icons-*/scalable/places/user-desktop.svg"):
            self.assertNotIn(house, picture.read_text(), picture.parts[-4])

    def test_drawn_folders_match_their_script(self):
        # Change scripts/make-folder-icons.py, not the pictures.
        spec = importlib.util.spec_from_file_location("folders", ROOT / "scripts/make-folder-icons.py")
        folders = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(folders)
        for theme, draw in folders.THEMES.items():
            places = OVERLAY / f"usr/share/icons/Spaced-Icons-{theme}/scalable/places"
            pictures = {name: (places / f"{name}.svg").read_text() for name in ("folder", *folders.MARKS)}
            self.assertEqual(len(pictures), len(set(pictures.values())), f"{theme}: two folders look the same")
            for name, mark in {"folder": None, **folders.MARKS}.items():
                self.assertIn(draw(mark)[1], pictures[name], f"{theme}: {name}")

    def test_mixed_light_themes_override_panel_disk_icon_in_sidebar(self):
        # Papirus supplies a white drive-harddisk under its panel directory,
        # but Caja requests the same name for its light File System sidebar.
        for theme in self.themes:
            if theme["dark"] or not theme.get("panel_dark", False):
                continue
            with self.subTest(theme=theme["id"]):
                icon_name = theme["gtk_theme"].replace("Spaced-", "Spaced-Icons-", 1)
                icon_root = OVERLAY / "usr/share/icons" / icon_name
                metadata = (icon_root / "index.theme").read_text()
                directories = re.search(r"^Directories=(.+)$", metadata, re.MULTILINE).group(1).split(",")
                self.assertIn("scalable/devices", directories)
                root = ET.parse(icon_root / "scalable/devices/drive-harddisk.svg").getroot()
                foreground = root.find("{http://www.w3.org/2000/svg}path").get("fill")
                css = (THEME_ROOT / theme["gtk_theme"] / "gtk-3.0/gtk.css").read_text()
                background = re.search(r"@define-color\s+theme_base_color\s+(#[0-9a-fA-F]{6})", css).group(1)
                self.assertGreaterEqual(contrast(foreground, background), 3)

    def test_theme_identity_is_contiguous(self):
        for theme in self.themes:
            gtk_theme = theme["gtk_theme"]
            root = THEME_ROOT / gtk_theme
            metatheme = (root / "index.theme").read_text(encoding="utf-8")
            gtk_index = (root / "gtk-3.0/index.theme").read_text(encoding="utf-8")
            with self.subTest(theme=theme["id"]):
                self.assertIn(f"GtkTheme={gtk_theme}", metatheme)
                self.assertIn(f"MetacityTheme={gtk_theme}", metatheme)
                self.assertIn(f'gtk-theme-name = "{gtk_theme}"', gtk_index)
                icon_match = re.search(r"^IconTheme=(.+)$", metatheme, re.MULTILINE)
                self.assertIsNotNone(icon_match)
                icon_root = OVERLAY / "usr/share/icons" / icon_match.group(1)
                self.assertTrue(icon_root.is_dir(), f"missing icon theme: {icon_root}")

        # Older themes legitimately inherit an upstream Metacity engine name.
        # New themes must not accidentally retain the source theme's identity.
        aero_dark = (THEME_ROOT / "Spaced-Win7Aero-Dark" /
                     "metacity-1/metacity-theme-3.xml").read_text(encoding="utf-8")
        self.assertIn("<name>Spaced-Win7Aero-Dark</name>", aero_dark)

    def test_text_areas_use_the_theme_colours(self):
        # A fixed dark colour for "textview text:backdrop" turned every
        # inactive editor dark, in the light themes too.
        css = re.sub(r"/\*.*?\*/", "", (THEME_ROOT / "Spaced-Dark/gtk-3.0/gtk-widgets.css")
                     .read_text(encoding="utf-8"), flags=re.S)
        rules = [(selector.strip(), body) for selector, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css)
                 if "textview" in selector]
        self.assertTrue(any(":backdrop" in selector for selector, _ in rules))
        for selector, body in rules:
            self.assertNotRegex(body, r"color:\s*(#|white|black)", selector)

    def test_window_content_never_has_the_colour_of_the_panel(self):
        # Ubuntu's Appearance Preferences had the black of the top bar behind its tabs.
        css = re.sub(r"/\*.*?\*/", "", (THEME_ROOT / "Spaced-Dark/gtk-3.0/gtk-widgets.css")
                     .read_text(encoding="utf-8"), flags=re.S)
        for selector, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css):
            if "notebook" in selector:
                self.assertNotIn("@panel_bg_color", body, selector.strip())

    def test_links_are_readable(self):
        for theme in self.themes:
            css = (THEME_ROOT / theme["gtk_theme"] / "gtk-3.0/gtk.css").read_text()
            colours = dict(re.findall(r"@define-color (\w+) (#\w{6});", css))
            for link in ("link_color", "link_visited_color"):
                for surface in ("theme_bg_color", "theme_base_color"):
                    with self.subTest(theme=theme["id"], link=link, surface=surface):
                        self.assertGreaterEqual(contrast(colours[link], colours[surface]), 4.5)

    def test_windows_7_dark_has_the_icons_of_windows_7(self):
        # Drawn in near-black, they were black tiles on the white column of the menu.
        icons = OVERLAY / "usr/share/icons"
        for light in (icons / "Spaced-Icons-Win7/scalable/spaced-apps").glob("*.svg"):
            dark = icons / "Spaced-Icons-Win7Aero-Dark/scalable/spaced-apps" / light.name
            self.assertEqual(light.read_bytes(), dark.read_bytes(), light.name)

    def test_menu_lists_have_one_colour(self):
        # The list's colour ended after the last app, and a white box in the blue
        # selection of Windows XP hid the white name in it.
        shared = (THEME_ROOT / "Spaced-Dark/gtk-3.0/spaced-overrides.css").read_text()
        self.assertRegex(shared, r"\.brisk-layout \.apps-list button label \{\s*background-color: transparent;")
        for theme, layout in (("Win311", "win311"), ("Geoworks", "geoworks"), ("Mint", "mint")):
            css = (THEME_ROOT / f"Spaced-{theme}/gtk-3.0/gtk.css").read_text()
            self.assertRegex(css, rf"\.{layout} #layout-applications viewport,\s*[^{{]*\.apps-list[^{{]*"
                                  r"\{\s*background-color:", theme)

    def test_panels_show_no_grips_and_their_menus_look_like_menus(self):
        # The three dots beside each applet are drawn in the frame's text colour; no
        # original has them. The panel's popup menus must not get the panel's own colours.
        shared = (THEME_ROOT / "Spaced-Dark/gtk-3.0/spaced-overrides.css").read_text()
        self.assertRegex(shared, r"(?s)\.popup\.mate-panel-menu-bar menu menuitem:not\(:hover\)[^}]*"
                                 r"background-color: transparent;")
        for theme in self.themes:
            with self.subTest(theme=theme["id"]):
                css = (THEME_ROOT / theme["gtk_theme"] / "gtk-3.0/gtk.css").read_text()
                self.assertRegex(css, r"MatePanelAppletFrame, MatePanelAppletFrameDBus \{ color: transparent; \}")
                self.assertIn("spaced-overrides.css", css)

    def test_wallpapers_are_not_duplicated_in_legacy_source_tree(self):
        self.assertFalse((ROOT / "SpacedLinuxWallpapers").exists())
        aliases = ("SpacedBack.png", "SpacedBackLight.png",
                   "spaced-orbit-4k.png")
        for name in aliases:
            with self.subTest(alias=name):
                self.assertFalse((WALLPAPER_ROOT / name).exists())

        images = [path for path in WALLPAPER_ROOT.iterdir()
                  if path.is_file() and not path.is_symlink()]
        digests = {}
        for path in images:
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            self.assertNotIn(digest, digests,
                             f"duplicate wallpaper bytes: {path.name} and {digests.get(digest)}")
            digests[digest] = path.name


if __name__ == "__main__":
    unittest.main()
