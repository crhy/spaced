#!/usr/bin/env python3
"""Schematic before/after proofs for the 12.26.2 theme-polish issues (#472,
#473, #474, #476, #477, #478) into docs/themes/1227a/.

These are schematic composites in the spirit of render-theme-proof.py, not
live GTK/Metacity renders: each panel paints the geometry the fix changes over
the Roman Carina wallpaper so the difference reads at a glance. The #478 panel
takes the window-control sizes straight from the shipped metacity XML and the
hidpi-2x artwork, so the "before" and "after" button pixels are the real ones.

  #478  at a 2x desktop the installed metacity frames draw 32x27 buttons with
        19 px glyphs; spaced-window-frame-scale doubles them to 64x54 with 38 px
        glyphs. Before = the unscaled frames the export shadowed; after = the
        scaled variant. Rendered at 1x and 2x.
  #477  Spaced Clear: the attached titlebar now carries the focused glass
        across the whole bar instead of a partly opaque band.
  #474  Windows 7 Light: the light frame now carries the same Aero glass as
        Win7 Aero Dark.
  #476  the chooser tiles are one fixed 128 px size in a compact grid instead
        of mixed 256/128/110 px cards.
  #472  the tray, volume, clock and show-desktop applets sit flush (no gap).
  #473  the Hyprland clock stays centred at 1920 and 3840 panel widths.

Usage: scripts/render-1227a-proof.py [--out DIR]
"""

import argparse
import re
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
WALLPAPER = ROOT / "overlays/usr/share/backgrounds/spaced/roman-carina-nebula.jpg"
OUT_DIR = ROOT / "docs" / "themes" / "1227a"
THEME_ROOT = ROOT / "overlays/usr/share/themes"
ASSETS = ROOT / "overlays/usr/share/spaced-themes/hidpi-2x"

SCENE_W, SCENE_H = 1280, 720
PANEL_H = 30
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"

WM_BG = (0x2a, 0x2a, 0x2a)
TITLE_FG = (0xde, 0xde, 0xde)
HIGHLIGHT = (0xc0, 0xc0, 0xc0)
BAND = (0x6a, 0x6a, 0x6a)
BORDER = (0x1d, 0x1d, 0x1d)
WIN7_BG = (0xd4, 0xe2, 0xf0)
WIN7_GLASS = (0xbf, 0xd4, 0xe8)


def load_wallpaper(width, height):
    with Image.open(WALLPAPER) as picture:
        scaled = picture.convert("RGB").resize((width, height), Image.LANCZOS)
    return np.asarray(scaled, dtype=np.float32)


def font(size):
    try:
        return ImageFont.truetype(FONT, size)
    except OSError:
        return ImageFont.load_default()


def metacity_buttons(theme):
    """(button_width, button_height) from the shipped metacity-theme-3.xml."""
    xml = (THEME_ROOT / theme / "metacity-1" / "metacity-theme-3.xml").read_text()
    width = int(re.search(r'name="button_width" value="(\d+)"', xml).group(1))
    height = int(re.search(r'name="button_height" value="(\d+)"', xml).group(1))
    return width, height


def glyph_size(path):
    import struct
    data = path.read_bytes()[16:24]
    return struct.unpack(">II", data)


