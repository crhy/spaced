#!/usr/bin/env python3
"""Composite a Spaced Clear panel and window-frame sample over the Roman
Carina Nebula wallpaper so the Aero glass can be compared before and after
(issue 466).  This is a schematic proof, not a live GTK/Metacity render: it
paints the panel bar and a window frame with the theme's own colours and the
decoration opacities spaced-theme-opacity applies, then blends them over the
wallpaper in sRGB the way MATE/Compiz do on an X display with no colour
management.

  before  origin/main: a flat frosted panel (no gloss) and a 0.45 frame with
          no top highlight - the washed-out grey rhY saw on the 610M.
  after   this task:    the Win7 gloss vocabulary on the panel (top highlight
          band, diagonal reflection streak, bright inner edge, dark outer edge)
          and a 0.64 frame carrying the Aero glass highlight (band over the
          top third of the titlebar, reflection streak, bright top edge,
          light inner border over the dark outer edge), so both read as
          glass with Compiz blur off.

Usage: scripts/render-theme-proof.py [--scale 1 2] [--out DIR]
"""

import argparse
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
WALLPAPER = ROOT / "overlays/usr/share/backgrounds/spaced/roman-carina-nebula.jpg"
OUT_DIR = ROOT / "docs" / "themes" / "spaced-clear-glass"

# The desktop scene each proof is drawn into, at 1x.  2x doubles every pixel
# (panel 30 -> 60 px) the way a HiDPI screen would.
SCENE_W, SCENE_H = 1280, 720
PANEL_H = 30

# Theme colours, read from the shipped files so the proof tracks the theme.
PANEL_RGB = (0x16, 0x16, 0x16)          # themes.json panel_color
WM_BG = (0x2a, 0x2a, 0x2a)              # gtk.css wm_bg (frame/titlebar fill)
TITLE_FG = (0xde, 0xde, 0xde)           # gtk.css wm_title_focused
HIGHLIGHT = (0xc0, 0xc0, 0xc0)          # the metacity bright top edge line
BAND = (0x6a, 0x6a, 0x6a)               # metacity glass band: wm_bg + 30% white
STREAK = (0x7c, 0x7c, 0x7c)             # the diagonal reflection streak
INNER = (0x54, 0x54, 0x54)              # the light 1 px inner border edge
BORDER = (0x1d, 0x1d, 0x1d)             # shade of wm_bg, the outer dark edge

# The two variants: panel gloss + frame opacity + frame top highlight.
VARIANTS = {
    "before": {"panel_alpha": 0.50, "gloss": False,
               "frame_opacity": 0.45, "frame_highlight": False},
    "after": {"panel_alpha": 0.56, "gloss": True,
              "frame_opacity": 0.64, "frame_highlight": True},
}


def load_wallpaper(width, height):
    """The Carina wallpaper scaled to the scene, as a float RGB array."""
    with Image.open(WALLPAPER) as picture:
        scaled = picture.convert("RGB").resize((width, height), Image.LANCZOS)
    return np.asarray(scaled, dtype=np.float32)


def panel_overlay(width, height, variant):
    """The 30 px bottom panel bar as an RGBA overlay: base tint, then the Win7
    gloss vocabulary when the variant has it."""
    bar_h = PANEL_H * (2 if variant["scale"] == 2 else 1)
    top = height - bar_h
    alpha = variant["panel_alpha"]

    overlay = np.zeros((height, width, 4), dtype=np.float32)
    rows = np.arange(bar_h, dtype=np.float32) / max(bar_h - 1, 1)

    # Base tint across the bar (alpha stored 0-255 for the uint8 image).
    overlay[top:height, :, :3] = PANEL_RGB
    overlay[top:height, :, 3] = alpha * 255

    if variant["gloss"]:
        region = overlay[top:height]                 # (bar_h, width, 4)
        rows_2d = rows[:, None]                      # (bar_h, 1)
        cols_2d = (np.arange(width, dtype=np.float32)
                   / max(width - 1, 1))[None, :]     # (1, width)
        # Vertical Aero tone: a light top highlight band fading to a dark
        # bottom, strongest in the top couple of rows.
        lift = np.exp(-(rows_2d / 0.18) ** 2)        # (bar_h, 1)
        shade = 0.30 * (1.0 - rows_2d)               # (bar_h, 1)
        tone = np.clip(0.55 * lift + shade, 0.0, 1.0)
        # Diagonal reflection streak sweeping across the bar.
        streak_axis = cols_2d + 0.35 * rows_2d       # (bar_h, width)
        streak = np.exp(-((streak_axis - 0.5) / 0.10) ** 2) * 0.35
        add = np.clip(tone + streak, 0.0, 1.0)[..., None]   # (bar_h, width, 1)
        # Blend the sheen toward white over the base tint.
        white = np.asarray((255, 255, 255), dtype=np.float32)
        base = np.asarray(PANEL_RGB, dtype=np.float32)
        region[:, :, :3] = add * white * 0.5 + (1.0 - add) * base
        # Bright 1 px inner (top) edge and dark outer (bottom) edge.
        region[0, :, :3] = HIGHLIGHT
        region[0, :, 3] = 0.85 * 255
        region[-1, :, :3] = (0, 0, 0)
        region[-1, :, 3] = 0.60 * 255

    return Image.fromarray(np.clip(overlay, 0, 255).astype(np.uint8), "RGBA")


