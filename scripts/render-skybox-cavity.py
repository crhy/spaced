#!/usr/bin/env python3
"""Render the HyprSpaced skybox "Into the Cavity" (issue #462).

Equirectangular skydome pictures for the HyprSpaced theme, generated
entirely from the palette of Spaced's own wallpaper
(spaced-oxidized-s-nebula.jpg, its 8 dominant colours as `magick -colors 8`
gives them - rhY approved this design 2026-12-12).  Every render ships two
sizes (task r1262s 3c): the 16384x8192 picture at the output path and an
8192x4096 <stem>-8k.jpg sibling that weak graphics fall back to; the star
sigmas are fixed in radians, so both sizes look the same on the cube.

Design:
- the ZENITH is a glowing "eye" of the wallpaper's brightest cool colour,
  fading outward, with a white-hot core and a faint iris ring;
- a ring of the wallpaper's warm/dust colours billows around the horizon as
  fractal-noise walls - high contrast and bold;
- the NADIR is the wallpaper's darkest colour;
- a realistic star field (many faint, few bright, slight colour) with a
  handful of diffraction-spike stars.

Every feature is a function of the direction on the unit sphere, never of
the flat picture, so the equirectangular stretch undoes itself on the Compiz
cube and the eye stays round.  A fixed seed makes the render reproducible.

Usage: scripts/render-skybox-cavity.py [--preview PATH]
"""

import argparse
import re
import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image

SEED = 20261212
SIZES = ((16384, 8192), (8192, 4096))  # 16k primary + 8k fall-back (task r1262s 3c)
QUALITY = 88
MAX_BYTES = 6 * 1024 * 1024  # the 8192x4096 cap, scaled by pixel count
REPO = Path(__file__).resolve().parents[1]
WALLPAPER = REPO / "overlays/usr/share/backgrounds/spaced/spaced-oxidized-s-nebula.jpg"
OUT = REPO / "overlays/usr/share/backgrounds/spaced/skybox/hyprspaced-cavity.jpg"
BAND = 512

# Star sigmas are fixed in radians at the 8k reference column width, so a
# star covers the same sky angle - and looks the same - at every output size.
PX_RAD = 2 * np.pi / 8192

# Slight stellar tints: white, blue-white, warm white, orange, pale blue.
TINTS = np.array([[1.00, 1.00, 1.00], [0.82, 0.90, 1.12], [1.12, 0.96, 0.82],
                  [1.18, 0.78, 0.62], [0.90, 0.86, 1.15]])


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
    if len(colors) < 2:
        raise SystemExit(f"{path}: magick found no colours")
    colors.sort(key=lambda item: -item[0])
    return [rgb for _count, rgb in colors]


def luminance(rgb):
    return 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]


def assign_roles(colors):
    """Split the palette into the design's roles: nadir (darkest), eye
    (brightest cool), walls (the rest, warm/dust first)."""
    scored = [(luminance(rgb), rgb) for rgb in colors]
    nadir = min(scored, key=lambda item: item[0])[1]
    cool = [(lum, rgb) for lum, rgb in scored
            if rgb[2] >= rgb[0] or rgb[0] - rgb[2] < 12]
    eye = max(cool or scored, key=lambda item: item[0])[1]
    walls = sorted((rgb for _lum, rgb in scored if rgb != nadir and rgb != eye),
                   key=lambda rgb: -(rgb[0] - rgb[2]))
    return eye, walls, nadir


def _lattice(gx, gy, gz, seed):
    """Deterministic hash of an integer lattice point to [0, 1)."""
    h = (gx.astype(np.uint64) * np.uint64(73856093)
         ^ gy.astype(np.uint64) * np.uint64(19349663)
         ^ gz.astype(np.uint64) * np.uint64(83492791)
         ^ np.uint64(seed) * np.uint64(0x9E3779B9))
    h ^= h >> np.uint64(33)
    h = h * np.uint64(0xFF51AFD7ED558CCD)
    h ^= h >> np.uint64(33)
    return (h >> np.uint64(40)).astype(np.float32) / float(1 << 24)


def smooth(t):
    return t * t * (3.0 - 2.0 * t)


