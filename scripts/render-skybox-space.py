#!/usr/bin/env python3
"""Render the Spaced Clear "real space" skybox (issue #466).

An 8192x4096 equirectangular skydome picture built from NASA/Goddard SVS
"Deep Star Maps 2020" (https://svs.gsfc.nasa.gov/4851), a true celestial
star map, so the sky reads as an actual place rather than generated art:

- the sphere is rotated so the Carina Nebula (NGC 3372, RA 10h45m,
  Dec -59.9 deg) sits straight ahead at the horizon, the middle of the
  picture, matching the theme's wallpaper;
- a filmic tone map with a faint-sky pedestal and a black point lifts the
  dust lanes and stars out of the map's 0.0004-median sky while its
  shoulder keeps bright star cores from blowing out;
- a soft glow tinted with the dominant colours of the theme's own
  wallpaper (roman-carina-nebula.jpg) is blended around Carina, so the
  desktop and the sky read as one place;
- the whole picture is dimmed slightly so the glass cube faces stay
  readable.

The source EXR is 443 MB and must never be committed; download it into
the repo's ignored build/ folder and run this from the throwaway venv
there (system python3 has no OpenEXR):

    build/venv/bin/python scripts/render-skybox-space.py --preview PATH

Usage: scripts/render-skybox-space.py [--preview PATH]
"""

import argparse
import re
import subprocess
import sys
from pathlib import Path

import numpy as np
import OpenEXR
from PIL import Image

WIDTH, HEIGHT = 8192, 4096
QUALITY = 88
MAX_BYTES = 6 * 1024 * 1024
BAND = 512
REPO = Path(__file__).resolve().parents[1]
EXR = REPO / "build" / "starmap_2020_16k.exr"
WALLPAPER = REPO / "overlays/usr/share/backgrounds/spaced/roman-carina-nebula.jpg"
OUT = REPO / "overlays/usr/share/backgrounds/spaced/skybox/spaced-space.jpg"

# Carina Nebula, NGC 3372.
CARINA_RA = 161.25   # 10h45m
CARINA_DEC = -59.9

# Tone map: pedestal subtracts the unresolved faint-star haze so half the
# sky stays black, exposure lifts the dust lanes, the filmic shoulder keeps
# cores from clipping to featureless white, and the black point zeroes what
# is left of the noise floor (JPEG hates per-pixel grain in the darks).
PEDESTAL = 0.00015
EXPOSURE = 6.0
KNEE = 0.10
DIM = 0.85
GLOW_STRENGTH = 0.30
GLOW_SIGMA = 0.45  # radians


def carina_direction():
    """Carina as a unit vector in (RA, Dec) sky coordinates."""
    ra = np.radians(CARINA_RA)
    dec = np.radians(CARINA_DEC)
    return np.array([np.cos(dec) * np.cos(ra),
                     np.cos(dec) * np.sin(ra),
                     np.sin(dec)], dtype=np.float64)


def anchor_direction():
    """The picture's centre: theta = pi, az = pi/2, the horizon."""
    return np.array([-1.0, 0.0, 0.0])


def rotation_matrix():
    """Shortest-arc rotation carrying the picture anchor onto Carina, so
    Carina sits straight ahead at the horizon and the render is
    reproducible without a free roll parameter."""
    anchor = anchor_direction()
    carina = carina_direction()
    axis = np.cross(anchor, carina)
    axis /= np.linalg.norm(axis)
    cosine = float(np.clip(np.dot(anchor, carina), -1.0, 1.0))
    sine = np.sqrt(max(0.0, 1.0 - cosine * cosine))
    skew = np.array([[0, -axis[2], axis[1]],
                     [axis[2], 0, -axis[0]],
                     [-axis[1], axis[0], 0]])
    return np.eye(3) + sine * skew + (1.0 - cosine) * (skew @ skew)


def sample_palette(path):
    """The wallpaper's 8 dominant colours, most frequent first."""
    out = subprocess.run(
        ["magick", str(path), "-colors", "8", "-depth", "8",
         "-format", "%c", "histogram:info:-"],
        capture_output=True, text=True, check=True).stdout
    colors = []
    for line in out.splitlines():
        match = re.match(r"\s*(\d+):\s+\((\d+),\s*(\d+),\s*(\d+)\)", line)
        if match:
            colors.append((int(match.group(1)),
                           tuple(int(match.group(i)) for i in (2, 3, 4))))
    if not colors:
        raise SystemExit(f"{path}: magick found no colours")
    colors.sort(key=lambda item: -item[0])
    return colors


def glow_colour(colors):
    """Count-weighted mean of the wallpaper's lit colours: the warm dust
    tint the glow blends around Carina."""
    lit = [(count, rgb) for count, rgb in colors
           if 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2] >= 24]
    if not lit:
        lit = colors[:1]
    total = sum(count for count, _rgb in lit)
    return np.array([sum(count * rgb[channel] for count, rgb in lit)
                     for channel in range(3)], dtype=np.float32) / (total * 255.0)


def filmic(x):
    """Narkowicz's ACES filmic fit: toe, linear midtones, highlight roll."""
    a, b, c, d, e = 2.51, 0.03, 2.43, 0.59, 0.14
    return np.clip((x * (a * x + b)) / (x * (c * x + d) + e), 0.0, 1.0)


