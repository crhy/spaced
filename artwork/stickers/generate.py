#!/usr/bin/env python3
"""Regenerate the print-ready Spaced sticker masters and exports (issue #375).

Source artwork: the official flat Spaced logo that ships in the desktop,
overlays/usr/share/pixmaps/spaced.png (byte-identical to
overlays/usr/share/icons/hicolor/256x256/apps/spaced-icon.png), rhY License 1.0.
The logo disc is a true circle (least-squares fit of the source edge); the S is
traced from the source pixels, so every point of the masters derives from the
shipped logo - nothing is drawn from scratch.

Run:  python3 artwork/stickers/generate.py   (from anywhere)
Needs: rsvg-convert (librsvg2-bin) on PATH.
Writes: the three SVG masters next to this script and the PDF/PNG exports in
artwork/stickers/exports/.
"""
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
SOURCE_LOGO = ROOT / "overlays/usr/share/pixmaps/spaced.png"

DISC_FILL = "#15161b"
S_FILL = "#676669"
PAPER = "#ffffff"
CUT_GUIDE = "#ff00ff"
SAFE_GUIDE = "#00a2ff"

BLEED_MM = 2.0
TRACE_SIMPLIFY_EPS_PX = 1.5

# (name, finished width mm, finished height mm) - square/round use one number.
STICKERS = [
    ("round-50mm", 50.0, 50.0),
    ("square-50mm", 50.0, 50.0),
    ("badge-25x18mm", 25.0, 18.0),
]

# Clockwise 8-neighbourhood used by the boundary tracer: E, SE, S, SW, W, NW, N, NE.
_DIRS = [(1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0), (-1, -1), (0, -1), (1, -1)]


def trace_boundary(mask):
    """Moore-neighbour boundary trace of a simply-connected binary mask.

    Returns the list of boundary pixel coordinates; the last point sits next to
    the first, so the caller closes the loop.
    """
    height, width = mask.shape
    ys, xs = np.where(mask)
    if len(ys) == 0:
        raise SystemExit("source logo has no artwork pixels")
    start = (int(xs[ys == ys.min()].min()), int(ys.min()))
    contour = [start]
    current = start
    back_index = 6  # entered from the north; clockwise search starts at NE
    for _ in range(width * height):
        moved = False
        for step in range(1, 9):
            index = (back_index + step) % 8
            nx = current[0] + _DIRS[index][0]
            ny = current[1] + _DIRS[index][1]
            if 0 <= nx < width and 0 <= ny < height and mask[ny, nx]:
                back_index = _DIRS.index((current[0] - nx, current[1] - ny))
                current = (nx, ny)
                contour.append(current)
                moved = True
                break
        if not moved or current == start:
            break
    return contour


def _douglas_peucker(points, epsilon):
    """Iterative Douglas-Peucker simplification of an open polyline."""
    if len(points) < 3:
        return list(points)
    keep = [False] * len(points)
    keep[0] = keep[-1] = True
    stack = [(0, len(points) - 1)]
    while stack:
        first, last = stack.pop()
        if last <= first + 1:
            continue
        sx, sy = points[first]
        ex, ey = points[last]
        dx, dy = ex - sx, ey - sy
        length = (dx * dx + dy * dy) ** 0.5 or 1e-9
        worst, worst_index = 0.0, -1
        for i in range(first + 1, last):
            px, py = points[i]
            deviation = abs(dy * (px - sx) - dx * (py - sy)) / length
            if deviation > worst:
                worst, worst_index = deviation, i
        if worst > epsilon:
            keep[worst_index] = True
            stack.append((first, worst_index))
            stack.append((worst_index, last))
    return [p for p, k in zip(points, keep) if k]


def simplify_closed_loop(points, epsilon):
    """Douglas-Peucker on a closed contour, split at its two farthest points."""
    x0, y0 = points[0]
    split = max(range(len(points)), key=lambda i: (points[i][0] - x0) ** 2 + (points[i][1] - y0) ** 2)
    first_half = _douglas_peucker(points[: split + 1], epsilon)
    second_half = _douglas_peucker(points[split:] + [points[0]], epsilon)
    return first_half[:-1] + second_half[:-1]


