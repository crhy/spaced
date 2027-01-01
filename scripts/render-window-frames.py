#!/usr/bin/env python3
"""Write every Spaced theme's window frame from one template (#499, #502).

scripts/window-frame.xml.in holds the drawing and the geometry all themes share:
36x28 px buttons, Close in the corner of a maximized window, corners that line
up on a HiDPI screen. FRAMES below says what makes each theme itself: colours,
corners and the style of its buttons. The buttons are drawn as vectors at 1x and
2x; spaced-window-frame-scale picks the 2x set on a HiDPI desktop.

See docs/dev/THEME-POLISH.md, and look at the result with render-desktop-live.sh.

Usage: scripts/render-window-frames.py [THEME...]      (default: all)
"""
import math
import re
import sys
from pathlib import Path

import cairo

ROOT = Path(__file__).resolve().parents[1]
SHARE = ROOT / "overlays/usr/share"
TEMPLATE = ROOT / "scripts/window-frame.xml.in"
BUTTONS = ("close", "maximize", "minimize", "shade", "unmaximize", "unshade")
STATES = ("focused_normal", "focused_prelight", "focused_pressed", "unfocused")

# bar: titlebar colours from top to bottom (one colour is a flat bar), active and
# inactive. rim: the bright line along the top, darker at the ends.
# buttons: (style, colours...), see the draw_* functions.
FRAMES = {
    "Spaced-Clear": dict(
        text="Spaced clear glass window frame", radius=8, side=5,
        bar=["#232323"], bar2=["#232323"], rim=("#6e6e6e", "#e8e8e8"), rim2=("#454545", "#6a6a6a"),
        outer=("#0b0b0b", "#141414"), inner=("#6e6e6e", "#454545"),
        title=("#f4f4f4", "#d0d0d0"), shadow=("#000000", "#000000"),
        buttons=("disc", "#ffffff", "#e84047")),
    "Spaced-Based": dict(
        text="Based Spaced crimson window frame", radius=6, side=1,
        bar=["#261419", "#151213"], bar2=["#171415"], rim=("#ce1b37", "#720b1c"), rim2=("#39262a", "#2d2123"),
        outer=("#730d17", "#151213"), title=("#fff4f4", "#b0a0a3"), shadow=("#100708", "#161213"),
        buttons=("disc", "#fff4f4", "#df1934")),
    "Spaced-Linux-Dark": dict(
        text="Spaced dark window frame", radius=8, side=1,
        bar=["#2f2f2f"], bar2=["#2f2f2f"], rim=("#454545", "#8a8a8a"), rim2=("#3c3c3c", "#4c4c4c"),
        outer=("#0f0f0f", "#181818"), title=("#f0f0f0", "#8f8f8f"), shadow=("#161616", "#222222"),
        buttons=("disc", "#ffffff", "#e84047")),
    "Spaced-Dark": dict(
        text="Spaced dark window frame", radius=8, side=1,
        bar=["#383838"], bar2=["#383838"], rim=("#4c4c4c", "#909090"), rim2=("#444444", "#545454"),
        outer=("#121212", "#1c1c1c"), title=("#f0f0f0", "#989898"), shadow=("#1c1c1c", "#2a2a2a"),
        buttons=("disc", "#ffffff", "#e84047")),
    "Spaced-Linux-Light": dict(
        text="Spaced light window frame", radius=8, side=1,
        bar=["#f3f3f3"], bar2=["#f3f3f3"], rim=("#fafafa", "#ffffff"), rim2=("#f8f8f8", "#f8f8f8"),
        outer=("#8e8e8e", "#b4b4b4"), title=("#1f1f1f", "#7c7c7c"),
        buttons=("disc", "#101010", "#d9363e")),
    "Spaced-MacOS": dict(
        text="Spaced macOS-inspired window frame", radius=10, side=1, align="center",
        bar=["#f5f5f7"], bar2=["#f5f5f7"], rim=("#ffffff", "#ffffff"), rim2=("#fafafb", "#fafafb"),
        outer=("#9d9da3", "#c4c4c9"), title=("#1d1d1f", "#8a8a8f"),
        buttons=("lights",)),
    "Spaced-Win311": dict(
        text="Spaced Windows 3.11-inspired window frame", radius=0, side=4, align="center",
        bar=["#000080"], bar2=["#808080"], outer=("#000000", "#000000"), inner=("#ffffff", "#dfdfdf"),
        frame=("#c0c0c0", "#c0c0c0"), title=("#ffffff", "#e6e6e6"),
        buttons=("bevel", "#c0c0c0", "#000000")),
    "Spaced-WinXP": dict(
        text="Spaced Windows XP-inspired window frame", radius=8, side=4, align="left",
        bar=["#3f8cf3", "#1261e4", "#0a56dd", "#0c5ce6", "#1668f2", "#0a4fcf"],
        bar2=["#8faee6", "#6f90d2", "#6586ca", "#6a8bce", "#7495d6", "#5f80c2"],
        outer=("#0b3aa0", "#4a66a8"), inner=("#3b7be8", "#8ba6dd"), frame=("#0c55dc", "#6586ca"),
        title=("#ffffff", "#e9effb"), shadow=("#0a2a7a", "#4f6cae"),
        buttons=("luna",)),
    "Spaced-Win7": dict(
        text="Spaced Windows 7-inspired glass window frame", radius=6, side=5, align="left",
        bar=["#a9d8f0"], bar2=["#c4e2f2"], rim=("#d6eefa", "#ffffff"), rim2=("#dcf0f9", "#f4fbff"),
        outer=("#2f5f7c", "#6f95aa"), inner=("#e4f5fd", "#e4f3fa"),
        title=("#0c1e2b", "#37505f"),
        buttons=("aero", "#ffffff", "#17384c")),
    "Spaced-Win7Aero-Dark": dict(
        text="Spaced dark glass window frame", radius=6, side=5, align="left",
        bar=["#21425a"], bar2=["#2a4254"], rim=("#5f8dab", "#c4e3f6"), rim2=("#4d6b80", "#7d9cb0"),
        outer=("#060d13", "#141f28"), inner=("#5f8dab", "#48637a"),
        title=("#ffffff", "#c3d0da"), shadow=("#06121b", "#14222d"),
        buttons=("aero", "#a9d8f5", "#ffffff")),
    "Spaced-Ubuntu": dict(
        text="Spaced Ubuntu-inspired window frame", radius=9, side=1, align="center",
        bar=["#242424"], bar2=["#2c2c2c"], rim=("#343434", "#4a4a4a"), rim2=("#343434", "#3a3a3a"),
        outer=("#101010", "#181818"), title=("#ffffff", "#a8a8a8"),
        # As in Yaru, Close is a grey disc like the others, also under the pointer.
        buttons=("disc", "#ffffff", "#6e6e6e")),
    "Spaced-Mint": dict(
        text="Spaced Mint-inspired window frame", radius=8, side=1, align="center",
        bar=["#2b2b2b"], bar2=["#2b2b2b"], rim=("#3f3f3f", "#5a5a5a"), rim2=("#383838", "#383838"),
        outer=("#101010", "#181818"), title=("#dedede", "#878787"),
        buttons=("disc", "#ffffff", "#86a650", True)),
    "Spaced-Win11-Light": dict(
        text="Spaced Windows 11-inspired light window frame", radius=8, side=1, align="left",
        bar=["#f3f3f3"], bar2=["#f3f3f3"], outer=("#8a8a8a", "#b8b8b8"), title=("#1a1a1a", "#8a8a8a"),
        buttons=("flat", "#1a1a1a", "#c42b1c")),
    "Spaced-Win11-Dark": dict(
        text="Spaced Windows 11-inspired dark window frame", radius=8, side=1, align="left",
        bar=["#17243b"], bar2=["#17243b"], outer=("#3d5273", "#2a3a55"), title=("#f3f3f3", "#8d9ab0"),
        buttons=("flat", "#f3f3f3", "#c42b1c")),
    "Spaced-Geoworks": dict(
        text="Spaced GeoWorks-inspired window frame", radius=0, side=4, align="center",
        bar=["#004040"], bar2=["#6f7f7a"], outer=("#000000", "#2c3434"), inner=("#f4f4e8", "#e4e4d8"),
        frame=("#d6d6c6", "#d6d6c6"), title=("#ffffff", "#e6eae4"),
        buttons=("bevel", "#d6d6c6", "#002c2c")),
    "Spaced-Android": dict(
        text="Spaced Android-inspired window frame", radius=8, side=1, align="left",
        bar=["#263238"], bar2=["#263238"], rim=("#37474f", "#546e7a"), rim2=("#2f3d44", "#2f3d44"),
        outer=("#0f1518", "#182024"), title=("#ffffff", "#8fa3ad"),
        buttons=("disc", "#80cbc4", "#ef5350")),
    "Spaced-Hyprland": dict(
        text="Spaced Hyprland-inspired glass window frame", radius=10, side=5, align="center",
        bar=["#1c1428"], bar2=["#1c1428"], rim=("#8a5cc7", "#cdb0f5"), rim2=("#3c2b57", "#56407a"),
        outer=("#0a0612", "#0f0a18"), inner=("#8a5cc7", "#43305f"),
        title=("#ffffff", "#cfc3de"), shadow=("#0a0612", "#0a0612"),
        buttons=("disc", "#c9a8f5", "#e0457b")),
}
FRAMES["Spaced-HyprSpaced"] = dict(FRAMES["Spaced-Hyprland"], text="Spaced violet glass window frame")


