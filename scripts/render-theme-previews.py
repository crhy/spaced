#!/usr/bin/env python3
"""Render the Appearance Preferences preview tiles (issue #461).

Every metatheme ships a square preview.png (1x, 128 px) and preview@2x.png
(2x, 256 px) in its theme directory.  The capplet patch
patches/mate-control-center/0003-show-shipped-theme-previews.patch shows them
in the theme chooser instead of the live Marco window mockup, so each card is
a glimpse of the desktop the theme actually delivers: the wallpaper as a
centre crop, the panel colour strip in the panel's real position, the Compiz
skybox gradient at the opposite edge, and one open-folder window drawn in the
theme's own window colours with the folder icon from its icon theme.

This is a schematic composition in the spirit of render-theme-proof.py, not a
live GTK/Metacity render: the panel strip is thicker than it is on screen so
the colour reads at thumbnail size, and the skybox gradient stands in for the
desktop behind the window.  Glass is real glass: a theme that spaced-theme-opacity
makes translucent shows the blurred wallpaper through its panel and window
frame, and through the window too where its applications are frosted, a little
clearer than on screen so it reads at this size.  Everything representational comes from the
theme's real shipped assets; nothing is drawn from scratch.

The tiles are generated from overlays/usr/share/spaced-themes/themes.json so
they can never drift from the registry; tests/test_theme_previews.py checks
the committed tiles against this script's output.  Rendering the folder icons
needs rsvg-convert.

Usage: scripts/render-theme-previews.py [--scale 1 2] [--out DIR]
"""

import argparse
import io
import json
import re
import subprocess
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parents[1]
REGISTRY = ROOT / "overlays/usr/share/spaced-themes/themes.json"
THEME_ROOT = ROOT / "overlays/usr/share/themes"
ICON_ROOT = ROOT / "overlays/usr/share/icons"
BACKGROUND_ROOT = ROOT / "overlays/usr/share/backgrounds/spaced"

OPACITY_TOOL = ROOT / "overlays/usr/local/bin/spaced-theme-opacity"
FRAME_OPACITY = 0.50
APP_OPACITY = 0.58

TILE_SIZE = {1: 128, 2: 256}
COLOR_PATTERN = re.compile(r"@define-color\s+(\w+)\s+(#[0-9a-fA-F]{6})\s*;")


def load_registry():
    return json.loads(REGISTRY.read_text(encoding="utf-8"))["themes"]


def glass_themes(kind):
    """The theme ids spaced-theme-opacity lists as TRANSLUCENT or FROSTED."""
    source = OPACITY_TOOL.read_text(encoding="utf-8")
    ids = re.search(rf"^{kind}_THEME_IDS = frozenset\(\{{(.*?)\}}\)", source, re.M | re.S)
    return set(re.findall(r'"([^"]+)"', ids.group(1)))


