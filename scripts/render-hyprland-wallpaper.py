#!/usr/bin/env python3
"""Render the Hyprland theme wallpaper (issue #445).

A near-black sky crossed by broad, smooth violet light waves sweeping
diagonally: deep purple #2a1540 into violet #8a5cc7 with soft white-pink
highlights on the wave crests. Deterministic (pure trigonometry, no random
state, no network), 3840x2160, saved as hyprland.jpg at quality 90 next to
the other theme wallpapers. When the Spaced-Hyprland metatheme directory
exists, the script also crops a 224x168 preview.png and matching
gtk-3.0/thumbnail.png from the render so the theme ships a preview until a
real desktop screenshot replaces it.
"""

from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
WALLPAPER = ROOT / "overlays/usr/share/backgrounds/spaced/hyprland.jpg"
PREVIEW_DIR = ROOT / "overlays/usr/share/themes/Spaced-Hyprland"

WIDTH, HEIGHT = 3840, 2160

BASE = np.array([0x0D, 0x0A, 0x14], dtype=np.float32) / 255.0
DEEP_PURPLE = np.array([0x2A, 0x15, 0x40], dtype=np.float32) / 255.0
VIOLET = np.array([0x8A, 0x5C, 0xC7], dtype=np.float32) / 255.0
HIGHLIGHT = np.array([0xFF, 0xE0, 0xEE], dtype=np.float32) / 255.0

# Diagonal sweep: d runs along the wave direction, p across it.
COS_A, SIN_A = 0.82, 0.57

# (center along d, width, amplitude, curvature across p, phase along d)
WAVES = (
    (0.30, 0.150, 1.05, 0.55, 0.0),
    (0.52, 0.190, 0.90, -0.40, 1.7),
    (0.74, 0.130, 0.75, 0.65, 3.4),
    (0.44, 0.280, 0.42, -0.25, 5.1),
    (0.62, 0.090, 0.55, 0.30, 2.2),
)


def render():
    xs = (np.arange(WIDTH, dtype=np.float32) + 0.5) / WIDTH
    ys = (np.arange(HEIGHT, dtype=np.float32) + 0.5) / HEIGHT
    grid_x, grid_y = np.meshgrid(xs, ys)

    d = COS_A * grid_x + SIN_A * grid_y
    p = -SIN_A * grid_x + COS_A * grid_y

    glow = np.zeros_like(d)
    for center, width, amplitude, curvature, phase in WAVES:
        warped = d - center - curvature * (p - 0.5) ** 2
        warped += 0.02 * np.sin(2.0 * np.pi * (3.0 * p + phase))
        glow += amplitude * np.exp(-0.5 * (warped / width) ** 2)

    # Slow luminance breathing so broad fields do not read as flat bands.
    glow += 0.06 * np.sin(2.0 * np.pi * (1.3 * d + 0.7 * p))

    purple = np.clip(glow, 0.0, 1.0)
    violet = np.clip((glow - 0.55) / 0.45, 0.0, 1.0)
    crest = np.clip((glow - 1.02) / 0.38, 0.0, 1.0)

    color = BASE + (DEEP_PURPLE - BASE) * purple[..., None]
    color = color * (1.0 - violet[..., None]) + VIOLET * violet[..., None]
    color = color * (1.0 - crest[..., None]) + HIGHLIGHT * crest[..., None]

    radius = np.sqrt((grid_x - 0.5) ** 2 + (grid_y - 0.5) ** 2) / 0.7071
    color *= (1.0 - 0.38 * radius ** 2)[..., None]

    # Deterministic +-1/255 dither so the smooth gradients never band.
    dither = (np.sin(grid_x * 12.9898 + grid_y * 78.233) * 43758.5453) % 1.0
    color += ((dither - 0.5) * (1.5 / 255.0))[..., None]

    return np.clip(color, 0.0, 1.0)


def main():
    color = render()
    image = Image.fromarray((color * 255.0 + 0.5).astype(np.uint8), "RGB")
    WALLPAPER.parent.mkdir(parents=True, exist_ok=True)
    image.save(WALLPAPER, quality=90)
    print(f"wrote {WALLPAPER} ({WIDTH}x{HEIGHT}, quality 90)")

    if PREVIEW_DIR.is_dir():
        box = (1344, 540, 2496, 1404)
        preview = image.crop(box).resize((224, 168), Image.LANCZOS)
        preview.save(PREVIEW_DIR / "preview.png")
        preview.save(PREVIEW_DIR / "gtk-3.0" / "thumbnail.png")
        print(f"wrote {PREVIEW_DIR / 'preview.png'} and "
              f"{PREVIEW_DIR / 'gtk-3.0' / 'thumbnail.png'} (224x168 crop)")


if __name__ == "__main__":
    main()