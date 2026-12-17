# Spaced sticker print assets (issue #375)

Print-ready Spaced logo stickers in three cuts: round 50 mm, square 50 mm and
a 25 x 18 mm laptop badge (the common OS-badge size). Vendor, quantity and
cost are rhY's decision - nothing here has been ordered and no vendor is
picked.

## Files

Each cut has an editable SVG master (any SVG editor, e.g. Inkscape) and its
print exports in `exports/`:

| Master | PDF export (upload this) | PNG export (300 dpi proof) |
| --- | --- | --- |
| `spaced-sticker-round-50mm.svg` | `exports/spaced-sticker-round-50mm.pdf` | `exports/spaced-sticker-round-50mm.png` |
| `spaced-sticker-square-50mm.svg` | `exports/spaced-sticker-square-50mm.pdf` | `exports/spaced-sticker-square-50mm.png` |
| `spaced-sticker-badge-25x18mm.svg` | `exports/spaced-sticker-badge-25x18mm.pdf` | `exports/spaced-sticker-badge-25x18mm.png` |

`generate.py` rebuilds all of them from the shipped logo (see below); it needs
`rsvg-convert` (librsvg2-bin). `scripts/check.sh` verifies the exports exist
at the stated physical sizes.

## Sizes, bleed, cut and safe values (mm)

| Sticker | Finished (cut line) | Bleed canvas | Safe margin |
| --- | --- | --- | --- |
| Round | 50 mm diameter | 54 mm diameter (2 mm bleed) | 2 mm inside the cut line (46 mm diameter) |
| Square | 50 x 50 | 54 x 54 (2 mm bleed) | 2 mm inside the cut line (46 x 46) |
| Laptop badge | 25 x 18 | 29 x 22 (2 mm bleed) | 2 mm inside the cut line (21 x 14) |

Every SVG master carries three clearly named layers:

- `artwork` - the printed content, filled out to the bleed edge.
- `cut-line` - a magenta hairline on the finished (die) size.
- `safe-margin` - a dashed blue guide 2 mm inside the cut line; keep nothing
  important outside it.

The PDF and PNG exports contain the `artwork` layer only, at bleed size, so
they are upload-ready. The PNG pixel counts are the bleed canvas at 300 dpi:
54 mm = 638 x 638 px, 29 x 22 mm = 343 x 260 px (mm/25.4*300, rounded).

## Colours (CMYK-safe)

- Disc: `#15161b` - the official flat-logo near-black (slightly cool).
- S: `#676669` - the official flat-logo mid-grey (slightly cool).
- Paper background (square and badge): `#ffffff`.

All three colours are sampled from the shipped flat logo and are neutral
neighbours, so they convert to CMYK without a visible shift: the two greys stay
K-dominant under a normal grey-component-replacement conversion and the white
background is pure. The magenta/blue guide layers are never exported, so no
spot colours are involved. Contrast at print size: the S against the disc is
roughly 3:1, which reads fine at 50 mm and 25 mm (the badge disc is 13 mm).

## Artwork source and rights

The logo is traced from the official flat Spaced logo that ships in the
desktop: `overlays/usr/share/pixmaps/spaced.png` (byte-identical to
`overlays/usr/share/icons/hicolor/256x256/apps/spaced-icon.png`), under the
repository's rhY License 1.0 (`/LICENSE`). It carries the same circle and
stylized missing-S geometry as the metallic `branding/spaced-icon-fancy.png`
used on the website and README, flattened to printable neutrals; the disc is a
least-squares circle fit of the source edge and every S point is traced from
the source pixels, so no new art was drawn. Redistribution is allowed by the
license (share-alike): the public repository is the complete source for the
stickers, and the licence and this file stay with the assets.

## How to order (generic)

1. Pick any die-cut sticker printer - that choice, the quantity and the cost
   are rhY's; nothing is ordered yet.
2. Upload `exports/spaced-sticker-<name>.pdf` (vector, bleed size).
3. Select the matching die: round 50 mm, square 50 mm, or rectangle 25 x 18 mm.
4. If the printer offers a proof, inspect a physical proof before committing
   to a production quantity (per the issue #375 review).