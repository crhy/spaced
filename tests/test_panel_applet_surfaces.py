"""Issue #387: every shipped theme must let the panel's applets inherit the
panel's own background.

The Menu, clock/date, volume and show-desktop applets run out of process, so
each one arrives wrapped in its own host widget (`#PanelApplet`, `#PanelPlug`,
`NaTrayApplet` ...). If a theme paints those hosts, the user's panel fill or
panel picture stops at the applet edge and the sections read as grey slabs.
"""

import json
import os
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OVERLAY = ROOT / "overlays"
THEME_ROOT = OVERLAY / "usr/share/themes"
REGISTRY = OVERLAY / "usr/share/spaced-themes/themes.json"

# The selector list proven in Spaced-Win7Aero-Dark/gtk-3.0/gtk.css.
HOST_SELECTORS = (
    ".mate-panel-menu-bar #PanelApplet",
    ".gnome-panel-menu-bar #PanelApplet",
    "#MatePanelWidget #PanelApplet",
    "PanelApplet",
    "MatePanelApplet",
    "NaTrayApplet",
    "#PanelPlug",
    "#PanelPlug > box",
    "#PanelPlug > widget",
    "#PanelApplet",
    "#PanelApplet > box",
    "#PanelApplet > widget",
)

HOST_DECLARATIONS = ("background-color: transparent",
                     "background-image: none",
                     "border-color: transparent",
                     "box-shadow: none")

# Themes that already shipped this rule before issue #387 was scoped.
ALREADY_INHERITING = ("Spaced-Win7", "Spaced-Win7Aero-Dark", "Spaced-Ubuntu")

# The reopened half of issue #387: clearing the hosts was not enough, because
# the applets' own children (buttons, boxes) still paint the shared grey block
# on top of the panel picture. mate-panel tags every out-of-process applet's
# GtkPlug with mate-custom-panel-background exactly when it paints the plug
# window itself (image or colour panel mode), so the child surfaces may only
# clear under that class; solid mode keeps the grey block.
SCOPED_SELECTORS = (
    "#PanelPlug.mate-custom-panel-background > box",
    "#PanelPlug.mate-custom-panel-background > widget",
    "#PanelPlug.mate-custom-panel-background button",
    "#PanelPlug.mate-custom-panel-background #PanelApplet > box",
    "#PanelPlug.mate-custom-panel-background #PanelApplet > widget",
    "#PanelPlug.mate-custom-panel-background #PanelApplet button",
    "#PanelPlug.mate-custom-panel-background #PanelApplet togglebutton",
    "#PanelPlug.mate-custom-panel-background #showdesktop-button",
    "#PanelPlug.mate-custom-panel-background #PanelApplet #showdesktop-button",
)

SCOPED_DECLARATIONS = ("background-color: transparent",
                       "background-image: none",
                       "border-color: transparent",
                       "box-shadow: none")

HEX_PATTERN = re.compile(r"#[0-9a-fA-F]{3,8}\b")


def css_rules(css):
    """Return (selectors, declarations) pairs for a flat GTK stylesheet."""
    css = re.sub(r"/\*.*?\*/", " ", css, flags=re.S)
    for match in re.finditer(r"([^{}]+)\{([^{}]*)\}", css):
        selectors = re.sub(r"\s+", " ", match.group(1)).strip()
        yield selectors, re.sub(r"\s+", " ", match.group(2)).strip()


def rule_tokens(selectors):
    return [token.strip() for token in selectors.split(",") if token.strip()]


def host_rules(css):
    """Rules that clear the whole out-of-process applet host selector list."""
    for selectors, declarations in css_rules(css):
        tokens = rule_tokens(selectors)
        if all(host in tokens for host in HOST_SELECTORS):
            yield tokens, declarations


def scoped_rules(css):
    """Rules that clear the applet child surfaces under a tagged plug."""
    for selectors, declarations in css_rules(css):
        tokens = rule_tokens(selectors)
        if all(token in tokens for token in SCOPED_SELECTORS):
            yield tokens, declarations


def normalize_hex(color):
    color = color.lower()
    if len(color) == 4:  # #rgb expands to #rrggbb
        return "#" + "".join(char * 2 for char in color[1:])
    return color


class PanelAppletSurfaceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        themes = json.loads(REGISTRY.read_text(encoding="utf-8"))["themes"]
        cls.themes = themes

    def css_for(self, gtk_theme):
        return (THEME_ROOT / gtk_theme / "gtk-3.0/gtk.css").read_text(
            encoding="utf-8")

    def test_every_registry_theme_clears_the_applet_hosts(self):
        for theme in self.themes:
            css = self.css_for(theme["gtk_theme"])
            rules = list(host_rules(css))
            with self.subTest(theme=theme["id"]):
                self.assertTrue(
                    rules,
                    "applet hosts are painted, so Menu/clock/volume/"
                    "show-desktop cannot inherit the panel background")
                for tokens, declarations in rules:
                    for declaration in HOST_DECLARATIONS:
                        self.assertIn(declaration, declarations)

    def test_host_rule_names_every_out_of_process_applet_host(self):
        for theme in self.themes:
            tokens = {token for rule in host_rules(self.css_for(theme["gtk_theme"]))
                      for token in rule[0]}
            with self.subTest(theme=theme["id"]):
                for host in HOST_SELECTORS:
                    self.assertIn(host, tokens, f"{host} can still paint a rectangle")

    def test_host_rules_reuse_the_theme_colour_and_add_no_new_hex(self):
        for theme in self.themes:
            css = self.css_for(theme["gtk_theme"])
            defined = {normalize_hex(value)
                       for value in re.findall(
                           r"@define-color\s+\w+\s+(#[0-9a-fA-F]{3,8})", css)}
            with self.subTest(theme=theme["id"]):
                for tokens, declarations in host_rules(css):
                    color = re.search(r"(^|;)\s*color:\s*([^;]+)", declarations)
                    self.assertIsNotNone(
                        color, "applet labels lose the theme's text colour")
                    value = color.group(2).strip()
                    if value.startswith("@"):
                        self.assertNotIn(" ", value, "applet text colour "
                                         "must be one theme colour token")
                    else:
                        self.assertIn(normalize_hex(value), defined,
                                      "applet text must reuse a colour the "
                                      "theme already defines")
                    for hex_value in HEX_PATTERN.findall(declarations):
                        self.assertIn(
                            normalize_hex(hex_value), defined,
                            f"{hex_value} is a hard-coded colour the theme "
                            f"does not define")

    def test_panel_surface_fill_stays_opaque_behind_the_hosts(self):
        for theme in self.themes:
            css = self.css_for(theme["gtk_theme"])
            fills = []
            for selectors, declarations in css_rules(css):
                tokens = rule_tokens(selectors)
                # The applet host rule clears its hosts; it is not the panel.
                if all(host in tokens for host in HOST_SELECTORS):
                    continue
                if not any(token.startswith(".mate-panel") for token in tokens):
                    continue
                background = re.search(r"background-color:\s*([^;]+)",
                                       declarations)
                if background:
                    fills.append(background.group(1).strip())
            with self.subTest(theme=theme["id"]):
                self.assertTrue(fills, "the theme no longer fills .mate-panel")
                self.assertNotIn("transparent", fills,
                                 "the panel surface itself became transparent")

    def test_no_theme_paints_the_panel_toplevel_child_containers(self):
        # mate-panel paints the user's picture/colour on the panel window and
        # tags only the toplevel with mate-custom-panel-background, so the
        # toplevel's child containers (its grid) must stay unpainted: an opaque
        # child covers the user's background in image and colour panel modes.
        # Spaced-Geoworks shipped exactly that bug and only the full real-panel
        # gate caught it; this keeps the fast suite guarding it too.
        child_container = re.compile(
            r"^\.(mate-panel-menu-bar|gnome-panel-menu-bar)\s*>\s*(grid|box)$")
        shipped = sorted(path.name for path in THEME_ROOT.iterdir()
                         if path.is_dir() and path.name.startswith("Spaced-"))
        for gtk_theme in shipped:
            offenders = []
            for selectors, declarations in css_rules(self.css_for(gtk_theme)):
                if not any(child_container.match(token)
                           for token in rule_tokens(selectors)):
                    continue
                background = re.search(r"background-color:\s*([^;]+)",
                                       declarations)
                if background and "transparent" not in background.group(1):
                    offenders.append(selectors)
            with self.subTest(theme=gtk_theme):
                self.assertEqual(
                    offenders, [],
                    "the panel's child containers are painted opaquely, so "
                    "they cover the user's panel background")

    def host_rule_tokens(self, css):
        return {token for rule in host_rules(css) for token in rule[0]}

    def test_applet_button_theming_survives_the_transparent_hosts(self):
        # Only the host surfaces clear; the applet buttons keep their own
        # surfaces, so no button selector may join the transparent rule.
        for theme in self.themes:
            with self.subTest(theme=theme["id"]):
                for token in self.host_rule_tokens(self.css_for(theme["gtk_theme"])):
                    self.assertNotIn("button", token)
        for gtk_theme, marker in (("Spaced-WinXP", "#PanelApplet button.brisk-button"),
                                  ("Spaced-WinXP", "button.brisk-button"),
                                  ("Spaced-Geoworks", "#PanelApplet button"),
                                  ("Spaced-Ubuntu", "#PanelPlug button"),
                                  ("Spaced-Win7", "#PanelPlug button"),
                                  ("Spaced-Win7Aero-Dark", "#PanelPlug button")):
            with self.subTest(theme=gtk_theme, marker=marker):
                self.assertIn(marker, self.css_for(gtk_theme))

    def test_themes_that_already_inherited_keep_their_rule(self):
        for gtk_theme in ALREADY_INHERITING:
            with self.subTest(theme=gtk_theme):
                self.assertTrue(list(host_rules(self.css_for(gtk_theme))))
                self.assertIn("#PanelPlug", self.css_for(gtk_theme))

    def test_picture_and_colour_modes_let_the_applet_children_inherit(self):
        # The reopened half of issue #387: clearing the hosts was not enough,
        # because the applets' own children (buttons, boxes) still paint the
        # shared grey block on top of the panel picture. The shared overrides
        # must clear those child surfaces under the mate-custom-panel-background
        # class mate-panel adds to the plug only in image/colour panel mode.
        css = (THEME_ROOT / "Spaced-Dark" / "gtk-3.0/spaced-overrides.css").read_text(
            encoding="utf-8")
        rules = list(scoped_rules(css))
        with self.subTest(rule="spaced-overrides.css"):
            self.assertTrue(
                rules,
                "applet buttons/boxes still paint grey slabs over the panel "
                "picture in image and colour panel modes")
            for tokens, declarations in rules:
                for declaration in SCOPED_DECLARATIONS:
                    self.assertIn(declaration, declarations)
                color = re.search(r"(^|;)\s*color:\s*([^;]+)", declarations)
                self.assertIsNotNone(
                    color, "applet labels lose the theme's text colour")
                self.assertEqual("@panel_fg_color", color.group(2).strip())
                for hex_value in HEX_PATTERN.findall(declarations):
                    self.fail(f"{hex_value} is a hard-coded colour in the "
                              "scoped applet rule")
            # Several selectors tie between the grey block and the scoped rule
            # (e.g. the grey block's `#PanelApplet button:not(.brisk-button)`
            # against the scoped `#PanelPlug.mate-custom-panel-background
            # button`), so the scoped rule must load after the grey block.
            self.assertGreater(
                css.find("#PanelPlug.mate-custom-panel-background > box,"),
                css.find("#PanelPlug button,"),
                "the scoped rule must follow the grey block to win the ties")

    def test_registry_covers_seventeen_themes(self):
        self.assertEqual(17, len(self.themes))
        self.assertEqual(17, len({theme["gtk_theme"] for theme in self.themes}))

    def test_every_shipped_theme_loads_the_shared_overrides(self):
        # The registry lists the seventeen selectable themes; Spaced-Dark is the
        # base theme that carries the shared rules and is not selectable. The
        # live panel gate (scripts/panel-background-gate.sh) tests every
        # theme *directory*, so a directory that never loads the shared
        # overrides would be tested but never fixed by them. All seventeen
        # must import Spaced-Dark's spaced-overrides.css.
        shipped = sorted(path.name for path in THEME_ROOT.iterdir()
                         if path.is_dir() and path.name.startswith("Spaced-"))
        self.assertIn("Spaced-Dark", shipped)
        for gtk_theme in shipped:
            css = self.css_for(gtk_theme)
            with self.subTest(theme=gtk_theme):
                self.assertRegex(
                    css, r"@import\s+url\([^)]*spaced-overrides\.css",
                    "the shared applet rules never load for this theme")

    def test_panel_background_gate_exists_and_is_wired(self):
        # Issue #387 was verified by unit tests alone for one release and the
        # reporter still saw grey slabs, so the real-panel gate must stay
        # wired into scripts/check.sh; deleting or unwiring it fails here.
        gate = ROOT / "scripts" / "panel-background-gate.sh"
        check = ROOT / "scripts" / "check.sh"
        self.assertTrue(gate.is_file(), "scripts/panel-background-gate.sh is gone")
        self.assertTrue(os.access(gate, os.X_OK), "the panel gate is not executable")
        gate_text = gate.read_text(encoding="utf-8")
        self.assertIn("PANEL_GATE_FULL", gate_text,
                      "the gate lost its full-matrix mode for releases")
        self.assertIn("Spaced-Dark", gate_text,
                      "the gate no longer covers the theme from the report")
        check_text = check.read_text(encoding="utf-8")
        self.assertIn("panel-background-gate.sh", check_text,
                      "scripts/check.sh no longer runs the panel background gate")


if __name__ == "__main__":
    unittest.main()
