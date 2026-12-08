#!/usr/bin/python3
"""Measure the WCAG text/background contrast inside a screenshot region.

Usage: glass_contrast.py IMAGE X Y WIDTH HEIGHT

The background is the most common colour of the crop and the text is the pixel
farthest from it in WCAG terms, the same reading the Spaced Update contrast
test takes. Averaging a decile instead would mix the ink with the frosted
surface and understate the ratio whenever the text is a small part of the
crop. Exit status is 0 when the ratio reaches 4.5 and 1 below it.
"""

import math
import sys

from PIL import Image


def relative_luminance(rgb):
    channels = [value / 255 for value in rgb]
    channels = [value / 12.92 if value <= 0.04045
                else math.pow((value + 0.055) / 1.055, 2.4)
                for value in channels]
    return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2]


def contrast(first, second):
    light, dark = sorted((relative_luminance(first), relative_luminance(second)),
                          reverse=True)
    return (light + 0.05) / (dark + 0.05)


def measure_region(path, box):
    """Return (ratio, foreground, background) for an (x, y, x2, y2) crop."""
    image = Image.open(path).convert("RGB")
    raw = image.crop(box).tobytes()
    pixels = [tuple(raw[i:i + 3]) for i in range(0, len(raw), 3)]
    if not pixels:
        raise SystemExit(f"the crop {box} is empty")
    counts = {}
    for pixel in pixels:
        counts[pixel] = counts.get(pixel, 0) + 1
    background = max(counts, key=counts.get)
    text = max(pixels, key=lambda pixel: contrast(pixel, background))
    return contrast(text, background), text, background


def main(argv):
    if len(argv) != 5:
        print("usage: glass_contrast.py IMAGE X Y WIDTH HEIGHT", file=sys.stderr)
        return 2
    path = argv[0]
    x, y, width, height = (int(value) for value in argv[1:])
    ratio, foreground, background = measure_region(
        path, (x, y, x + width, y + height))
    print(f"{path} region {x},{y} {width}x{height}: "
          f"text {foreground} on background {background} -> {ratio:.2f}:1")
    return 0 if ratio >= 4.5 else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))