def noise_3d(p, freq, seed):
    """Value noise sampled on the unit directions p: isotropic on the
    sphere, so it never smears near the poles."""
    q = (p * freq).astype(np.float32)
    fx, fy, fz = q[:, 0], q[:, 1], q[:, 2]
    x0 = np.floor(fx).astype(np.int64)
    y0 = np.floor(fy).astype(np.int64)
    z0 = np.floor(fz).astype(np.int64)
    tx = smooth(fx - x0.astype(np.float32))
    ty = smooth(fy - y0.astype(np.float32))
    tz = smooth(fz - z0.astype(np.float32))
    zeros_x = x0
    c000 = _lattice(zeros_x, y0, z0, seed)
    c100 = _lattice(zeros_x + 1, y0, z0, seed)
    c010 = _lattice(zeros_x, y0 + 1, z0, seed)
    c110 = _lattice(zeros_x + 1, y0 + 1, z0, seed)
    c001 = _lattice(zeros_x, y0, z0 + 1, seed)
    c101 = _lattice(zeros_x + 1, y0, z0 + 1, seed)
    c011 = _lattice(zeros_x, y0 + 1, z0 + 1, seed)
    c111 = _lattice(zeros_x + 1, y0 + 1, z0 + 1, seed)
    v00 = c000 + (c100 - c000) * tx
    v10 = c010 + (c110 - c010) * tx
    v01 = c001 + (c101 - c001) * tx
    v11 = c011 + (c111 - c011) * tx
    v0 = v00 + (v10 - v00) * ty
    v1 = v01 + (v11 - v01) * ty
    return v0 + (v1 - v0) * tz


def noise_aniso(theta, elev, cells_x, cells_y, seed):
    """Value noise in (azimuth, elevation) with many cells around and few
    up: tall billow columns.  The azimuth axis is periodic, so the seam at
    theta = 0 is invisible."""
    fx = theta / (2 * np.pi) * cells_x
    gx = np.floor(fx).astype(np.int64) % cells_x
    tx = smooth(fx - np.floor(fx))
    gy = (elev + np.pi / 2) / np.pi * cells_y
    gy0 = np.clip(np.floor(gy).astype(np.int64), 0, cells_y - 1)
    ty = smooth(gy - np.floor(gy))
    zero = np.zeros(gx.shape, dtype=np.int64)
    c00 = _lattice(gx, gy0, zero, seed)
    c10 = _lattice((gx + 1) % cells_x, gy0, zero, seed)
    c01 = _lattice(gx, np.minimum(gy0 + 1, cells_y - 1), zero, seed)
    c11 = _lattice((gx + 1) % cells_x, np.minimum(gy0 + 1, cells_y - 1), zero, seed)
    v0 = c00 + (c10 - c00) * tx
    v1 = c01 + (c11 - c01) * tx
    return v0 + (v1 - v0) * ty


def fbm_aniso(theta, elev, seed):
    value = np.zeros(theta.shape, dtype=np.float32)
    weight = 1.0
    total = 0.0
    for octave, (cx, cy) in enumerate(((12, 3), (24, 6), (48, 12))):
        value += weight * noise_aniso(theta, elev, cx, cy, seed + octave)
        total += weight
        weight *= 0.5
    return value / total


def ramp_lut(colors, samples=256):
    """A 256-step piecewise-linear LUT across the wall colours."""
    table = np.zeros((samples, 3), dtype=np.float32)
    for i in range(samples):
        pos = i / (samples - 1) * (len(colors) - 1)
        lo = min(int(pos), len(colors) - 2)
        frac = pos - lo
        table[i] = (np.array(colors[lo], dtype=np.float32) * (1 - frac)
                    + np.array(colors[lo + 1], dtype=np.float32) * frac) / 255.0
    return table


def make_star(rng, kind, brightness, sigma_ang, spike):
    z = rng.uniform(-1.0, 1.0)
    theta = rng.uniform(0.0, 2 * np.pi)
    radius = np.sqrt(1.0 - z * z)
    direction = np.array([radius * np.cos(theta), radius * np.sin(theta), z])
    tint = np.clip(TINTS[kind] * (1.0 + 0.10 * rng.standard_normal(3)), 0.0, 1.25)
    return direction, brightness, sigma_ang, tint, spike


