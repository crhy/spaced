#!/usr/bin/env python3
"""Render a photographic sky skybox from a Poly Haven HDRI (task r1262l).

An equirectangular skydome picture from a Poly Haven HDRI
(https://polyhaven.com, CC0), tone-mapped like a photograph: the median sky
maps to a natural sRGB blue through a Narkowicz ACES fit, cloud highlights
roll off instead of clipping.  Every render ships two sizes: the 16384x8192
picture at the output path and an 8192x4096 <stem>-8k.jpg sibling that weak
graphics fall back to (task r1262s 3c).

The sky goes all the way round: no horizon and nothing mirrored below it (rhY,
2027-01-01: "just blue sky and clouds").  sky_all_round() opens the photographed
upper half up over the sphere, and closes the bottom with the sky overhead,
turned to another side; the two fade into each other below the middle.

The 16k Radiance .hdr is decoded with the embedded RLE reader (no OpenEXR
needed) and downloaded into the repo's ignored build/ folder on first use;
it is never committed.  --night applies the Windows 7 Dark day-for-night
grade: desaturated, darker, navy sky, silver cloud edges, the sun's glow
turned into a small white moon through the clouds, and a seeded faint star
field only in the clear gaps.  --bright (task r1262s 3) raises the exposure
anchor and the saturation lift so the sky is a saturated mid-blue day sky
with white cumulus, without touching the night path.

--look names how each shipped picture is opened up (LOOKS).  --from takes the
finished upper half of an earlier picture in place of the HDRI.

Usage: scripts/render-skybox-sky.py <polyhaven-id> <out-16k.jpg> [--night]
                                    [--bright] [--look NAME] [--from PICTURE]
                                    [--preview PATH]
"""

import argparse
import hashlib
import json
import shutil
import sys
import urllib.request
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

SEED = 20261212
QUALITY = 88
MAX_BYTES = 6 * 1024 * 1024  # the 8192x4096 shipped-picture cap; scaled by
                             # pixel count for the 16k sibling
SIZES = ((16384, 8192), (8192, 4096))  # every render: 16k primary, 8k fall-back
REPO = Path(__file__).resolve().parents[1]
HDRI_DIR = REPO / "build" / "hdri"
API = "https://api.polyhaven.com/files/"

# Tone map: the median sky of the upper half lands on this ACES value, so
# every HDRI comes out at the same natural daylight blue.
EXPOSURE_ANCHOR = 0.16
SATURATION = 1.2

# --bright (task r1262s 3): the Windows XP / Windows 7 Light sky is a
# saturated mid-blue day sky with white cumulus.  The higher anchor lifts the
# whole sky towards the zenith target (#2f6fd0..#4a8ae6) and the stronger
# saturation lift deepens the blue and the pale horizon band without tinting
# the near-white clouds.  Near the horizon the lift is stronger still
# (HORIZON_LIFT over HORIZON_DEEPEN degrees): the cube shows the horizon band
# most, and it must read as blue sky and white cloud, not grey haze.
BRIGHT_EXPOSURE_ANCHOR = 0.22
BRIGHT_SATURATION = 2.4
HORIZON_LIFT = 0.8
HORIZON_DEEPEN = 18.0  # degrees of elevation the extra lift reaches over

# How sky_all_round() opens each sky up.  spread: the share of the photographed
# sky seen between the zenith and the middle of the picture (small = large
# clouds); join: degrees from the zenith where the bottom takes over; turned:
# the photograph is mirrored left to right; lift: how far towards pale blue.
# XP and Windows 7 are the same photograph with a different look.
LOOKS = {
    "win7": dict(spread=0.42, join=112.0),
    "winxp": dict(spread=0.62, join=98.0, turned=True, lift=0.22),
    "night": dict(spread=0.55, join=102.0),
}
BOTTOM_SPREAD = 0.30  # so small that the sun is never in the bottom's sky
JOIN_WIDTH = 14.0
BOTTOM_TURN = 0.3     # of the width, so that no cloud stands over its copy
LIFT_COLOUR = np.array([0.45, 0.62, 0.55], dtype=np.float32)

