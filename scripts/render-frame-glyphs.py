#!/usr/bin/env python3
"""Draw the window buttons of the default Spaced theme, crisp at 1x and 2x (#499).

Neutral glass at rest, a lit disc under the pointer, red only for Close. The 2x
set goes to hidpi-2x/Spaced-Clear, which spaced-window-frame-scale prefers over
the artwork the other themes share.

Usage: scripts/render-frame-glyphs.py
"""
import math
from pathlib import Path

import cairo

SHARE = Path(__file__).resolve().parents[1] / "overlays/usr/share"
OUT = {1: SHARE / "themes/Spaced-Clear/metacity-1",
       2: SHARE / "spaced-themes/hidpi-2x/Spaced-Clear"}
SIZE = 24

# state: (disc grey, disc alpha, glyph grey, glyph alpha)
STATES = {
    "focused_normal": (1.0, 0.10, 0.96, 1.0),
    "focused_prelight": (1.0, 0.34, 1.0, 1.0),
    "focused_pressed": (1.0, 0.18, 0.80, 1.0),
    "unfocused": (1.0, 0.0, 0.72, 1.0),
}
CLOSE_DISC = {"focused_prelight": (0.91, 0.25, 0.28), "focused_pressed": (0.70, 0.16, 0.19)}


def polyline(ctx, *points):
    ctx.move_to(*points[0])
    for point in points[1:]:
        ctx.line_to(*point)


def rounded(ctx, x, y, w, h, r):
    ctx.new_sub_path()
    for cx, cy, start in ((x + w - r, y + r, -90), (x + w - r, y + h - r, 0),
                          (x + r, y + h - r, 90), (x + r, y + r, 180)):
        ctx.arc(cx, cy, r, math.radians(start), math.radians(start + 90))
    ctx.close_path()


def shape(ctx, name):
    """The glyph outline around the centre of a SIZE square."""
    c = SIZE / 2
    if name == "close":
        polyline(ctx, (c - 3.75, c - 3.75), (c + 3.75, c + 3.75))
        polyline(ctx, (c + 3.75, c - 3.75), (c - 3.75, c + 3.75))
    elif name == "minimize":
        polyline(ctx, (c - 4, c + 3), (c + 4, c + 3))
    elif name == "maximize":
        rounded(ctx, c - 4, c - 4, 8, 8, 1.5)
    elif name == "unmaximize":
        rounded(ctx, c - 4.5, c - 2, 6.5, 6.5, 1.25)
        polyline(ctx, (c - 1.5, c - 4.5), (c + 3.25, c - 4.5))
        ctx.arc(c + 3.25, c - 3.25, 1.25, math.radians(-90), 0)
        ctx.line_to(c + 4.5, c + 1.5)
    elif name == "shade":
        polyline(ctx, (c - 4, c + 2), (c, c - 2), (c + 4, c + 2))
    elif name == "unshade":
        polyline(ctx, (c - 4, c - 2), (c, c + 2), (c + 4, c - 2))


def draw(name, state, scale):
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, SIZE * scale, SIZE * scale)
    ctx = cairo.Context(surface)
    ctx.scale(scale, scale)
    grey, alpha, glyph, glyph_alpha = STATES[state]
    disc = (grey,) * 3
    if name == "close" and state in CLOSE_DISC:
        disc, alpha, glyph = CLOSE_DISC[state], 1.0, 1.0
    if alpha:
        ctx.arc(SIZE / 2, SIZE / 2, SIZE / 2 - 1, 0, 2 * math.pi)
        ctx.set_source_rgba(*disc, alpha)
        ctx.fill()
    ctx.set_line_width(1.5)
    ctx.set_line_cap(cairo.LINE_CAP_ROUND)
    ctx.set_line_join(cairo.LINE_JOIN_ROUND)
    ctx.set_source_rgba(glyph, glyph, glyph, glyph_alpha)
    shape(ctx, name)
    ctx.stroke()
    return surface


def main():
    for scale, folder in OUT.items():
        folder.mkdir(parents=True, exist_ok=True)
        for name in ("close", "maximize", "minimize", "shade", "unmaximize", "unshade"):
            for state in STATES:
                draw(name, state, scale).write_to_png(str(folder / f"{name}_{state}.png"))


if __name__ == "__main__":
    main()
