# Spaced Linux MATE panel layout

This document describes the panel implementation at commit `f462bdb4b4d3916caf1617159056f2743b016acf`.

For the complete theme runtime, see [MATE-theming.md](MATE-theming.md). For panel colors, see [THEME-COLORS.md](THEME-COLORS.md#panel-colors).

## Shrink to content

Run `spaced-panel-arrange --shrink-to-content` in your desktop session to
let MATE size the first panel to its applets as you add or remove items.
Run `spaced-panel-arrange --expand` to fill the screen edge again.
These commands change only the panel’s Expand setting.

## One applet composition

Every selectable Spaced theme uses the same applet composition:

```text
[Brisk Menu] [Window List] ........ [Volume] [Notification Area] [Clock] [Show Desktop]
```

The canonical bottom layout contains:

```ini
[Toplevel bottom]
expand=true
orientation=bottom
size=30
auto-hide=false

[Object brisk-menu]
object-type=applet
applet-iid=BriskMenuFactory::BriskMenu
toplevel-id=bottom
position=0
locked=true

[Object window-list]
object-type=applet
applet-iid=WnckletFactory::WindowListApplet
toplevel-id=bottom
position=20
locked=true

[Object notification-area]
object-type=applet
applet-iid=NotificationAreaAppletFactory::NotificationArea
toplevel-id=bottom
position=63
relative-to-edge=end
locked=true

[Object volume-control-applet]
object-type=applet
applet-iid=GvcAppletFactory::GvcApplet
toplevel-id=bottom
position=60
relative-to-edge=end
locked=true

[Object clock]
object-type=applet
applet-iid=ClockAppletFactory::ClockApplet
toplevel-id=bottom
position=66
relative-to-edge=end
locked=true

[Object show-desktop]
object-type=applet
applet-iid=WnckletFactory::ShowDesktopApplet
toplevel-id=bottom
position=0
relative-to-edge=end
locked=true
```

All objects are locked. Theme changes do not add, remove, or reorder applets.

The end group reads [Notification Area] [Volume] [Clock] [Show Desktop] from
left to right: the tray takes the outermost end slot (position 66), then the
volume applet (63), the clock (60) and Show Desktop (0). mate-panel gives the
notification-area applet a 10 px drag handle on its left edge (`HANDLE_SIZE`
in `panel-applet-frame.c`), so the tray icon starts 10 px inside its own slot.
With the tray between two icons that handle leaves a 10 px empty strip between
them - the gap rhY kept seeing on 12.26.1 even after the tray moved left of
the volume (#472). With the documented order the tray is the outermost end
applet, so its handle strip faces the empty middle of the panel and every
neighbouring pair of icons sits flush.

Panels that already exist keep the old order, because a layout only applies to
a new or reset profile. The next theme switch migrates them once:
`spaced-panel-arrange` reloads the end-group applets to the documented order
and records the one-time marker `~/.config/spaced/panel-tray-order-v2`. A
panel is left alone when the tray or the volume applet is missing, when either
is not end-relative, or when the order is already canonical. The clock joins
the migration only while it is end-relative on the same toplevel; Hyprland
keeps its clock centred (#445).

## Layout files

Twelve layout files serve seventeen selectable themes:

```text
spaced-linux.layout
spaced-macos.layout
spaced-android.layout
spaced-win311.layout
spaced-winxp.layout
spaced-win7.layout
spaced-hyprland.layout
spaced-ubuntu.layout
spaced-mint.layout
spaced-win11-light.layout
spaced-win11-dark.layout
spaced-geoworks.layout
```

Based Spaced, Linux Dark, Linux Light, and HyprSpaced all use `spaced-linux.layout`; Windows 7 Aero and Win7Aero Dark both use `spaced-win7.layout`. Every file keeps the same applets in the same order; the exception is
Hyprland and Ubuntu, whose layouts centre the clock (`relative-to-edge=center`,
position 0) so it stays centred at any panel width (#473). Centring the clock
leaves the end slot it vacated empty, so they park Show Desktop in it
(`position=60`, end-relative) and the end group stays flush (#472). macOS,
Android, Hyprland and Ubuntu start at the top (Hyprland uses a thin 26 px bar,
Ubuntu a 30 px one), both Windows 7 variants start with a 40 px
bottom panel, and the others start with a 30 px bottom panel.

The layouts establish a new profile. Normal theme switching does not reload or replace the layout. Instead, `spaced-switch-theme` moves and resizes the existing panel.

## Theme mapping

| Theme | Layout | Runtime edge | Size | Cairo Dock |
|---|---|---|---|---|
| Based Spaced | `spaced-linux` | bottom | 30 | off |
| Spaced Linux Dark | `spaced-linux` | bottom | 30 | off |
| Spaced Linux Light | `spaced-linux` | bottom | 30 | off |
| macOS | `spaced-macos` | top | 30 | on |
| Windows 3.11 | `spaced-win311` | bottom | 30 | off |
| Windows XP | `spaced-winxp` | bottom | 30 | off |
| Windows 7 Aero | `spaced-win7` | bottom | 40 | taskbar |
| Spaced Win7Aero Dark | `spaced-win7` | bottom | 40 | taskbar |
| Hyprland | `spaced-hyprland` | top | 26 | on |
| HyprSpaced | `spaced-linux` | bottom | 30 | off |
| Ubuntu | `spaced-ubuntu` | top | 30 | on (left edge) |
| Linux Mint | `spaced-mint` | bottom | 40 | taskbar |
| Windows 11 Light | `spaced-win11-light` | bottom | 46 | taskbar |
| Windows 11 Dark | `spaced-win11-dark` | bottom | 46 | taskbar |
| GeoWorks | `spaced-geoworks` | bottom | 30 | off |
| Android | `spaced-android` | top | 30 | on |

`overlays/usr/share/spaced-themes/themes.json` is the runtime source for `panel_layout`, `panel_position`, `panel_size`, optional `panel_color`, optional `panel_opacity`, and `cairo_dock`.

## Runtime behavior

`spaced-switch-theme` operates on existing toplevel IDs named `bottom` and `top` when those schemas exist. For each one it sets:

```text
orientation
size
background/type
background/color
background/opacity
y
y-bottom
x
x-right
```

For a top panel:

```text
y = 0
y-bottom = -1
```

For a bottom panel:

```text
y = -1
y-bottom = 0
```

For a left panel:

```text
x = 0
x-right = -1
```

The helper never runs `mate-panel --replace`. Replacing the process during a theme switch can lose the notification-area X selection and break tray applets.

Changing the `default-layout` key does not itself rebuild an existing user's panel. It identifies the layout for new/reset profiles; the helper's orientation and size writes handle normal theme changes.

## Panel color channels

Panel color is not controlled in one place.

### GTK3 widget surface

The active GTK theme paints panel widgets through selectors in `spaced-overrides.css` and the theme's own `gtk.css`, using:

```text
@panel_bg_color
@panel_fg_color
```

This controls labels, menus, applet plugs, buttons, and related child widgets.

### Explicit MATE toplevel background

Six themes currently set a `panel_color` in `themes.json`:

| Theme | Explicit toplevel background |
|---|---|
| Based Spaced | `#100d0e` |
| Spaced Linux Dark | `#2f2f2f` |
| Windows 11 Dark | `#17243b` |
| Android | `#263238` |
| Windows 7 Aero | `#183b60` at opacity 44500 |
| Spaced Win7Aero Dark | `#101a27` at opacity 44500 |
| Ubuntu | `#131313` |

For those themes the helper writes:

```text
type = color
color = <panel_color>
opacity = <panel_opacity, or 65535 when omitted>
```

For other themes it writes `type = none`, allowing GTK CSS to provide the outer appearance.

The toplevel background and GTK widget CSS are independent. Diagnose the outer panel surface separately from applet and button surfaces.

### Applet host surfaces (issue #387)

The Menu, clock/date, volume and show-desktop applets run in separate processes,
so each arrives wrapped in its own host widget. `spaced-overrides.css` gives those
hosts `@panel_bg_color`, and every selectable theme then clears them again in its
own `gtk-3.0/gtk.css`, after the `@import` lines:

```text
.mate-panel-menu-bar #PanelApplet, .gnome-panel-menu-bar #PanelApplet,
#MatePanelWidget #PanelApplet, PanelApplet, MatePanelApplet, NaTrayApplet,
#PanelPlug, #PanelPlug > box, #PanelPlug > widget,
#PanelApplet, #PanelApplet > box, #PanelApplet > widget
```

Those hosts take `background-color: transparent`, `background-image: none`,
`border-color: transparent` and `box-shadow: none`, and keep the theme's own
`@panel_fg_color` for their labels. A translucent panel fill or a `type image`
panel picture therefore reaches the applet sections instead of stopping at their
edge. Only the hosts clear: applet buttons such as `#PanelApplet button`,
`#PanelPlug button` and `button.brisk-button` keep their own surfaces, and the
theme's `.mate-panel` fill is untouched. `scripts/check.sh` and
`tests/test_panel_applet_surfaces.py` fail if a theme loses that rule.

### GTK2 panel colors

Legacy panel-related GTK2 widgets use `panel_bg_color` and `panel_fg_color` from the active theme's `gtk-2.0/gtkrc`.

## Theme-specific panel rules

Several themes intentionally add more than a palette change:

- **Windows 11 Dark** uses flat rounded taskbar buttons, translucent hover/checked surfaces, and a thin active indicator.
- **Windows XP** uses a saturated blue Luna taskbar gradient and a green Brisk/Start button gradient.
- **Windows 7 Aero** uses a translucent blue glass taskbar and pale-blue controls.
- **Spaced Win7Aero Dark** uses darker blue-gray glass, dark application surfaces, and a high-contrast pale-blue selection.
- **Ubuntu** uses a flat near-black top bar with a centred clock; its dock fills the left edge.
- **GeoWorks** expands selectors so separate applet plug processes receive the dark-cyan surface.
- **Spaced Linux Dark and Light** remain visually restrained and use their semantic panel palette.

When changing a panel color, inspect both the semantic palette and any theme-specific selectors near the end of that theme's `gtk.css`.

## Cairo Dock

Cairo Dock is enabled for macOS, Android, Hyprland and Ubuntu. On Windows 7,
Windows 11 and Linux Mint it lies on the panel as the taskbar.

`taskbar=true` in a theme's dock preset means that the dock also shows the open
windows. `spaced-dock-supervise` then takes the panel's Window List away
(`spaced-panel-arrange --dock-running`) and gives it back (`--dock-gone`)
whenever that dock ends, so minimized windows are always reachable (#484).

On first use, `spaced-switch-theme`:

1. copies the upstream `Default-Single` theme into `~/.config/cairo-dock/current_theme`;
2. replaces its launchers with the Spaced launcher set;
3. clears the configured module list and uses normal visibility;
4. starts Cairo Dock with the software backend used by the project.

When a non-dock theme is selected, the helper stops the user's `cairo-dock` process.

The dock is not part of the MATE panel process, and its colors are not guaranteed to match every GTK panel rule.

## Defaults

The GSettings override establishes:

```ini
[org.mate.panel]
default-layout='spaced-linux'

[org.mate.panel.applet.clock]
format='12-hour'
show-date=false
```

The repository does not currently ship `/etc/dconf/db/local.d/01-spaced` or `02-panel`, and it does not define Fahrenheit or mph panel-clock unit defaults in the Spaced override. Do not cite those as current sources.

## Verification

Check the registry:

```bash
python3 - <<'PY'
import json
from pathlib import Path

themes = json.loads(Path("overlays/usr/share/spaced-themes/themes.json").read_text())["themes"]
for theme in themes:
    print(
        theme["id"],
        theme["panel_layout"],
        theme["panel_position"],
        theme["panel_size"],
        theme.get("panel_color", "CSS"),
        "dock" if theme["cairo_dock"] else "no-dock",
    )
PY
```

Inspect the live panel:

```bash
gsettings get org.mate.panel default-layout

gsettings get \
  org.mate.panel.toplevel:/org/mate/panel/toplevels/bottom/ \
  orientation

gsettings get \
  org.mate.panel.toplevel:/org/mate/panel/toplevels/bottom/ \
  size

gsettings get \
  org.mate.panel.toplevel:/org/mate/panel/toplevels/bottom/background/ \
  type
```

After a theme change, verify:

- the panel is on the intended edge;
- it remains 30 px high unless the registry was deliberately changed;
- all six applets remain present;
- the notification area still owns its tray selection;
- the outer toplevel and child applet surfaces both have the intended colors;
- macOS and Android start the dock, while other themes stop it.