def rgba(value, alpha=1.0):
    return tuple(int(value[i:i + 2], 16) / 255 for i in (1, 3, 5)) + (alpha,)


def mix(first, second, amount):
    a, b = rgba(first), rgba(second)
    return "#" + "".join(f"{round(255 * (x + (y - x) * amount)):02x}" for x, y in zip(a[:3], b[:3]))


# --- drawing the buttons ---------------------------------------------------

def rounded(ctx, x, y, w, h, r):
    ctx.new_sub_path()
    for cx, cy, start in ((x + w - r, y + r, -90), (x + w - r, y + h - r, 0),
                          (x + r, y + h - r, 90), (x + r, y + r, 180)):
        ctx.arc(cx, cy, r, math.radians(start), math.radians(start + 90))
    ctx.close_path()


def fill(ctx, *color):
    ctx.set_source_rgba(*color)
    ctx.fill()


def polyline(ctx, *points):
    ctx.move_to(*points[0])
    for point in points[1:]:
        ctx.line_to(*point)


def glyph(ctx, name, cx, cy, color, size=4.0, width=1.5, corner=1.5, cap=cairo.LINE_CAP_ROUND):
    """The mark of a button as a line drawing around (cx, cy)."""
    ctx.save()
    ctx.set_line_width(width)
    ctx.set_line_cap(cap)
    ctx.set_line_join(cairo.LINE_JOIN_ROUND if cap == cairo.LINE_CAP_ROUND else cairo.LINE_JOIN_MITER)
    ctx.set_source_rgba(*color)
    s = size
    if name == "close":
        d = s - 0.25
        polyline(ctx, (cx - d, cy - d), (cx + d, cy + d))
        polyline(ctx, (cx + d, cy - d), (cx - d, cy + d))
    elif name == "minimize":
        polyline(ctx, (cx - s, cy + s - 1), (cx + s, cy + s - 1))
    elif name == "maximize":
        rounded(ctx, cx - s, cy - s, 2 * s, 2 * s, corner)
    elif name == "unmaximize":
        e = s + 0.5
        rounded(ctx, cx - e, cy - e + 2.5, 2 * e - 2.5, 2 * e - 2.5, corner * 0.8)
        polyline(ctx, (cx - e + 3, cy - e), (cx + e - corner, cy - e))
        ctx.arc(cx + e - corner, cy - e + corner, corner, math.radians(-90), 0)
        ctx.line_to(cx + e, cy + e - 3)
    elif name == "shade":
        polyline(ctx, (cx - s, cy + s / 2), (cx, cy - s / 2), (cx + s, cy + s / 2))
    elif name == "unshade":
        polyline(ctx, (cx - s, cy - s / 2), (cx, cy + s / 2), (cx + s, cy - s / 2))
    ctx.stroke()
    ctx.restore()