def fmt(value):
    """Format a millimetre coordinate for the SVG without noise digits."""
    text = f"{value:.3f}".rstrip("0").rstrip(".")
    return text if text else "0"


def traced_s_path(centre, radius_px, points, target_centre, target_radius_mm):
    """Scale traced source-pixel S points into millimetre SVG coordinates."""
    cx, cy = centre
    scale = target_radius_mm / radius_px
    tx, ty = target_centre
    coords = [(tx + (x - cx) * scale, ty + (y - cy) * scale) for x, y in points]
    parts = [f"M{fmt(coords[0][0])} {fmt(coords[0][1])}"]
    parts += [f"L{fmt(x)} {fmt(y)}" for x, y in coords[1:]]
    parts.append("Z")
    return "".join(parts)


def circle_fit(alpha_mask):
    """Least-squares circle (Kasa fit) through the disc edge pixels."""
    interior = alpha_mask.astype(int)
    edge = (
        (interior - np.roll(interior, 1, 0))
        + (interior - np.roll(interior, -1, 0))
        + (interior - np.roll(interior, 1, 1))
        + (interior - np.roll(interior, -1, 1))
    )
    edge = (edge > 0) & alpha_mask
    ys, xs = np.where(edge)
    design = np.column_stack([xs, ys, np.ones(len(xs))])
    target = xs.astype(float) ** 2 + ys.astype(float) ** 2
    solution, *_ = np.linalg.lstsq(design, target, rcond=None)
    cx, cy = solution[0] / 2, solution[1] / 2
    radius = float(np.sqrt(solution[2] + cx * cx + cy * cy))
    return (cx, cy), radius


def master_svg(name, finished_w, finished_h, s_path, disc_radius_mm):
    """One editable master: artwork layer plus separate cut-line and safe guides."""
    canvas_w = finished_w + 2 * BLEED_MM
    canvas_h = finished_h + 2 * BLEED_MM
    centre_x, centre_y = canvas_w / 2, canvas_h / 2
    cut_x = BLEED_MM
    cut_y = BLEED_MM
    safe_x = 2 * BLEED_MM
    safe_y = 2 * BLEED_MM
    if name.startswith("round"):
        artwork = (
            f'    <circle cx="{fmt(centre_x)}" cy="{fmt(centre_y)}" '
            f'r="{fmt(disc_radius_mm)}" fill="{DISC_FILL}"/>\n'
            f'    <path d="{s_path}" fill="{S_FILL}"/>'
        )
        cut = f'    <circle cx="{fmt(centre_x)}" cy="{fmt(centre_y)}" r="{fmt(finished_w / 2)}"/>'
        safe = (
            f'    <circle cx="{fmt(centre_x)}" cy="{fmt(centre_y)}" '
            f'r="{fmt(finished_w / 2 - BLEED_MM)}"/>'
        )
        shape = "round"
    else:
        artwork = (
            f'    <rect x="0" y="0" width="{fmt(canvas_w)}" height="{fmt(canvas_h)}" fill="{PAPER}"/>\n'
            f'    <circle cx="{fmt(centre_x)}" cy="{fmt(centre_y)}" '
            f'r="{fmt(disc_radius_mm)}" fill="{DISC_FILL}"/>\n'
            f'    <path d="{s_path}" fill="{S_FILL}"/>'
        )
        cut = (
            f'    <rect x="{fmt(cut_x)}" y="{fmt(cut_y)}" '
            f'width="{fmt(finished_w)}" height="{fmt(finished_h)}"/>'
        )
        safe = (
            f'    <rect x="{fmt(safe_x)}" y="{fmt(safe_y)}" '
            f'width="{fmt(finished_w - 2 * BLEED_MM)}" height="{fmt(finished_h - 2 * BLEED_MM)}"/>'
        )
        shape = "square" if "square" in name else "laptop badge"
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" width="{fmt(canvas_w)}mm" height="{fmt(canvas_h)}mm" viewBox="0 0 {fmt(canvas_w)} {fmt(canvas_h)}">
  <!-- Spaced Linux {shape} sticker master - issue #375.
       Finished size {fmt(finished_w)} x {fmt(finished_h)} mm; 2 mm bleed (canvas
       {fmt(canvas_w)} x {fmt(canvas_h)} mm); the cut-line layer is the die line and
       the safe-margin layer keeps content 2 mm inside it. Colours are the official
       flat-logo neutrals (CMYK-safe, see README.md); the artwork is traced from
       overlays/usr/share/pixmaps/spaced.png, rhY License 1.0.
       Regenerate with: python3 artwork/stickers/generate.py -->
  <g id="artwork">
{artwork}
  </g>
  <g id="cut-line" fill="none" stroke="{CUT_GUIDE}" stroke-width="0.1">
{cut}
  </g>
  <g id="safe-margin" fill="none" stroke="{SAFE_GUIDE}" stroke-width="0.1" stroke-dasharray="1 0.8">
{safe}
  </g>