# Day-for-night grade (win7-dark-moonlit): desaturate towards luminance,
# darken with a gamma, infuse the darks with navy, and lift the clouds with
# cool silver so moonlit edges stay readable.
NIGHT_DESAT = 0.62
NIGHT_GAMMA = 1.7
NIGHT_SCALE = 0.30
NIGHT_NAVY = np.array([0.030, 0.052, 0.115], dtype=np.float32)
NIGHT_SILVER = np.array([0.58, 0.66, 0.80], dtype=np.float32)
NIGHT_SILVER_STRENGTH = 0.10

# The sun becomes the moon: its blown-out glow is suppressed to a dim silver
# glow, and a small white disc with a cool halo takes its place.
MOON_RADIUS = np.radians(0.45)
MOON_EDGE = np.radians(0.08)
MOON_BRIGHTNESS = 0.92
MOON_COLOUR = np.array([0.96, 0.98, 1.00], dtype=np.float32)
HALO_INNER = 0.22
HALO_INNER_SIGMA = np.radians(2.2)
HALO_OUTER = 0.08
HALO_OUTER_SIGMA = np.radians(6.0)
HALO_COLOUR = np.array([0.70, 0.80, 1.00], dtype=np.float32)
SUN_FLOOR = 0.30
SUN_SUPPRESS_REACH = np.radians(10.0)

# Faint stars only where the graded sky is clear of cloud.
STAR_COUNT = 2600
STAR_MASK_LOW = 0.13
STAR_MASK_HIGH = 0.26
STAR_TINTS = np.array([[1.00, 1.00, 1.00], [0.85, 0.90, 1.12],
                        [1.12, 0.95, 0.82], [0.90, 0.86, 1.15]],
                        dtype=np.float32)


