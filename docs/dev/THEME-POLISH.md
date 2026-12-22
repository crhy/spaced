# Theme polish checklist

What makes a Spaced theme look finished (#499 and #502, December 2026), so every new theme starts there.
[MATE-theming.md](MATE-theming.md) explains how themes work; this page is about how they should look and feel.

**A new theme's window frame is a few lines in `scripts/render-window-frames.py`**: its colours, its corners and one of
the button styles. The script writes the frame from a shared template (`scripts/window-frame.xml.in`), so the theme gets
everything below for free. Do not edit a `metacity-theme-3.xml` by hand.

![The default Spaced desktop in real Compiz](../themes/spaced-clear-glass/live.jpg)

## Look at the real thing first

    scripts/render-desktop-live.sh spaced-clear /tmp/desktop.png 1366 768
    scripts/render-desktop-live.sh spaced-clear /tmp/desktop4k.png 3840 2160 2
    scripts/render-frame-live.sh Spaced-Clear /tmp/frame.png 2

The first two photograph the whole desktop: real Compiz with Spaced's own settings, the panel, Caja and Pluma, at any
size (`BLUR=0` for weak graphics). The third is a quick look at the frame alone. Always look at 1x
**and** 2x, active and inactive, and at a button under the pointer (`HOVER="1796 168"`), and zoom into the corners. The
old frame passed its tests, which measured a drawing of the frame; the photograph showed white borders at once.

## The frame

| Rule | Why |
|---|---|
| Frame and application are one surface: the titlebar is the colour of the menu bar (`menubar_bg_color`). | A band with a hard edge read as two frames, and a fade reads as a strip stuck on top. |
| A glass theme is glass all over: the frame and the applications are both see-through, at an even strength. Turn off the decorator's own fade (`marco-theme-*-shade-opacity`). | That fade runs from solid beside the window to clear at the rim, so the frame never looks like one pane. |
| One bright line on the top edge, strongest in the middle (a horizontal gradient). No streaks, no second band. | One highlight reads as glass. Several read as noise. |
| A dark outer line with a lighter line just inside it. | Keeps the window distinct on a dark and on a bright wallpaper. |
| The active window must be obvious: brighter title, buttons and rim, and in a glass theme an inactive frame that is clearly more see-through (`frame_opacity` in `spaced-theme-opacity`). | The active window's buttons used to be *dimmer* than the others'. |
| Look at it over a white wallpaper too. | Glass turns pale there; the title must stay readable. |
| Fixed colours in the frame XML, no `gtk:custom()`. | The decorator can start before it knows the GTK theme, and then painted white borders and an unreadable title. |
| Lengths that must grow on a 4K screen go in `Px…` constants. | `spaced-window-frame-scale` doubles `Px` constants and the corners. A bare `1` or a fixed arc stays tiny at 2x. Marco cuts a corner of value r along a circle of radius r + √r, and the outline follows that circle. |

## The buttons

| Rule | Why |
|---|---|
| At least 36x28 px each, no gaps between them (`button_border` all zero). | Easy to hit. `scripts/check.sh` refuses less than 32x27 (#279). |
| `left_titlebar_edge` and `right_titlebar_edge` are 0 in the `max` geometry. | On a maximized window, Close reaches the corner of the screen: throw the pointer there and click. |
| Draw them as vectors, at both sizes, with `scripts/render-window-frames.py`. | Stretched 19 px pictures look blurry. |
| Put a theme's own 2x set in `usr/share/spaced-themes/hidpi-2x/<theme>/`. | Without it the theme gets the old shared set on a 4K screen. |
| Give them the character of the theme: lights, bevels, glass plates, thin marks. Each needs a rest, pointer, pressed and inactive look, and Close stands out. | Fifteen themes once shared the same generic marks. |
| With the title on the left, the application's icon goes before it. | The space is there anyway, and empty it looks like a mistake. |
| The `max` frame styles draw `unmaximize_*`, not `maximize_*`. | A maximized window must offer Restore. |
| Centre them with `(height - object_height) / 2`, never a fixed `y`. | They stay level with the title when the size changes. |

Measure with real clicks: `scripts/tests/titlebar-hit-test.sh <theme>`.

## The applications

- Widget rules use the theme's named colours (`@theme_base_color`), never a hex value. One forgotten `#252a2c` turned
  the text area of every inactive window dark, in the light themes too.
- Check `:backdrop`: put a second window in front and look at the one behind.
- `dark_shadow` and `light_shadow` draw the lines beside scrollbars, tabs and toolbars. Keep them close to the window
  colour. Black in a light theme or white in a dark one cuts across every window.

## The panel

- Without a picture or colour of the user's own, the panel window and every applet paint `panel_bg_color`, and nothing
  in between paints anything. A transparent applet is a hole: the wallpaper shows through.
- With the user's own picture or colour, everything on top of it must be transparent.
  `scripts/panel-background-gate.sh` checks that on a real panel.

## The preview tile

`scripts/render-theme-previews.py` draws the tiles in the theme chooser. It uses the theme's real
frame, buttons, wallpaper and icons, and shows a glass theme as glass, without extra work. Run it after
changing a theme's colours, wallpaper or opacity.

![The preview tiles](../themes/all/previews.jpg)

## Before you call it done

1. Photographs at 1x and 2x, active and inactive, with a button under the pointer.
2. `scripts/tests/titlebar-hit-test.sh <theme>`.
3. `scripts/render-theme-previews.py`, then look at the tile.
4. `tests/test_window_frames.py` holds every theme to these rules.
5. `bash scripts/check.sh`.