def draw_glass_window(canvas, box, title_h, border, colors):
    """A translucent window: frosted backdrop, tinted panes, a lit rim, buttons.
    colors holds the frame, app and border colours, and the two opacities."""
    left, top, edge = box
    fine = 4                      # drawn at 4x and reduced, for smooth corners
    size, radius = edge * fine, border * 6 * fine
    mask = Image.new("L", (size, size), 0)
    shape = ImageDraw.Draw(mask)
    shape.rounded_rectangle([0, 0, size - 1, size - 1], radius, fill=255,
                            corners=(True, True, False, False))
    backdrop = canvas.crop((left, top, left + edge, top + edge)).convert("RGB")
    backdrop = backdrop.filter(ImageFilter.GaussianBlur(border * 2)).resize((size, size))
    tint = Image.new("RGB", (size, size), colors["app"])
    draw = ImageDraw.Draw(tint)
    fade = blend(colors["frame"], (255, 255, 255), 0.22)
    for row in range(title_h * fine):
        draw.line([(0, row), (size, row)],
                  fill=blend(fade, colors["frame"], row / (title_h * fine)))
    alpha = Image.new("L", (size, size), round(255 * colors["app_opacity"]))
    ImageDraw.Draw(alpha).rectangle([0, 0, size, title_h * fine - 1],
                                    fill=round(255 * colors["frame_opacity"]))
    pane = Image.composite(tint, backdrop, alpha)
    draw = ImageDraw.Draw(pane)
    line = border * fine
    draw.rounded_rectangle([0, 0, size - 1, size - 1], radius, outline=colors["border"],
                           width=line, corners=(True, True, False, False))
    draw.line([(radius, line * 3 // 2), (size - radius, line * 3 // 2)],
              fill=blend(fade, (255, 255, 255), 0.45), width=line)
    glyph = blend(colors["frame"], colors["title"], 0.85)
    dot = title_h * fine // 6
    for index in range(3):
        x = size - title_h * fine // 2 - index * dot * 4
        y = title_h * fine // 2 + line // 2
        draw.ellipse([x - dot, y - dot, x + dot, y + dot], fill=glyph)
    canvas.paste(pane.resize((edge, edge), Image.LANCZOS), (left, top),
                 mask.resize((edge, edge), Image.LANCZOS))


def theme_colors(gtk_theme):
    css = (THEME_ROOT / gtk_theme / "gtk-3.0/gtk.css").read_text(encoding="utf-8")
    return dict(COLOR_PATTERN.findall(css))


def parse_color(value):
    value = value.lstrip("#")
    return tuple(int(value[index:index + 2], 16) for index in (0, 2, 4))


def shade(color, factor):
    return tuple(min(255, int(channel * factor)) for channel in color)


def blend(color, other, amount):
    return tuple(int(first + (second - first) * amount)
                 for first, second in zip(color, other))


def load_wallpaper(theme, size):
    """The theme's wallpaper, centre-cropped to a square and scaled to size."""
    path = BACKGROUND_ROOT / Path(theme["wallpaper"]).name
    with Image.open(path) as picture:
        picture = picture.convert("RGB")
        width, height = picture.size
        edge = min(width, height)
        left = (width - edge) // 2
        top = (height - edge) // 2
        return picture.crop((left, top, left + edge, top + edge)) \
                      .resize((size, size), Image.LANCZOS)


def load_folder_icon(theme, size):
    """The theme icon set's real folder icon, rasterised at the given size."""
    icon_theme = theme["gtk_theme"].replace("Spaced-", "Spaced-Icons-", 1)
    svg = ICON_ROOT / icon_theme / "scalable/places/folder.svg"
    result = subprocess.run(
        ["rsvg-convert", "-w", str(size), "-h", str(size), str(svg)],
        check=True, capture_output=True)
    return Image.open(io.BytesIO(result.stdout)).convert("RGBA")


def panel_thickness(theme, size):
    """A readable stand-in for the real panel height at thumbnail scale."""
    raw = round(size * theme.get("panel_size", 30) / 256)
    return max(size // 8, min(size // 4, raw))


def skybox_strip(theme, width, height):
    """The Compiz skybox gradient, skydome top colour to bottom colour."""
    top, bottom = parse_color(theme["skydome"][0]), parse_color(theme["skydome"][1])
    gradient = np.linspace(0.0, 1.0, height, dtype=np.float32)
    array = np.zeros((height, width, 4), dtype=np.uint8)
    for channel in range(3):
        column = top[channel] + (bottom[channel] - top[channel]) * gradient
        array[:, :, channel] = np.round(column).astype(np.uint8)[:, None]
    array[:, :, 3] = 255
    return Image.fromarray(array, "RGBA")


def free_region(position, size, thickness, strip):
    """The wallpaper area left between the panel strip and the skybox strip."""
    if position == "top":
        y0, y1 = thickness, size - strip
    elif position == "bottom":
        y0, y1 = strip, size - thickness
    else:
        y0, y1 = 0, size
    if position == "left":
        x0, x1 = thickness, size - strip
    elif position == "right":
        x0, x1 = strip, size
    else:
        x0, x1 = 0, size
    return x0, y0, x1, y1


def render_tile(theme, scale):
    size = TILE_SIZE[scale]
    colors = theme_colors(theme["gtk_theme"])
    position = theme.get("panel_position", "bottom")

    canvas = load_wallpaper(theme, size).convert("RGBA")
    draw = ImageDraw.Draw(canvas)

    # The panel colour strip in the panel's real position.
    panel_color = parse_color(theme.get("panel_color") or colors["panel_bg_color"])
    thickness = panel_thickness(theme, size)
    bar = {"top": (0, 0, size, thickness), "left": (0, 0, thickness, size),
           "right": (size - thickness, 0, size, size)}.get(
               position, (0, size - thickness, size, size))
    pane = canvas.crop(bar).convert("RGB")
    solid = Image.new("RGB", pane.size, panel_color)
    canvas.paste(Image.blend(pane, solid, theme.get("panel_opacity", 65535) / 65535), bar)

    # The skybox gradient at the edge opposite the panel.
    strip = size // 8
    if position == "top":
        sky = skybox_strip(theme, size, strip)
        canvas.paste(sky, (0, size - strip))
    elif position == "left":
        sky = skybox_strip(theme, strip, size)
        canvas.paste(sky, (size - strip, 0))
    elif position == "right":
        sky = skybox_strip(theme, strip, size)
        canvas.paste(sky, (0, 0))
    else:
        sky = skybox_strip(theme, size, strip)
        canvas.paste(sky, (0, 0))

    # One open-folder window in the theme's window colours.  The frame uses
    # wm_bg like the Metacity themes do, and the border is wm_border_focused
    # when defined, otherwise the shade of wm_bg Metacity falls back to.
    frame_color = parse_color(colors["wm_bg"])
    if "wm_border_focused" in colors:
        border_color = parse_color(colors["wm_border_focused"])
    else:
        border_color = shade(frame_color, 0.7)
    base_color = parse_color(colors["theme_base_color"])

    window_w = round(size * 0.56)
    border = max(1, round(size / 128))
    title_h = max(4, round(window_w * 0.2))
    x0, y0, x1, y1 = free_region(position, size, thickness, strip)
    left = x0 + (x1 - x0 - window_w) // 2
    top = y0 + (y1 - y0 - window_w) // 2

    if theme["id"] in glass_themes("TRANSLUCENT"):
        frosted = theme["id"] in glass_themes("FROSTED")
        draw_glass_window(canvas, (left, top, window_w), title_h, border, {
            "frame": frame_color, "app": base_color, "border": border_color,
            "title": parse_color(colors.get("wm_title_focused", colors["theme_fg_color"])),
            "frame_opacity": FRAME_OPACITY,
            "app_opacity": APP_OPACITY if frosted else 1.0})
    else:
        draw.rectangle([left, top, left + window_w - 1, top + window_w - 1],
                       fill=base_color, outline=border_color, width=border)
        draw.rectangle([left, top, left + window_w - 1, top + title_h - 1],
                       fill=frame_color)
        highlight = blend(frame_color, (255, 255, 255), 0.25)
        draw.line([(left + border, top), (left + window_w - 1 - border, top)],
                  fill=highlight, width=border)

    # The real folder icon from the theme's icon set, centred in the client.
    client_w = window_w - 2 * border
    client_h = window_w - title_h - border
    icon_size = max(8, round(min(client_w, client_h) * 0.6))
    icon = load_folder_icon(theme, icon_size)
    canvas.paste(icon,
                 (left + border + (client_w - icon_size) // 2,
                  top + title_h + (client_h - icon_size) // 2),
                 icon)

    return canvas.convert("RGB")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--scale", type=int, nargs="*", default=[1, 2],
                        help="render scales (1 and 2 by default)")
    parser.add_argument("--out", type=Path, default=THEME_ROOT,
                        help="theme root directory to write the tiles into")
    args = parser.parse_args()

    for theme in load_registry():
        for scale in args.scale:
            image = render_tile(theme, scale)
            name = "preview.png" if scale == 1 else f"preview@{scale}x.png"
            path = args.out / theme["gtk_theme"] / name
            path.parent.mkdir(parents=True, exist_ok=True)
            image.save(path, "PNG")
            print(f"wrote {path} ({image.width}x{image.height})")


if __name__ == "__main__":
    main()