def make_stars(rng):
    """(directions, brightness, sigma_ang, tint, spike) star catalogue:
    many faint, few mid, few bright, a handful with diffraction spikes."""
    kinds = rng.choice(5, size=3554, p=(0.55, 0.15, 0.15, 0.10, 0.05))
    stars = [make_star(rng, kinds[i], 0.10 + 0.30 * rng.random(),
                       PX_RAD * (1.0 + 0.8 * rng.random()), None)
             for i in range(3200)]
    stars += [make_star(rng, kinds[3200 + i], 0.35 + 0.35 * rng.random(),
                        PX_RAD * (1.5 + 1.0 * rng.random()), None)
              for i in range(320)]
    bright = [make_star(rng, kinds[3520 + i], 0.70 + 0.30 * rng.random(),
                        PX_RAD * (2.2 + 1.3 * rng.random()), None)
              for i in range(34)]
    for index in rng.choice(34, size=7, replace=False):
        star = bright[index]
        stars.append((star[0], star[1], star[2], star[3],
                      (0.55 * star[1], 0.035, PX_RAD * 1.2)))
    return stars


def splat(img, star):
    """Add one star by angular distance on the sphere, so it stays round on
    the cube however the equirectangular stretch distorts the flat picture."""
    direction, brightness, sigma, tint, spike = star
    height, width = img.shape[:2]
    az_s = np.arccos(np.clip(direction[2], -1.0, 1.0))
    th_s = np.arctan2(direction[1], direction[0]) % (2 * np.pi)
    spike_reach = spike[1] if spike else 0.0
    reach = min(sigma * 4.0 + spike_reach, np.pi / 2)
    y0 = max(0, int((az_s - reach) / np.pi * height))
    y1 = min(height, int((az_s + reach) / np.pi * height) + 1)
    x_c = th_s / (2 * np.pi) * width
    for y in range(y0, y1):
        az_y = (y + 0.5) / height * np.pi
        sin_az = max(np.sin(az_y), 1e-4)
        half = int(np.ceil((sigma * 4.0 + spike_reach) / sin_az / (2 * np.pi) * width))
        if half * 2 >= width:
            cols = np.arange(width)
        else:
            cols = (int(round(x_c)) + np.arange(-half, half + 1)) % width
        theta_x = (cols + 0.5) / width * 2 * np.pi
        az_row = np.full(cols.shape, az_y, dtype=np.float32)
        n = np.empty((cols.shape[0], 3), dtype=np.float32)
        n[:, 0] = np.sin(az_row) * np.cos(theta_x)
        n[:, 1] = np.sin(az_row) * np.sin(theta_x)
        n[:, 2] = np.cos(az_row)
        dot = np.clip(n @ direction, -1.0, 1.0)
        dist = np.arccos(dot)
        glow = brightness * np.exp(-(dist / sigma) ** 2)
        if spike is not None and np.sin(az_s) > 0.2:
            amp, length, spike_w = spike
            d_az = np.abs(az_row - az_s)
            d_th = (theta_x - th_s + np.pi) % (2 * np.pi) - np.pi
            along_th = d_th * np.sin(az_s)
            glow = (glow
                    + amp * np.exp(-(d_az / spike_w) ** 2) * np.exp(-np.abs(along_th) / length)
                    + amp * np.exp(-(along_th / spike_w) ** 2) * np.exp(-np.abs(d_az) / length))
        if glow.max() <= 0.002:
            continue
        img[y, cols] = np.clip(img[y, cols] + glow[:, None] * tint, 0.0, 1.0)


def save_jpeg(img, out_path, width, height):
    """Write the picture as JPEG, stepping quality/subsampling down until it
    fits the size-scaled cap (MAX_BYTES at 8192x4096, four times that at
    16384x8192)."""
    cap = int(MAX_BYTES * width * height / (8192 * 4096))
    out = Image.fromarray((np.clip(img, 0.0, 1.0) * 255.0).astype(np.uint8))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    size = 0
    for quality, subsampling in ((QUALITY, 0), (QUALITY, 1), (86, 1)):
        out.save(out_path, "JPEG", quality=quality, subsampling=subsampling,
                 optimize=False)
        size = out_path.stat().st_size
        if size <= cap:
            print(f"wrote {out_path} ({width}x{height}, quality {quality}, "
                  f"subsampling {subsampling}, {size} bytes)")
            return
    raise SystemExit(f"{out_path}: still {size} bytes over the {cap} cap")