def load_starmap():
    if not EXR.is_file():
        raise SystemExit(
            f"{EXR} missing: download the SVS star map into build/ first "
            "(see scripts/render-skybox-space.py docstring)")
    file = OpenEXR.File(str(EXR))
    pixels = file.channels()["RGB"].pixels
    if pixels.shape[0] != 8192 or pixels.shape[1] != 16384:
        raise SystemExit(f"{EXR}: unexpected shape {pixels.shape}")
    return pixels


def sample_band(pixels, ra_deg, dec_deg):
    """Bilinear gather from the equirectangular map. Columns wrap; rows
    clamp at the celestial poles."""
    height, width, _channels = pixels.shape
    x = (width / 2.0 - ra_deg / 360.0 * width) % width
    y = np.clip((90.0 - dec_deg) / 180.0 * height, 0.0, height - 1.0)
    x0 = np.floor(x).astype(np.int64) % width
    x1 = (x0 + 1) % width
    y0 = np.floor(y).astype(np.int64)
    y1 = np.minimum(y0 + 1, height - 1)
    fx = (x - x0).astype(np.float32)[:, :, None]
    fy = (y - y0).astype(np.float32)[:, :, None]
    p00 = pixels[y0, x0].astype(np.float32)
    p10 = pixels[y0, x1].astype(np.float32)
    p01 = pixels[y1, x0].astype(np.float32)
    p11 = pixels[y1, x1].astype(np.float32)
    top = p00 + (p10 - p00) * fx
    bottom = p01 + (p11 - p01) * fx
    return top + (bottom - top) * fy


def render():
    pixels = load_starmap()
    rotation = rotation_matrix()
    anchor = anchor_direction()
    glow = glow_colour(sample_palette(WALLPAPER))
    print(f"glow=#{int(glow[0] * 255):02x}{int(glow[1] * 255):02x}"
          f"{int(glow[2] * 255):02x} (from {WALLPAPER.name})")

    img = np.empty((HEIGHT, WIDTH, 3), dtype=np.float32)
    for y0 in range(0, HEIGHT, BAND):
        y1 = min(y0 + BAND, HEIGHT)
        yy, xx = np.meshgrid(np.arange(y0, y1, dtype=np.float32),
                             np.arange(WIDTH, dtype=np.float32), indexing="ij")
        az = (yy + 0.5) / HEIGHT * np.pi
        theta = (xx + 0.5) / WIDTH * 2 * np.pi
        sin_az = np.sin(az)
        n = np.empty((y1 - y0, WIDTH, 3), dtype=np.float32)
        n[..., 0] = sin_az * np.cos(theta)
        n[..., 1] = sin_az * np.sin(theta)
        n[..., 2] = np.cos(az)

        # Rotate into sky coordinates, then read the star map.
        d = n.reshape(-1, 3) @ rotation.T
        ra_deg = np.degrees(np.arctan2(d[:, 1], d[:, 0]))
        dec_deg = np.degrees(np.arcsin(np.clip(d[:, 2], -1.0, 1.0)))
        ra_deg = ra_deg.reshape(az.shape)
        dec_deg = dec_deg.reshape(az.shape)
        base = sample_band(pixels, ra_deg, dec_deg)

        # Tone map the HDR star values, then encode for the sRGB display.
        toned = filmic(np.maximum(base - PEDESTAL, 0.0) * EXPOSURE)
        toned = toned ** (1.0 / 2.2)
        toned = np.maximum(toned - KNEE, 0.0) / (1.0 - KNEE)

        # Soft wallpaper-coloured glow around Carina (the anchor).
        angle = np.arccos(np.clip(n @ anchor, -1.0, 1.0))
        mask = np.exp(-(angle / GLOW_SIGMA) ** 2)
        toned += glow[None, None, :] * (GLOW_STRENGTH * mask)[:, :, None]
        toned *= DIM

        img[y0:y1] = toned
        print(f"band {y0 // BAND + 1}/{HEIGHT // BAND}", file=sys.stderr)

    out = Image.fromarray((np.clip(img, 0.0, 1.0) * 255.0).astype(np.uint8))
    OUT.parent.mkdir(parents=True, exist_ok=True)
    size = 0
    # A real star map carries far more high-frequency detail than painted
    # art, so the ladder trades chroma resolution before luminance quality.
    for quality, subsampling in ((QUALITY, 0), (QUALITY, 1), (QUALITY, 2),
                                 (86, 1), (82, 2)):
        out.save(OUT, "JPEG", quality=quality, subsampling=subsampling,
                 optimize=False)
        size = OUT.stat().st_size
        print(f"jpeg quality {quality} subsampling {subsampling}: {size} bytes",
              file=sys.stderr)
        if size <= MAX_BYTES:
            print(f"wrote {OUT} ({WIDTH}x{HEIGHT}, quality {quality}, "
                  f"subsampling {subsampling}, {size} bytes)")
            return
    raise SystemExit(f"{OUT}: still {size} bytes over the {MAX_BYTES} cap")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--preview", metavar="PATH",
                        help="also write a 1920x960 preview JPEG")
    args = parser.parse_args()
    render()
    if args.preview:
        with Image.open(OUT) as picture:
            picture.resize((1920, 960), Image.LANCZOS).save(
                args.preview, "JPEG", quality=QUALITY)
        print(f"wrote preview {args.preview} (1920x960)")


if __name__ == "__main__":
    main()