def draw_disc(ctx, name, state, color, close, solid_close=False):
    """A faint disc at rest, lit under the pointer; Close in its own colour."""
    alpha = {"focused_normal": 0.10, "focused_prelight": 0.34, "focused_pressed": 0.18, "unfocused": 0.0}[state]
    ink = rgba(color, 0.72 if state == "unfocused" else 1.0)
    if name == "close" and (state in ("focused_prelight", "focused_pressed")
                            or solid_close and state == "focused_normal"):
        shade = {"focused_normal": close, "focused_prelight": mix(close, "#ffffff", 0.12 if solid_close else 0),
                 "focused_pressed": mix(close, "#000000", 0.25)}[state]
        ctx.arc(12, 12, 11, 0, 2 * math.pi)
        fill(ctx, *rgba(shade))
        ink = rgba("#ffffff")
    elif alpha:
        ctx.arc(12, 12, 11, 0, 2 * math.pi)
        fill(ctx, *rgba(color, alpha))
    glyph(ctx, name, 12, 12, ink)


def draw_lights(ctx, name, state):
    """Coloured discs; their marks appear under the pointer."""
    color = {"close": "#ff5f57", "minimize": "#febc2e", "maximize": "#28c840", "unmaximize": "#28c840"}.get(name, "#b8b8bd")
    if state == "unfocused":
        color = "#d1d1d6"
    elif state == "focused_pressed":
        color = mix(color, "#000000", 0.18)
    ctx.arc(12, 12, 7.5, 0, 2 * math.pi)
    fill(ctx, *rgba(mix(color, "#000000", 0.16)))
    ctx.arc(12, 12, 6.9, 0, 2 * math.pi)
    fill(ctx, *rgba(color))
    if state in ("focused_prelight", "focused_pressed"):
        ink = rgba(mix(color, "#000000", 0.62))
        if name == "minimize":
            polyline(ctx, (8.8, 12), (15.2, 12))
            ctx.set_line_width(1.5)
            ctx.set_line_cap(cairo.LINE_CAP_ROUND)
            ctx.set_source_rgba(*ink)
            ctx.stroke()
        else:
            glyph(ctx, name, 12, 12, ink, size=2.7, width=1.4, corner=0.6)