def download_hdri(asset_id):
    """The 16k Radiance .hdr under build/hdri, downloaded and size/md5
    checked against the Poly Haven files API on first use."""
    with urllib.request.urlopen(
            urllib.request.Request(API + asset_id,
                                  headers={"User-Agent": "spaced-skybox/1.0"}),
            timeout=60) as response:
        info = json.load(response)
    entry = info["hdri"]["16k"]["hdr"]
    path = HDRI_DIR / f"{asset_id}_16k.hdr"
    if path.is_file() and path.stat().st_size == entry["size"]:
        return path
    HDRI_DIR.mkdir(parents=True, exist_ok=True)
    partial = path.with_suffix(".part")
    request = urllib.request.Request(
        entry["url"], headers={"User-Agent": "spaced-skybox/1.0"})
    with urllib.request.urlopen(request, timeout=300) as response, \
            open(partial, "wb") as out:
        shutil.copyfileobj(response, out)
    if partial.stat().st_size != entry["size"]:
        partial.unlink()
        raise SystemExit(f"{partial}: downloaded {partial.stat().st_size} "
                         f"bytes, expected {entry['size']}")
    digest = hashlib.md5()
    with open(partial, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    if digest.hexdigest() != entry["md5"]:
        partial.unlink()
        raise SystemExit(f"{partial}: md5 mismatch against the API")
    partial.rename(path)
    return path


def parse_header(data):
    """(width, height, raster offset) of a Radiance .hdr in memory."""
    end = data.find(b"\n\n")
    if end < 0:
        raise SystemExit("not a Radiance HDR file: no header terminator")
    line = data[end + 2:data.find(b"\n", end + 2)].decode("ascii")
    fields = line.split()
    if len(fields) != 4 or fields[0] != "-Y" or fields[2] != "+X":
        raise SystemExit(f"unexpected HDR resolution line: {line!r}")
    height, width = int(fields[1]), int(fields[3])
    return width, height, data.find(b"\n", end + 2) + 1


def read_rgbe_rle(data, width, height, offset):
    """Decode 32-bit RLE RGBE scanlines (the OpenCV rgbe.cpp algorithm).

    Returns a uint8 array (height, width, 4) of R, G, B, E bytes."""
    out = np.empty((height, width, 4), dtype=np.uint8)
    p = offset
    for y in range(height):
        if data[p] != 2 or data[p + 1] != 2 or data[p + 2] & 0x80:
            raise ValueError(f"row {y}: not RLE at offset {p}")
        row_width = (data[p + 2] << 8) | data[p + 3]
        if row_width != width:
            raise ValueError(f"row {y}: width {row_width} != {width}")
        p += 4
        for channel in range(4):
            buf = bytearray()
            limit = width
            while len(buf) < limit:
                b0 = data[p]
                b1 = data[p + 1]
                p += 2
                if b0 > 128:
                    count = b0 - 128
                    if count == 0 or len(buf) + count > limit:
                        raise ValueError(f"row {y} ch {channel}: bad run")
                    buf.extend(bytes([b1]) * count)
                else:
                    count = b0
                    if count == 0 or len(buf) + count > limit:
                        raise ValueError(f"row {y} ch {channel}: bad nonrun")
                    buf.append(b1)
                    if count > 1:
                        buf.extend(data[p:p + count - 1])
                        p += count - 1
            out[y, :, channel] = np.frombuffer(buf, dtype=np.uint8)
    return out


def rgbe_to_float(arr):
    e = arr[:, :, 3].astype(np.float32)
    scale = np.exp2(e - 136.0)
    scale[e == 0] = 0.0
    return arr[:, :, :3].astype(np.float32) * scale[:, :, None]


def load_hdri(asset_id):
    """The decoded 16k HDR as float32 (rows, cols, 3), in Radiance order
    (-Y top row first, +X left to right), which is equirectangular with the
    zenith at row 0."""
    path = download_hdri(asset_id)
    print(f"reading {path}", file=sys.stderr)
    data = open(path, "rb").read()
    width, height, offset = parse_header(data)
    if (width, height) != (16384, 8192):
        raise SystemExit(f"{path}: unexpected size {width}x{height}")
    arr = read_rgbe_rle(data, width, height, offset)
    hdr = rgbe_to_float(arr)
    del arr, data
    return hdr


def luminance(rgb):
    return 0.2126 * rgb[..., 0] + 0.7152 * rgb[..., 1] + 0.0722 * rgb[..., 2]


def filmic(x):
    """Narkowicz's ACES filmic fit: toe, linear midtones, highlight roll."""
    a, b, c, d, e = 2.51, 0.03, 2.43, 0.59, 0.14
    return np.clip((x * (a * x + b)) / (x * (c * x + d) + e), 0.0, 1.0)


def smoothstep(low, high, x):
    t = np.clip((x - low) / (high - low), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def tone_map(hdr, anchor=EXPOSURE_ANCHOR, saturation=SATURATION):
    """Photographic exposure from the median sky, per-channel ACES, sRGB
    encode and a saturation lift, in place, band by band."""
    upper = hdr[:hdr.shape[0] // 2]
    p50 = float(np.percentile(luminance(upper[::3, ::3]), 50))
    exposure = anchor / p50
    for y0 in range(0, hdr.shape[0], 1024):
        y1 = min(y0 + 1024, hdr.shape[0])
        band = filmic(hdr[y0:y1] * exposure) ** (1.0 / 2.2)
        lum = luminance(band)
        band = lum[..., None] + saturation * (band - lum[..., None])
        hdr[y0:y1] = np.clip(band, 0.0, 1.0)
        print(f"band {y0 // 1024 + 1}/{(hdr.shape[0] + 1023) // 1024}",
              file=sys.stderr)
    return exposure


def downsample(hdr, width, height):
    """Area-average the decoded picture to (width, height)."""
    rows, cols = hdr.shape[0], hdr.shape[1]
    return hdr.reshape(height, rows // height, width, cols // width,
                       3).mean(axis=(1, 3))


def find_sun(hdr):
    """The sun's direction and equirectangular angle from the brightest
    region of the decoded HDR: a blurred downsample locates it, the centroid
    of the top 0.002% of a window around it centres it."""
    upper = hdr[:hdr.shape[0] // 2]
    lum = luminance(upper)
    small = lum.reshape(lum.shape[0] // 32, 32, lum.shape[1] // 32,
                        32).mean(axis=(1, 3))
    blurred = np.asarray(
        Image.fromarray((255 * small / small.max()).astype(np.uint8))
        .filter(ImageFilter.GaussianBlur(3)), dtype=np.float32)
    iy, ix = np.unravel_index(np.argmax(blurred), blurred.shape)
    row, col = int(iy * 32 + 16), int(ix * 32 + 16)
    r0, r1 = max(0, row - 256), min(lum.shape[0], row + 256)
    c0, c1 = max(0, col - 256), min(lum.shape[1], col + 256)
    window = lum[r0:r1, c0:c1]
    ys, xs = np.nonzero(window >= np.percentile(window, 99.9))
    row, col = r0 + int(ys.mean()), c0 + int(xs.mean())
    az = (row + 0.5) / hdr.shape[0] * np.pi
    theta = (col + 0.5) / hdr.shape[1] * 2 * np.pi
    direction = np.array([np.sin(az) * np.cos(theta),
                          np.sin(az) * np.sin(theta),
                          np.cos(az)], dtype=np.float32)
    return direction, az, theta


def window_around(img, az_c, theta_c, reach_rad):
    """(y0, y1, cols, az_rows, theta_cols) covering a sphere cap around
    (az_c, theta_c); columns wrap, rows clamp."""
    height, width = img.shape[:2]
    y0 = max(0, int((az_c - reach_rad) / np.pi * height))
    y1 = min(height, int((az_c + reach_rad) / np.pi * height) + 1)
    sin_az = max(np.sin(az_c), 1e-4)
    half = int(np.ceil(reach_rad / sin_az / (2 * np.pi) * width))
    x_c = theta_c / (2 * np.pi) * width
    if half * 2 >= width:
        cols = np.arange(width)
    else:
        cols = (int(round(x_c)) + np.arange(-half, half + 1)) % width
    az_rows = (np.arange(y0, y1, dtype=np.float32) + 0.5) / height * np.pi
    theta_cols = (cols + 0.5) / width * 2 * np.pi
    return y0, y1, cols, az_rows, theta_cols


def cap_distance(az_rows, theta_cols, direction):
    """Angular distance (radians) from the cap centre for every pixel of
    the window."""
    sin_az = np.sin(az_rows)[:, None]
    n = np.empty((az_rows.size, theta_cols.size, 3), dtype=np.float32)
    n[..., 0] = sin_az * np.cos(theta_cols)[None, :]
    n[..., 1] = sin_az * np.sin(theta_cols)[None, :]
    n[..., 2] = np.cos(az_rows)[:, None]
    return np.arccos(np.clip(n @ direction, -1.0, 1.0))


def suppress_sun(img, direction, az, theta):
    """Dim the sun's blown-out glow towards a floor so the moon can take
    its place; full strength one cap-reach away."""
    y0, y1, cols, az_rows, theta_cols = window_around(
        img, az, theta, SUN_SUPPRESS_REACH)
    dist = cap_distance(az_rows, theta_cols, direction)
    factor = SUN_FLOOR + (1.0 - SUN_FLOOR) * smoothstep(
        np.radians(2.0), SUN_SUPPRESS_REACH, dist)
    img[y0:y1, cols] *= factor[..., None]


def add_moon(img, direction, az, theta):
    """The white moon disc and its cool halo where the sun was."""
    reach = max(HALO_OUTER_SIGMA * 3.0, MOON_RADIUS * 3.0)
    y0, y1, cols, az_rows, theta_cols = window_around(img, az, theta, reach)
    dist = cap_distance(az_rows, theta_cols, direction)
    disc = np.clip((MOON_RADIUS - dist) / (2 * MOON_EDGE) + 0.5, 0.0, 1.0)
    halo = (HALO_INNER * np.exp(-(dist / HALO_INNER_SIGMA) ** 2)
            + HALO_OUTER * np.exp(-(dist / HALO_OUTER_SIGMA) ** 2))
    glow = (disc[..., None] * MOON_BRIGHTNESS * MOON_COLOUR
            + halo[..., None] * HALO_COLOUR)
    img[y0:y1, cols] = np.clip(img[y0:y1, cols] + glow, 0.0, 1.0)


def grade_night(img):
    """Day-for-night: desaturate towards luminance, darken with a gamma,
    infuse the darks with navy, lift the clouds with cool silver."""
    lum = luminance(img)
    desat = lum[..., None] + (1.0 - NIGHT_DESAT) * (img - lum[..., None])
    night = desat ** NIGHT_GAMMA * NIGHT_SCALE
    dark_weight = (1.0 - np.clip(luminance(night), 0.0, 1.0)) ** 1.5
    night += NIGHT_NAVY * dark_weight[..., None]
    cloud_weight = smoothstep(0.45, 0.85, lum)
    night += NIGHT_SILVER * (NIGHT_SILVER_STRENGTH * cloud_weight)[..., None]
    img[:] = np.clip(night, 0.0, 1.0)


def splat_star(img, mask, direction, brightness, sigma, tint):
    """Add one star by angular distance, scaled by the clear-sky mask so
    stars only show in the gaps between clouds."""
    height, width = img.shape[:2]
    az_s = np.arccos(np.clip(direction[2], -1.0, 1.0))
    theta_s = np.arctan2(direction[1], direction[0]) % (2 * np.pi)
    reach = sigma * 4.0
    y0 = max(0, int((az_s - reach) / np.pi * height))
    y1 = min(height, int((az_s + reach) / np.pi * height) + 1)
    x_c = theta_s / (2 * np.pi) * width
    sin_az_s = max(np.sin(az_s), 1e-4)
    half = int(np.ceil(reach / sin_az_s / (2 * np.pi) * width))
    for y in range(y0, y1):
        az_y = (y + 0.5) / height * np.pi
        sin_az = max(np.sin(az_y), 1e-4)
        span = min(half, int(np.ceil(reach / sin_az / (2 * np.pi) * width)))
        if span * 2 >= width:
            cols = np.arange(width)
        else:
            cols = (int(round(x_c)) + np.arange(-span, span + 1)) % width
        theta_x = (cols + 0.5) / width * 2 * np.pi
        az_row = np.full(cols.shape, az_y, dtype=np.float32)
        n = np.empty((cols.shape[0], 3), dtype=np.float32)
        n[:, 0] = np.sin(az_row) * np.cos(theta_x)
        n[:, 1] = np.sin(az_row) * np.sin(theta_x)
        n[:, 2] = np.cos(az_row)
        dist = np.arccos(np.clip(n @ direction, -1.0, 1.0))
        glow = brightness * np.exp(-(dist / sigma) ** 2) * mask[y, cols]
        if glow.max() <= 0.002:
            continue
        img[y, cols] = np.clip(img[y, cols] + glow[:, None] * tint, 0.0, 1.0)


def add_stars(img):
    """A seeded faint star field over the upper sky, kept out of the cloud
    by a mask of the graded picture's own luminance."""
    height, width = img.shape[:2]
    px_rad = 2 * np.pi / width  # radians per output pixel column
    lum = luminance(img[:height // 2])
    mask = np.clip((STAR_MASK_HIGH - lum)
                   / (STAR_MASK_HIGH - STAR_MASK_LOW), 0.0, 1.0) ** 1.2
    rng = np.random.default_rng(SEED)
    for index in range(STAR_COUNT):
        tier = rng.random()
        if tier < 0.72:
            brightness = 0.10 + 0.18 * rng.random()
        elif tier < 0.94:
            brightness = 0.30 + 0.20 * rng.random()
        else:
            brightness = 0.55 + 0.30 * rng.random()
        z = rng.uniform(np.cos(np.radians(85.0)), np.cos(np.radians(5.0)))
        theta = rng.uniform(0.0, 2 * np.pi)
        radius = np.sqrt(max(0.0, 1.0 - z * z))
        direction = np.array([radius * np.cos(theta), radius * np.sin(theta),
                              z], dtype=np.float32)
        sigma = px_rad * (1.3 + 1.3 * rng.random())
        tint = STAR_TINTS[rng.integers(len(STAR_TINTS))]
        splat_star(img, mask, direction, brightness, sigma, tint)


def horizon_deepen(img, lift, drop_deg):
    """Strengthen the saturation lift near the horizon (task r1262s 3b): the
    horizon band is what the cube shows most, and the pale aerosol haze of a
    pure-sky HDRI must read as blue sky and white cloud there.  Value is
    preserved, so the cloud whites stay white."""
    height = img.shape[0]
    mid = (height - 1) / 2.0
    depth = np.abs(np.arange(height) - mid) / mid * 90.0  # degrees from horizon
    boost = 1.0 + lift * smoothstep(drop_deg, 0.0, depth)
    lum = luminance(img)
    img[:] = np.clip(lum[..., None]
                     + boost[:, None, None] * (img - lum[..., None]), 0.0, 1.0)


def flatten_moon_ring(img, direction, az, theta):
    """Even out the dark ring that dimming the sun leaves around the moon: every
    distance from it gets the brightness of the sky 14 degrees away, and a
    little more close to the moon."""
    y0, y1, cols, az_rows, theta_cols = window_around(
        img, az, theta, np.radians(15.0))
    degrees = np.degrees(cap_distance(az_rows, theta_cols, direction))
    window = img[y0:y1, cols]
    bins = np.minimum((degrees * 10).astype(int), 149)
    mean = (np.bincount(bins.ravel(), luminance(window).ravel(), 150)
            / np.maximum(np.bincount(bins.ravel(), minlength=150), 1))
    mean = np.convolve(np.pad(mean, 2, mode="edge"), np.ones(5) / 5, "valid")
    away = np.arange(150) / 10
    gain = mean[130:140].mean() * (1 + 0.5 * np.exp(-(away / 3) ** 2)) / np.maximum(mean, 1e-3)
    gain = 1 + (gain - 1) * smoothstep(0.5, 0.8, away) * smoothstep(14.0, 12.0, away)
    img[y0:y1, cols] = np.clip(
        window * np.interp(degrees, away, gain)[..., None], 0.0, 1.0)


def sky_all_round(img, spread, join, turned=False, lift=0.0):
    """The upper half of ``img`` opened up over the whole sphere.  The angle from
    the zenith changes as in a stereographic projection, which keeps the shape
    of the clouds."""
    height, width = img.shape[:2]
    upper = img[:height // 2, ::-1] if turned else img[:height // 2]
    angle = (np.arange(height) + 0.5) / height * np.pi

    def sky(angles, part):
        row = 2 * np.arctan(part * np.tan(angles / 2)) / np.pi * height - 0.5
        row = np.clip(row, 0, height // 2 - 2)
        first = row.astype(int)
        share = (row - first)[:, None, None].astype(np.float32)
        return upper[first] * (1 - share) + upper[first + 1] * share

    result = np.empty_like(img)
    last = np.radians(join + JOIN_WIDTH)
    for start in range(0, height, 256):
        rows = angle[start:start + 256]
        bottom = smoothstep(np.radians(join - JOIN_WIDTH), last, rows)
        bottom = bottom[:, None, None].astype(np.float32)
        part = sky(np.minimum(rows, last), spread) * (1 - bottom)
        if bottom.any():
            part += np.roll(sky(np.pi - rows, BOTTOM_SPREAD)[:, ::-1],
                            int(BOTTOM_TURN * width), axis=1) * bottom
        result[start:start + 256] = 1 - (1 - part) * (1 - lift * LIFT_COLOUR)
    return result


def report(img, name):
    height = img.shape[0]
    upper = luminance(img[:height // 2])
    print(f"{name}: upper-half lum p10 %.3f p50 %.3f p90 %.3f p99 %.3f "
          f"max %.3f, clipped %.4f%%"
          % (*np.percentile(upper, [10, 50, 90, 99]), upper.max(),
             100.0 * (upper >= 0.995).mean()))
    lower = luminance(img[height // 2:])
    print(f"{name}: lower-half lum mean %.3f max %.3f"
          % (lower.mean(), lower.max()))


def sibling_8k(out_path):
    """The 8k fall-back name of an output picture: <stem>-8k.jpg."""
    return out_path.with_name(out_path.stem + "-8k" + out_path.suffix)


def save_jpeg(img, out_path, width, height):
    """Write the picture as JPEG, stepping quality/subsampling down until it
    fits the size-scaled cap (MAX_BYTES at 8192x4096, four times that at
    16384x8192)."""
    cap = int(MAX_BYTES * width * height / (8192 * 4096))
    out = Image.fromarray((np.clip(img, 0.0, 1.0) * 255.0).astype(np.uint8))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    size = 0
    for quality, subsampling in ((QUALITY, 0), (QUALITY, 1), (QUALITY, 2),
                                 (86, 1), (82, 2)):
        out.save(out_path, "JPEG", quality=quality, subsampling=subsampling,
                 optimize=False)
        size = out_path.stat().st_size
        print(f"jpeg quality {quality} subsampling {subsampling}: {size} bytes",
              file=sys.stderr)
        if size <= cap:
            print(f"wrote {out_path} ({width}x{height}, quality {quality}, "
                  f"subsampling {subsampling}, {size} bytes)")
            return
    raise SystemExit(f"{out_path}: still {size} bytes over the {cap} cap")


def find_moon(img):
    """The moon's disc in a finished night sky: clouds are dimmer, stars smaller."""
    blocks = downsample(img[:img.shape[0] // 2], img.shape[1] // 16, img.shape[0] // 32)
    row, col = np.unravel_index(np.argmax(luminance(blocks)), blocks.shape[:2])
    near = luminance(img[row * 16 - 48:row * 16 + 64, col * 16 - 48:col * 16 + 64]) > 0.8
    ys, xs = np.nonzero(near)
    az = (row * 16 - 48 + ys.mean() + 0.5) / img.shape[0] * np.pi
    theta = (col * 16 - 48 + xs.mean() + 0.5) / img.shape[1] * 2 * np.pi
    return (np.array([np.sin(az) * np.cos(theta), np.sin(az) * np.sin(theta),
                      np.cos(az)], dtype=np.float32), az, theta)


def picture_sky(path):
    """The finished sky of an earlier picture."""
    Image.MAX_IMAGE_PIXELS = None
    with Image.open(path) as picture:
        return np.asarray(picture.convert("RGB"), dtype=np.float32) / 255.0


def render(asset_id, out_path, night, bright, look, earlier=None,
           bright_saturation=BRIGHT_SATURATION,
           bright_horizon_lift=HORIZON_LIFT):
    """Render one sky at every size in SIZES: the 16k picture at out_path
    and the 8k fall-back beside it."""
    hdr = picture_sky(earlier) if earlier else load_hdri(asset_id)
    if not earlier:
        anchor = BRIGHT_EXPOSURE_ANCHOR if bright else EXPOSURE_ANCHOR
        saturation = bright_saturation if bright else SATURATION
        exposure = tone_map(hdr, anchor, saturation)
        print(f"exposure {exposure:.4f} (anchor {anchor}, saturation {saturation})")
        if bright:
            horizon_deepen(hdr, bright_horizon_lift, HORIZON_DEEPEN)
    if night:
        direction, az, theta = find_moon(hdr) if earlier else find_sun(hdr)
        print(f"sun at az {np.degrees(az):.1f} deg from zenith, "
              f"theta {np.degrees(theta):.1f} deg")
        if not earlier:
            grade_night(hdr)
            suppress_sun(hdr, direction, az, theta)
            add_moon(hdr, direction, az, theta)
            add_stars(hdr)
        flatten_moon_ring(hdr, direction, az, theta)
    sky = sky_all_round(hdr, **LOOKS[look])
    del hdr
    for width, height in SIZES:
        img = sky if width == SIZES[0][0] else downsample(sky, width, height)
        report(img, f"{out_path.name} {width}x{height}")
        target = out_path if width == SIZES[0][0] else sibling_8k(out_path)
        save_jpeg(img, target, width, height)
    # For computers without a graphics card (#610, #652).
    with Image.open(sibling_8k(out_path)) as picture:
        for width, name in ((4096, "-4k"), (2048, "-2k")):
            picture.resize((width, width // 2), Image.LANCZOS).save(
                out_path.with_name(out_path.stem + name + out_path.suffix),
                "JPEG", quality=QUALITY)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("asset", help="Poly Haven asset id, e.g. "
                        "kloofendal_48d_partly_cloudy_puresky")
    parser.add_argument("out", type=Path,
                        help="output JPEG path (16384x8192); the 8192x4096 "
                             "fall-back is written beside it as <stem>-8k.jpg")
    parser.add_argument("--night", action="store_true",
                        help="day-for-night grade with moon and stars")
    parser.add_argument("--bright", action="store_true",
                        help="saturated mid-blue day sky with white cumulus "
                              "(Windows XP / Windows 7 Light)")
    parser.add_argument("--bright-saturation", type=float,
                        default=BRIGHT_SATURATION,
                        help="saturation lift of --bright (default "
                              "%(default)s); cloudier skies need more")
    parser.add_argument("--bright-horizon-lift", type=float,
                        default=HORIZON_LIFT,
                        help="extra saturation lift near the horizon of "
                              "--bright (default %(default)s)")
    parser.add_argument("--look", choices=LOOKS, default="win7",
                        help="how the sky is opened up (default %(default)s)")
    parser.add_argument("--from", dest="earlier", type=Path, metavar="PICTURE",
                        help="take the finished upper half of this picture "
                             "in place of the HDRI")
    parser.add_argument("--preview", metavar="PATH",
                        help="also write a 1920x960 preview JPEG")
    args = parser.parse_args()
    render(args.asset, args.out, args.night, args.bright, args.look,
           args.earlier, args.bright_saturation, args.bright_horizon_lift)
    if args.preview:
        with Image.open(args.out) as picture:
            picture.resize((1920, 960), Image.LANCZOS).save(
                args.preview, "JPEG", quality=QUALITY)
        print(f"wrote preview {args.preview} (1920x960)")


if __name__ == "__main__":
    main()