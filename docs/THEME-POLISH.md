# Theme polish checklist

What made the default Spaced theme's window frame good (#499, December 2026), written down so every theme gets the
same finish. The reference is `Spaced-Clear`: copy from its `metacity-1/metacity-theme-3.xml`.
[MATE-theming.md](MATE-theming.md) explains how themes work; this page is about how they should look and feel.

![The default frame in real Compiz at 2x](themes/spaced-clear-glass/live-2x.jpg)

## Look at the real thing first

    scripts/render-frame-live.sh Spaced-Clear /tmp/frame.png 2

This runs real Compiz and gtk-window-decorator on a virtual screen, over the theme's own wallpaper. Always look at 1x
**and** 2x, active and inactive, and at a button under the pointer (`HOVER="1796 168"`), and zoom into the corners. The
old frame passed its tests, which measured a drawing of the frame; the photograph showed white borders at once.

## The frame

| Rule | Why |
|---|---|
| One continuous vertical fade, ending in the colour of the menu bar (`menubar_bg_color`). | A band with a hard edge read as two frames. A fade that ends elsewhere leaves a seam above the menu. |
| One bright line on the top edge, strongest in the middle (a horizontal gradient). No streaks, no second band. | One highlight reads as glass. Several read as noise. |
| A dark outer line with a lighter line just inside it. | Keeps the window distinct on a dark and on a bright wallpaper. |
| The active window must be obvious: brighter title, buttons and rim, and in a glass theme an inactive frame that is clearly more see-through (`frame_opacity` in `spaced-theme-opacity`). | The active window's buttons used to be *dimmer* than the others'. |
| Look at it over a white wallpaper too. | Glass turns pale there; the title must stay readable. |
| Fixed colours in the frame XML, no `gtk:custom()`. | The decorator can start before it knows the GTK theme, and then painted white borders and an unreadable title. |
| Lengths that must grow on a 4K screen go in `Px…` constants. `PxCorner` equals `rounded_top_left/right`. | `spaced-window-frame-scale` doubles `Px` constants. A bare `1` or a fixed arc stays tiny at 2x and misses the corner. |

## The buttons

| Rule | Why |
|---|---|
| At least 36x28 px each, no gaps between them (`button_border` all zero). | Easy to hit. `scripts/check.sh` refuses less than 32x27 (#279). |
| `left_titlebar_edge` and `right_titlebar_edge` are 0 in the `max` geometry. | On a maximized window, Close reaches the corner of the screen: throw the pointer there and click. |
| Draw them as vectors, at both sizes, with `scripts/render-frame-glyphs.py`. | Stretched 19 px pictures look blurry. |
| Put a theme's own 2x set in `usr/share/spaced-themes/hidpi-2x/<theme>/`. | Without it the theme gets the old shared set on a 4K screen. |
| A faint disc at rest, a lit disc under the pointer, red only for Close. | Shows how big the target is, and which button is dangerous. |
| The `max` frame styles draw `unmaximize_*`, not `maximize_*`. | A maximized window must offer Restore. |
| Centre them with `(height - object_height) / 2`, never a fixed `y`. | They stay level with the title when the size changes. |

Measure with real clicks: `scripts/tests/titlebar-hit-test.sh <theme>`.

## The applications

- Widget rules use the theme's named colours (`@theme_base_color`), never a hex value. One forgotten `#252a2c` turned
  the text area of every inactive window dark, in the light themes too.
- Check `:backdrop`: put a second window in front and look at the one behind.

## The preview tile

`scripts/render-theme-previews.py` draws the tiles in the theme chooser. It reads `spaced-theme-opacity`, so a
translucent theme gets a glass frame and panel, and a frosted theme a glass window, without extra work. Run it after
changing a theme's colours, wallpaper or opacity.

## Before you call it done

1. Photographs at 1x and 2x, active and inactive, with a button under the pointer.
2. `scripts/tests/titlebar-hit-test.sh <theme>`.
3. `scripts/render-theme-previews.py`, then look at the tile.
4. `tests/test_spaced_clear_glass.py` holds these rules for the default theme. Extend it to the theme you worked on.
5. `bash scripts/check.sh`.
