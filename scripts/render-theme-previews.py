#!/usr/bin/env python3
"""Render the Appearance Preferences preview tiles (issue #461).

Every metatheme ships a square preview.png (1x, 128 px) and preview@2x.png
(2x, 256 px) in its theme directory.  The capplet patch
patches/mate-control-center/0003-show-shipped-theme-previews.patch shows them
in the theme chooser instead of the live Marco window mockup, so each card is
a glimpse of the desktop the theme actually delivers: the wallpaper as a
centre crop, the panel colour strip in the panel's real position, the Compiz
skybox gradient at the opposite edge, and one open-folder window with the
theme's real frame and buttons and the folder icon from its icon theme.

This is a schematic composition of the theme, not a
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
import importlib.util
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


def load_frames():
    """The window frames of render-window-frames.py: colours, corners, buttons."""
    spec = importlib.util.spec_from_file_location(
        "render_window_frames", ROOT / "scripts/render-window-frames.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.FRAMES


def vertical_fade(width, height, stops):
    """A vertical gradient through the given colours."""
    rows = np.linspace(0, len(stops) - 1, height)
    channels = [np.interp(rows, range(len(stops)), [stop[index] for stop in stops])
                for index in range(3)]
    column = np.round(np.stack(channels, axis=1)).astype(np.uint8)
    return Image.fromarray(np.repeat(column[:, None], width, axis=1), "RGB")


def title_buttons(theme, height):
    """The theme's own Minimize, Maximize and Close in their order, as one strip."""
    names = ["minimize", "maximize", "close"]
    left = theme.get("button_layout", "").endswith(":")
    if left:
        names = theme["button_layout"].rstrip(":").split(",")
    folder = ROOT / "overlays/usr/share/spaced-themes/hidpi-2x" / theme["gtk_theme"]
    glyphs = []
    for name in names:
        with Image.open(folder / f"{name}_focused_normal.png") as glyph:
            glyph = glyph.convert("RGBA").convert("RGBa")
            width = round(glyph.width * height / glyph.height)
            glyphs.append(glyph.resize((width, height), Image.LANCZOS).convert("RGBA"))
    gap = max(1, height // 9)
    strip = Image.new("RGBA", (sum(g.width for g in glyphs) + gap * (len(glyphs) - 1), height))
    x = 0
    for glyph in glyphs:
        strip.paste(glyph, (x, 0))
        x += glyph.width + gap
    return strip, left


def draw_window(canvas, theme, box, title_h, border, app_color):
    """One open window with the theme's real frame colours, corners and buttons.
    Glass themes show the blurred wallpaper through it."""
    left, top, edge = box
    look = load_frames()[theme["gtk_theme"]]
    glass = theme["id"] in glass_themes("TRANSLUCENT")
    frosted = theme["id"] in glass_themes("FROSTED")
    fine = 4                      # drawn at 4x and reduced, for smooth corners
    size, bar_h, line = edge * fine, title_h * fine, border * fine
    radius = look["radius"] * line * 2 // 3
    corners = (True, True, False, False)
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, size - 1, size - 1], radius, fill=255, corners=corners)

    pane = Image.new("RGB", (size, size), app_color)
    pane.paste(vertical_fade(size, bar_h, [parse_color(color) for color in look["bar"]]), (0, 0))
    if glass:
        backdrop = canvas.crop((left, top, left + edge, top + edge)).convert("RGB")
        backdrop = backdrop.filter(ImageFilter.GaussianBlur(border * 2)).resize((size, size))
        alpha = Image.new("L", (size, size), round(255 * (APP_OPACITY if frosted else 1.0)))
        ImageDraw.Draw(alpha).rectangle([0, 0, size, bar_h - 1], fill=round(255 * APP_OPACITY))
        pane = Image.composite(pane, backdrop, alpha)
    draw = ImageDraw.Draw(pane)
    frame = look.get("frame", (look["bar"][-1],))[0]
    if look["side"] > 1:
        draw.rectangle([line, bar_h, size - 1 - line, size - 1 - line], outline=parse_color(frame), width=line)
    if "rim" in look:
        draw.line([(radius, line * 3 // 2), (size - radius, line * 3 // 2)],
                  fill=parse_color(look["rim"][1]), width=line)
    draw.rounded_rectangle([0, 0, size - 1, size - 1], radius, outline=parse_color(look["outer"][0]),
                           width=line, corners=corners)
    canvas.paste(pane.resize((edge, edge), Image.LANCZOS), (left, top),
                 mask.resize((edge, edge), Image.LANCZOS))
    strip, on_the_left = title_buttons(theme, round(title_h * 0.62))
    inset = round(title_h * 0.24)
    x = left + inset if on_the_left else left + edge - inset - strip.width
    canvas.paste(strip, (x, top + (title_h - strip.height + border) // 2), strip)


def theme_colors(gtk_theme):
    css = (THEME_ROOT / gtk_theme / "gtk-3.0/gtk.css").read_text(encoding="utf-8")
    return dict(COLOR_PATTERN.findall(css))


def parse_color(value):
    value = value.lstrip("#")
    return tuple(int(value[index:index + 2], 16) for index in (0, 2, 4))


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

    # One open-folder window with the theme's real frame.
    window_w = round(size * 0.56)
    border = max(1, round(size / 128))
    title_h = max(4, round(window_w * 0.2))
    x0, y0, x1, y1 = free_region(position, size, thickness, strip)
    left = x0 + (x1 - x0 - window_w) // 2
    top = y0 + (y1 - y0 - window_w) // 2
    draw_window(canvas, theme, (left, top, window_w), title_h, border,
                parse_color(colors["theme_base_color"]))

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