def draw_bevel(ctx, name, state, face, ink):
    """A raised grey button; pressed, the light comes from the other side."""
    w, h = 24, 21
    pressed = state == "focused_pressed"
    light, dark = "#ffffff", mix(face, "#000000", 0.45)
    if pressed:
        light, dark = dark, light
    ctx.rectangle(0, 0, w, h)
    fill(ctx, *rgba("#000000"))
    ctx.rectangle(1, 1, w - 2, h - 2)
    fill(ctx, *rgba(dark))
    ctx.rectangle(1, 1, w - 3, h - 3)
    fill(ctx, *rgba(light))
    ctx.rectangle(2, 2, w - 4, h - 4)
    fill(ctx, *rgba(mix(face, "#ffffff", 0.35) if state == "focused_prelight" else face))
    cx, cy = w / 2 + pressed, h / 2 + pressed
    color = rgba(ink if state != "unfocused" else mix(ink, face, 0.45))
    triangle = {"minimize": ((-5, -2.5), (5, -2.5), (0, 3)), "maximize": ((-5, 2.5), (5, 2.5), (0, -3))}.get(name)
    if name == "unmaximize":
        for sign in (-1, 1):
            polyline(ctx, (cx - 4, cy + sign * 1.5), (cx + 4, cy + sign * 1.5), (cx, cy + sign * 6))
            ctx.close_path()
            fill(ctx, *color)
    elif triangle:
        polyline(ctx, *((cx + x, cy + y) for x, y in triangle))
        ctx.close_path()
        fill(ctx, *color)
    else:
        glyph(ctx, name, cx, cy, color, size=4, width=2, cap=cairo.LINE_CAP_BUTT)