def frame_overlay(width, height, variant):
    """A window frame sample (titlebar, border, title, buttons) as an RGBA
    overlay, composited at the decoration opacity."""
    scale = 2 if variant["scale"] == 2 else 1
    frame_w, frame_h = 460 * scale, 260 * scale
    x0 = (width - frame_w) // 2
    y0 = int(height * 0.30)
    title_h = 34 * scale

    overlay = np.zeros((height, width, 4), dtype=np.float32)
    opacity = variant["frame_opacity"]

    # Whole decoration (titlebar + borders) at the frame opacity.
    overlay[y0:y0 + frame_h, x0:x0 + frame_w, :3] = WM_BG
    overlay[y0:y0 + frame_h, x0:x0 + frame_w, 3] = opacity * 255

    # The metacity glass highlight band (titlebar_glass_highlight) over the
    # top third of the titlebar, at the frame opacity.  Painted into the
    # overlay array so it replaces the base fill instead of stacking alpha.
    if variant["frame_highlight"]:
        overlay[y0:y0 + title_h // 3, x0:x0 + frame_w, :3] = BAND

    img = Image.fromarray(np.clip(overlay, 0, 255).astype(np.uint8), "RGBA")
    draw = ImageDraw.Draw(img)

    # Titlebar gloss: the reflection streak across the band, then the bright
    # 1 px top edge (the metacity top line, drawn opaque as before).
    if variant["frame_highlight"]:
        band_h = title_h // 3
        for frac in (0.2, 1 / 3):
            sx = x0 + int(frame_w * frac)
            draw.line([(sx, y0), (sx + band_h, y0 + band_h - 1)],
                      fill=STREAK + (int(opacity * 255),), width=max(1, scale))
        draw.line([(x0 + 5 * scale, y0), (x0 + frame_w - 6 * scale, y0)],
                  fill=HIGHLIGHT + (255,), width=max(1, scale))

    # Outer dark edge (the frame border).
    draw.rectangle([x0, y0, x0 + frame_w - 1, y0 + frame_h - 1],
                   outline=BORDER + (255,), width=max(1, scale))

    # Light 1 px inner border just inside the dark outer edge (the metacity
    # Aero glass edge), at the frame opacity.
    if variant["frame_highlight"]:
        draw.rectangle([x0 + scale, y0 + scale,
                        x0 + frame_w - 1 - scale, y0 + frame_h - 1 - scale],
                       outline=INNER + (int(opacity * 255),),
                       width=max(1, scale))

    # Title text.
    title = "Spaced Clear - glass proof"
    try:
        font = ImageFont.truetype(
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 13 * scale)
    except OSError:
        font = ImageFont.load_default()
    draw.text((x0 + 12 * scale, y0 + (title_h - 13 * scale) // 2), title,
              font=font, fill=TITLE_FG + (255,))

    # Window control buttons (close/min/max) on the right of the titlebar.
    button = 12 * scale
    by = y0 + (title_h - button) // 2
    for offset, colour in ((0, (0xc0, 0x50, 0x50)),
                           (1, (0xc0, 0xc0, 0xc0)),
                           (2, (0x60, 0xa0, 0x60))):
        bx = x0 + frame_w - (3 - offset) * (button + 6 * scale) - button
        draw.rounded_rectangle([bx, by, bx + button, by + button],
                               radius=3 * scale, fill=colour + (230,))

    # A hint of the client area below the titlebar, still translucent.
    draw.rectangle([x0 + 5 * scale, y0 + title_h, x0 + frame_w - 6 * scale,
                    y0 + frame_h - 6 * scale],
                   fill=(0x1a, 0x1a, 0x1a, int(opacity * 255 * 0.55)))
    return img


def panel_applets(canvas, width, height, variant):
    """A few panel applet buttons and a clock so the bar reads as a panel."""
    scale = 2 if variant["scale"] == 2 else 1
    bar_h = PANEL_H * scale
    top = height - bar_h
    draw = ImageDraw.Draw(canvas)
    button_h = bar_h - 8 * scale
    by = top + 4 * scale
    # Left: menu + a couple of applet buttons.
    x = 8 * scale
    for _ in range(3):
        draw.rounded_rectangle([x, by, x + 34 * scale, by + button_h],
                               radius=4 * scale,
                               fill=(255, 255, 255, 40),
                               outline=(255, 255, 255, 90), width=1)
        x += 42 * scale
    # Right: a clock label.
    try:
        font = ImageFont.truetype(
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 12 * scale)
    except OSError:
        font = ImageFont.load_default()
    label = "16:50"
    tw = draw.textlength(label, font=font)
    draw.text((width - tw - 14 * scale, top + (bar_h - 12 * scale) // 2),
              label, font=font, fill=(255, 255, 255, 235))


def render(variant_name, scale):
    variant = dict(VARIANTS[variant_name])
    variant["scale"] = scale
    width, height = SCENE_W * scale, SCENE_H * scale

    scene = load_wallpaper(width, height)
    base = Image.fromarray(np.clip(scene, 0, 255).astype(np.uint8), "RGB")

    # Frame first, then the panel on top (the panel is the frontmost surface).
    frame = frame_overlay(width, height, variant)
    base = Image.alpha_composite(base.convert("RGBA"), frame).convert("RGB")

    panel = panel_overlay(width, height, variant)
    base = Image.alpha_composite(base.convert("RGBA"), panel).convert("RGBA")
    panel_applets(base, width, height, variant)

    return base.convert("RGB")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--scale", type=int, nargs="*", default=[1, 2],
                        help="render scales (1 and 2 by default)")
    parser.add_argument("--out", type=Path, default=OUT_DIR)
    args = parser.parse_args()

    args.out.mkdir(parents=True, exist_ok=True)
    for variant_name in VARIANTS:
        for scale in args.scale:
            image = render(variant_name, scale)
            path = args.out / f"spaced-clear-{variant_name}-{scale}x.png"
            image.save(path, "PNG")
            print(f"wrote {path} ({image.width}x{image.height})")


if __name__ == "__main__":
    main()