</svg>
"""


def export_svg(name, finished_w, finished_h, s_path, disc_radius_mm):
    """Upload-ready artwork only (no guides) on the bleed-size canvas."""
    canvas_w = finished_w + 2 * BLEED_MM
    canvas_h = finished_h + 2 * BLEED_MM
    centre_x, centre_y = canvas_w / 2, canvas_h / 2
    if name.startswith("round"):
        body = (
            f'  <circle cx="{fmt(centre_x)}" cy="{fmt(centre_y)}" '
            f'r="{fmt(disc_radius_mm)}" fill="{DISC_FILL}"/>\n'
            f'  <path d="{s_path}" fill="{S_FILL}"/>'
        )
    else:
        body = (
            f'  <rect x="0" y="0" width="{fmt(canvas_w)}" height="{fmt(canvas_h)}" fill="{PAPER}"/>\n'
            f'  <circle cx="{fmt(centre_x)}" cy="{fmt(centre_y)}" '
            f'r="{fmt(disc_radius_mm)}" fill="{DISC_FILL}"/>\n'
            f'  <path d="{s_path}" fill="{S_FILL}"/>'
        )
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" width="{fmt(canvas_w)}mm" height="{fmt(canvas_h)}mm" viewBox="0 0 {fmt(canvas_w)} {fmt(canvas_h)}">
  <!-- Exported for upload: artwork only, bleed size, no guide layers. -->
{body}
</svg>
"""


def main():
    image = np.array(Image.open(SOURCE_LOGO).convert("RGBA")).astype(int)
    alpha = image[:, :, 3] > 128
    luminance = image[:, :, :3].mean(axis=2)
    s_mask = alpha & (luminance > 60)
    (centre, radius) = circle_fit(alpha)
    s_points = simplify_closed_loop(trace_boundary(s_mask), TRACE_SIMPLIFY_EPS_PX)
    print(f"source logo: {SOURCE_LOGO.relative_to(ROOT)}")
    print(f"disc circle: centre=({centre[0]:.2f}, {centre[1]:.2f}) radius={radius:.2f}px")
    print(f"traced S: {len(s_points)} points after simplification")

    exports = HERE / "exports"
    exports.mkdir(exist_ok=True)
    for name, finished_w, finished_h in STICKERS:
        if name.startswith("round"):
            disc_radius_mm = (finished_w + 2 * BLEED_MM) / 2
        elif name.startswith("square"):
            disc_radius_mm = 22.0
        else:
            disc_radius_mm = 6.5
        s_path = traced_s_path(centre, radius, s_points,
                               ((finished_w + 2 * BLEED_MM) / 2, (finished_h + 2 * BLEED_MM) / 2),
                               disc_radius_mm)
        master = master_svg(name, finished_w, finished_h, s_path, disc_radius_mm)
        master_path = HERE / f"spaced-sticker-{name}.svg"
        master_path.write_text(master, encoding="utf-8")
        print(f"wrote {master_path.relative_to(ROOT)}")

        with tempfile.TemporaryDirectory() as tmp:
            export_path = Path(tmp) / f"spaced-sticker-{name}.svg"
            export_path.write_text(export_svg(name, finished_w, finished_h, s_path, disc_radius_mm),
                                   encoding="utf-8")
            for extension in ("pdf", "png"):
                target = exports / f"spaced-sticker-{name}.{extension}"
                command = ["rsvg-convert"]
                if extension == "pdf":
                    command += ["-f", "pdf"]
                else:
                    command += ["-d", "300", "-p", "300"]
                command += ["-o", str(target), str(export_path)]
                subprocess.run(command, check=True)
                print(f"wrote {target.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())