def draw_luna(ctx, name, state):
    """Glossy rounded squares with a white line around them, Close in red."""
    base = "#e0502b" if name == "close" else "#2f6fe4"
    if state == "unfocused":
        base = "#b98a92" if name == "close" else "#8aa7e2"
    base = {"focused_prelight": mix(base, "#ffffff", 0.22), "focused_pressed": mix(base, "#000000", 0.25)}.get(state, base)
    rounded(ctx, 0.5, 0.5, 23, 23, 4)
    fill(ctx, *rgba("#ffffff", 0.95 if state != "unfocused" else 0.7))
    gloss = cairo.LinearGradient(0, 1, 0, 23)
    gloss.add_color_stop_rgba(0, *rgba(mix(base, "#ffffff", 0.45)))
    gloss.add_color_stop_rgba(0.35, *rgba(mix(base, "#ffffff", 0.08)))
    gloss.add_color_stop_rgba(1, *rgba(mix(base, "#000000", 0.12)))
    rounded(ctx, 1.5, 1.5, 21, 21, 3)
    ctx.set_source(gloss)
    ctx.fill()
    glyph(ctx, name, 12, 12, rgba("#ffffff"), size=4.5, width=2.2, corner=0.4, cap=cairo.LINE_CAP_BUTT)


def draw_aero(ctx, name, state, color, ink):
    """Glass plates with a lit upper half, Close in red."""
    w, h = 32, 21
    base, alpha = color, {"focused_normal": 0.22, "focused_prelight": 0.62,
                          "focused_pressed": 0.38, "unfocused": 0.10}[state]
    if name == "close" and state != "unfocused":
        base, alpha = {"focused_normal": ("#c8432f", 0.95), "focused_prelight": ("#ee5a3c", 1.0),
                       "focused_pressed": ("#8f2415", 1.0)}[state]
        ink = "#ffffff"
    rounded(ctx, 0.5, 0.5, w - 1, h - 1, 3.5)
    fill(ctx, *rgba(base, alpha))
    ctx.save()
    rounded(ctx, 0.5, 0.5, w - 1, h - 1, 3.5)
    ctx.clip()
    ctx.rectangle(0, 0, w, h / 2)
    fill(ctx, *rgba("#ffffff", 0.12 if state == "unfocused" else 0.24))
    ctx.restore()
    rounded(ctx, 0.5, 0.5, w - 1, h - 1, 3.5)
    ctx.set_line_width(1)
    ctx.set_source_rgba(*rgba("#0b2130", 0.30 if state == "unfocused" else 0.55))
    ctx.stroke()
    glyph(ctx, name, w / 2, h / 2, rgba(ink, 0.75 if state == "unfocused" else 1.0), size=4, width=1.9, corner=0.8)


def draw_flat(ctx, name, state, ink, close):
    """Thin marks; the whole button lights up under the pointer."""
    alpha = {"focused_prelight": 0.12, "focused_pressed": 0.07}.get(state, 0)
    color = rgba(ink, 0.55 if state == "unfocused" else 1.0)
    if alpha:
        ctx.rectangle(0, 0, 36, 28)
        if name == "close":
            fill(ctx, *rgba(close if state == "focused_prelight" else mix(close, "#ffffff", 0.18)))
            color = rgba("#ffffff")
        else:
            fill(ctx, *rgba(ink, alpha))
    glyph(ctx, name, 18, 14, color, size=4.5, width=1.1, corner=1.2)


STYLES = {"disc": (draw_disc, 24, 24), "lights": (draw_lights, 24, 24), "bevel": (draw_bevel, 24, 21),
          "luna": (draw_luna, 24, 24), "aero": (draw_aero, 32, 21), "flat": (draw_flat, 36, 28)}