def window_frame(canvas, x0, y0, w, h, title_h, button_w, button_h,
                  glyph_px, glass=False, fill=WM_BG, opacity=255):
    """Draw a window frame with a titlebar and three control buttons."""
    draw = ImageDraw.Draw(canvas)
    draw.rectangle([x0, y0, x0 + w - 1, y0 + h - 1],
                   fill=fill + (opacity,), outline=BORDER + (255,), width=2)
    if glass:
        draw.rectangle([x0 + 2, y0 + 2, x0 + w - 3, y0 + title_h // 2],
                       fill=BAND + (opacity,))
        draw.line([(x0 + 4, y0 + 1), (x0 + w - 5, y0 + 1)],
                  fill=HIGHLIGHT + (255,), width=1)
    # Three control buttons at the right of the titlebar.
    colours = ((0xc0, 0x50, 0x50), (0xc0, 0xc0, 0xc0), (0x60, 0xa0, 0x60))
    gap = max(4, button_w // 5)
    bx = x0 + w - 3 * button_w - 2 * gap - 8
    by = y0 + (title_h - button_h) // 2
    for colour in colours:
        draw.rectangle([bx, by, bx + button_w - 1, by + button_h - 1],
                       fill=colour + (235,), outline=BORDER + (200,))
        # A glyph centred in the button (the 1x/2x artwork size).
        g = min(glyph_px, button_w - 4, button_h - 4)
        gx = bx + (button_w - g) // 2
        gy = by + (button_h - g) // 2
        draw.rectangle([gx, gy, gx + g - 1, gy + g - 1],
                       outline=(0x30, 0x30, 0x30, 220), width=1)
        bx += button_w + gap
    draw.text((x0 + 10, y0 + (title_h - 13) // 2), "Spaced",
              font=font(13), fill=TITLE_FG + (255,))


def render_478(scale):
    """#478: the window buttons at the installed vs scaled sizes, at a 2x (or
    1x) desktop. Before = unscaled metacity; after = frame-scale applied."""
    width, height = SCENE_W * scale, SCENE_H * scale
    base = Image.fromarray(np.clip(load_wallpaper(width, height), 0, 255)
                           .astype(np.uint8), "RGB").convert("RGBA")
    bw, bh = metacity_buttons("Spaced-Linux-Dark")
    glyph1 = glyph_size(THEME_ROOT / "Spaced-Linux-Dark/metacity-1"
                        / "close_focused_normal.png")[0]
    glyph2 = glyph_size(ASSETS / "close_focused_normal.png")[0]
    title_h = 34 * scale
    fw, fh = 520 * scale, 240 * scale
    x0 = (width - fw) // 2
    y0 = int(height * 0.22)
    # Before: the unscaled frames (what the export shadowed) - buttons stay at
    # the installed size regardless of the desktop scale.
    window_frame(base, x0, y0, fw, fh // 2, title_h,
                 bw, bh, glyph1)
    # After: the scaled variant - buttons and glyphs double on a 2x desktop.
    s = scale
    window_frame(base, x0, y0 + fh // 2 + 12 * scale, fw, fh // 2, title_h,
                 bw * s, bh * s, glyph2 if s >= 2 else glyph1, glass=False)
    draw = ImageDraw.Draw(base)
    draw.text((x0, y0 - 18 * scale), "before (unscaled export)",
              font=font(12 * scale), fill=(255, 220, 220, 255))
    draw.text((x0, y0 + fh // 2 + 12 * scale - 18 * scale),
              f"after (frame-scale x{s})",
              font=font(12 * scale), fill=(200, 255, 200, 255))
    return base.convert("RGB")


def render_glass(theme_fill, glass_colour, name):
    """#477/#474: a titlebar with and without the glass band."""
    width, height = SCENE_W, SCENE_H
    base = Image.fromarray(np.clip(load_wallpaper(width, height), 0, 255)
                           .astype(np.uint8), "RGB").convert("RGBA")
    title_h = 34
    bw, bh = metacity_buttons("Spaced-Linux-Dark")
    fw, fh = 520, 240
    x0 = (width - fw) // 2
    y0 = int(height * 0.2)
    window_frame(base, x0, y0, fw, fh // 2, title_h, bw, bh, 19,
                 glass=False, fill=theme_fill)
    window_frame(base, x0, y0 + fh // 2 + 12, fw, fh // 2, title_h, bw, bh, 19,
                 glass=True, fill=theme_fill)
    draw = ImageDraw.Draw(base)
    draw.text((x0, y0 - 16), f"{name} before (opaque band)",
              font=font(12), fill=(255, 220, 220, 255))
    draw.text((x0, y0 + fh // 2 + 12 - 16), f"{name} after (full glass)",
              font=font(12), fill=(200, 255, 200, 255))
    return base.convert("RGB")


def render_476():
    """#476: mixed-size chooser cards before, one fixed 128 px grid after."""
    width, height = SCENE_W, SCENE_H
    base = Image.fromarray(np.clip(load_wallpaper(width, height), 0, 255)
                           .astype(np.uint8), "RGB").convert("RGBA")
    draw = ImageDraw.Draw(base)
    # Before: ragged mixed sizes.
    sizes = [250, 110, 250, 110, 170, 110]
    x = 40
    for i, s in enumerate(sizes):
        y = 60 + (i % 2) * 40
        draw.rectangle([x, y, x + s, y + s], fill=(0x30, 0x30, 0x38, 235),
                       outline=(0x60, 0x60, 0x70, 255), width=2)
        draw.text((x + 6, y + s - 18), f"{s}px", font=font(11),
                  fill=(230, 230, 230, 255))
        x += s + 14
    draw.text((40, 30), "#476 before: mixed tile sizes, ragged rows",
              font=font(14), fill=(255, 220, 220, 255))
    # After: a compact uniform 128 px grid, 6 visible.
    tile, gap = 128, 12
    gx, gy = 40, 320
    for i in range(6):
        col, row = i % 3, i // 3
        tx = gx + col * (tile + gap)
        ty = gy + row * (tile + gap + 18)
        draw.rectangle([tx, ty, tx + tile, ty + tile],
                       fill=(0x30, 0x30, 0x38, 235),
                       outline=(0x70, 0x90, 0xc0, 255), width=2)
        draw.text((tx + 6, ty + tile + 2), "theme", font=font(11),
                  fill=(230, 230, 230, 255))
    draw.text((40, gy - 22), "#476 after: uniform 128 px grid, 6 visible",
              font=font(14), fill=(200, 255, 200, 255))
    return base.convert("RGB")


def render_panel(name, scene_w, gap_px, clock_centre, label):
    """#472/#473: a bottom panel with the applets flush or gapped, and the
    clock parked at the end or centred. scene_w is the panel width so the
    #473 centring proof is drawn at the real 1920/3840 widths."""
    width, height = scene_w, SCENE_H
    base = Image.fromarray(np.clip(load_wallpaper(width, height), 0, 255)
                           .astype(np.uint8), "RGB").convert("RGBA")
    draw = ImageDraw.Draw(base)
    bar_h = PANEL_H
    top = height - bar_h
    draw.rectangle([0, top, width, height - 1], fill=(0x16, 0x16, 0x16, 235))
    button_h = bar_h - 8
    by = top + 4
    # Left applets.
    x = 8
    for _ in range(2):
        draw.rounded_rectangle([x, by, x + 34, by + button_h], radius=4,
                               fill=(255, 255, 255, 40),
                               outline=(255, 255, 255, 90))
        x += 42
    # Right cluster: tray, volume, clock, show-desktop with the given gap.
    right = width - 8
    for wdt in (34, 34, 60, 34):
        right -= wdt + gap_px
        draw.rounded_rectangle([right, by, right + wdt, by + button_h],
                               radius=4, fill=(255, 255, 255, 40),
                               outline=(255, 255, 255, 90))
    # Clock label.
    text = "16:50"
    tw = draw.textlength(text, font=font(12))
    if clock_centre:
        cx = (width - tw) // 2
    else:
        cx = width - tw - 14 - 3 * (34 + gap_px) - 60
    draw.text((cx, top + (bar_h - 12) // 2), text, font=font(12),
              fill=(255, 255, 255, 235))
    draw.text((8, top - 18), f"#{name} {label}: gap={gap_px}px, "
              f"clock={'centred' if clock_centre else 'at end'}",
              font=font(12), fill=(255, 220, 220, 255))
    return base.convert("RGB")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=OUT_DIR)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)

    jobs = []
    for scale in (1, 2):
        jobs.append((f"478-{scale}x", render_478(scale)))
    jobs.append(("477", render_glass(WM_BG, BAND, "477 Spaced-Clear")))
    jobs.append(("474", render_glass(WIN7_BG, WIN7_GLASS, "474 Win7-Light")))
    jobs.append(("476", render_476()))
    jobs.append(("472-before", render_panel("472", SCENE_W, gap_px=10,
                                            clock_centre=False,
                                            label="tray gap")))
    jobs.append(("472-after", render_panel("472", SCENE_W, gap_px=0,
                                           clock_centre=False,
                                           label="tray flush")))
    jobs.append(("473-1920", render_panel("473", 1920, gap_px=0,
                                          clock_centre=True,
                                          label="1920 centred")))
    jobs.append(("473-3840", render_panel("473", 3840, gap_px=0,
                                          clock_centre=True,
                                          label="3840 centred")))

    for name, image in jobs:
        path = args.out / f"{name}.png"
        image.save(path, "PNG")
        print(f"wrote {path} ({image.width}x{image.height})")


if __name__ == "__main__":
    main()