def render(width, height, out_path):
    palette = sample_palette(WALLPAPER)
    eye, walls, nadir = assign_roles(palette)
    print(f"palette: {['#%02x%02x%02x' % c for c in palette]}")
    print(f"eye=#{eye[0]:02x}{eye[1]:02x}{eye[2]:02x} "
          f"nadir=#{nadir[0]:02x}{nadir[1]:02x}{nadir[2]:02x} "
          f"walls(first)=#{walls[0][0]:02x}{walls[0][1]:02x}{walls[0][2]:02x}")

    rng = np.random.default_rng(SEED)
    stars = make_stars(rng)

    eye_c = np.array(eye, dtype=np.float32) / 255.0
    nadir_c = np.array(nadir, dtype=np.float32) / 255.0
    wall_lut = ramp_lut(walls)
    dark_violet = np.array(min((rgb for rgb in palette if rgb != nadir),
                               key=luminance), dtype=np.float32) / 255.0
    horizon_anchor = (np.array(walls[0], dtype=np.float32)
                      + np.array(walls[-1], dtype=np.float32)) / 510.0
    zenith_anchor = dark_violet * 0.6
    hot = eye_c * 0.5 + 0.5

    img = np.empty((height, width, 3), dtype=np.float32)
    for y0 in range(0, height, BAND):
        y1 = min(y0 + BAND, height)
        yy, xx = np.meshgrid(np.arange(y0, y1, dtype=np.float32),
                             np.arange(width, dtype=np.float32), indexing="ij")
        az = (yy + 0.5) / height * np.pi
        theta = (xx + 0.5) / width * 2 * np.pi
        sin_az = np.sin(az)
        n = np.empty((y1 - y0, width, 3), dtype=np.float32)
        n[..., 0] = sin_az * np.cos(theta)
        n[..., 1] = sin_az * np.sin(theta)
        n[..., 2] = np.cos(az)

        # Vertical base: zenith anchor above the horizon, nadir below it.
        up = np.clip(az / (np.pi / 2), 0.0, 1.0)
        down = np.clip((az - np.pi / 2) / (np.pi / 2), 0.0, 1.0)
        upper = zenith_anchor * (1 - up[:, :, None]) + horizon_anchor * up[:, :, None]
        lower = horizon_anchor * (1 - down[:, :, None]) + nadir_c * down[:, :, None]
        base = np.where(az[:, :, None] <= np.pi / 2, upper, lower)

        # The eye: brightest cool colour glowing at the zenith, fading out.
        glow = np.exp(-(az / 0.62) ** 2)
        core = np.exp(-(az / 0.16) ** 2)
        iris = np.exp(-((az - 0.30) / 0.10) ** 2)
        base += eye_c * (0.55 * glow)[:, :, None]
        base += hot * (0.35 * core)[:, :, None]
        base += eye_c * (0.10 * iris)[:, :, None]

        # Billowing walls of the warm/dust colours around the horizon.
        warp = noise_3d(n.reshape(-1, 3), 1.6, SEED + 11).reshape(az.shape) - 0.5
        warp2 = noise_3d(n.reshape(-1, 3), 2.3, SEED + 12).reshape(az.shape) - 0.5
        elev = az - np.pi / 2
        billow = fbm_aniso((theta + 0.9 * warp) % (2 * np.pi),
                           np.clip(elev + 0.5 * warp2, -np.pi / 2, np.pi / 2),
                           SEED + 21)
        billow = np.clip((billow - 0.42) / 0.42, 0.0, 1.0) ** 1.5
        band = np.exp(-(elev / 0.50) ** 2)
        strength = (band * (0.20 + 1.30 * billow))[:, :, None]
        mix_u = noise_3d(n.reshape(-1, 3), 1.4, SEED + 31).reshape(az.shape)
        wall_color = wall_lut[np.clip((mix_u * 255).astype(np.int32), 0, 255)]
        base += wall_color * strength * 1.05
        base += (np.array(walls[0], dtype=np.float32) / 255.0)[None, None, :] \
            * (band * billow * 0.45)[:, :, None]

        img[y0:y1] = base
        print(f"band {y0 // BAND + 1}/{(height + BAND - 1) // BAND}",
              file=sys.stderr)

    for star in stars:
        splat(img, star)

    save_jpeg(img, out_path, width, height)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--preview", metavar="PATH",
                        help="also write a 1920x960 preview JPEG")
    args = parser.parse_args()
    for width, height in SIZES:
        out = OUT if width == SIZES[0][0] else OUT.with_name(
            OUT.stem + "-8k" + OUT.suffix)
        render(width, height, out)
    if args.preview:
        with Image.open(OUT) as picture:
            picture.resize((1920, 960), Image.LANCZOS).save(
                args.preview, "JPEG", quality=QUALITY)
        print(f"wrote preview {args.preview} (1920x960)")


if __name__ == "__main__":
    main()