def write_buttons(theme, buttons):
    draw, width, height = STYLES[buttons[0]]
    for scale, folder in ((1, SHARE / "themes" / theme / "metacity-1"),
                          (2, SHARE / "spaced-themes/hidpi-2x" / theme)):
        folder.mkdir(parents=True, exist_ok=True)
        for name in BUTTONS:
            for state in STATES:
                surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, width * scale, height * scale)
                ctx = cairo.Context(surface)
                ctx.scale(scale, scale)
                draw(ctx, name, state, *buttons[1:])
                surface.write_to_png(str(folder / f"{name}_{state}.png"))


# --- writing the frame ------------------------------------------------------

def bar(colors, rim):
    area = 'x="0" y="0" width="width" height="height"'
    if len(colors) == 1:
        lines = [f'\t<rectangle color="{colors[0]}" {area} filled="true" />']
    else:
        lines = [f'\t<gradient type="vertical" {area}>', *(f'\t\t<color value="{color}"/>' for color in colors), "\t</gradient>"]
    if rim:
        end, middle = rim
        lines += ['\t<gradient type="horizontal" x="0" y="PxHair" width="width" height="PxHair">',
                  *(f'\t\t<color value="{color}"/>' for color in (end, middle, end)), "\t</gradient>"]
    return "\n".join(lines)


TITLE_X = {"center": "(0 `max` ((frame_x_center - title_width/2) `min` (width - title_width))) + 2", "left": "PxTitle"}
TITLE_X_OLD = {"center": "(0 `max` ((width - title_width) / 2)) + 2", "left": "PxTitle"}


# With the title on the left, the application's own icon goes before it.
WINDOW_ICON = '<icon x="(width - PxIcon) / 2" y="(height - PxIcon) / 2" width="PxIcon" height="PxIcon" />'


def frame_xml(theme):
    # Marco cuts a corner of value r along a circle of radius r + sqrt(r); the
    # outline (PxCorner) follows the same circle.
    look = FRAMES[theme]
    flat, flat2 = look["bar"][-1], look["bar2"][-1]
    outer, inner = look["outer"], look.get("inner", (flat, flat2))
    frame = look.get("frame", (flat, flat2))
    shadow = look.get("shadow", (flat, flat2))
    align = look.get("align", "center")
    square = look["radius"] == 0
    values = {
        "NAME": theme, "DESCRIPTION": look["text"],
        "OUTER": outer[0], "OUTER_UNFOCUSED": outer[1], "INNER": inner[0], "INNER_UNFOCUSED": inner[1],
        "TITLE": look["title"][0], "TITLE_UNFOCUSED": look["title"][1],
        "SHADOW": shadow[0], "SHADOW_UNFOCUSED": shadow[1],
        "CORNER": str(round(look["radius"] + math.sqrt(look["radius"]))), "ROUNDED": "false" if square else str(look["radius"]),
        "SIDE": str(look["side"]), "SIDE_COLOR": frame[0], "SIDE_COLOR_UNFOCUSED": frame[1],
        "BAR": bar(look["bar"], look.get("rim")), "BAR_UNFOCUSED": bar(look["bar2"], look.get("rim2")),
        "MENU_ICON": WINDOW_ICON if align == "left" else "",
        "TITLE_X": TITLE_X[align], "TITLE_X_OLD": TITLE_X_OLD[align],
    }
    text = TEMPLATE.read_text(encoding="utf-8")
    text = re.sub(r"@([A-Z_0-9]+)@", lambda match: values[match.group(1)], text)
    if square:
        for state in ("focused", "unfocused"):
            text = re.sub(rf'(<draw_ops name="rounded_border_{state}">).*?(</draw_ops>)',
                          rf'\1\n\t<include name="border_{state}" />\n\2', text, flags=re.S)
    return text


def main():
    for theme in sys.argv[1:] or FRAMES:
        write_buttons(theme, FRAMES[theme]["buttons"])
        path = SHARE / "themes" / theme / "metacity-1/metacity-theme-3.xml"
        path.write_text(frame_xml(theme), encoding="utf-8")
        print(f"wrote {path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
