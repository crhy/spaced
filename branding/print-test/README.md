# Spaced printer test page

rhY's "Weathered" metallic test page (2026-12-09), the source of the two pages
Spaced prints from Printers > Print Test Page:

- `Spaced_Print_Test_Weathered_Letter.svg` -> `overlays/usr/share/spaced-linux/print-test/spaced-testpage-letter.pdf`
- `Spaced_Print_Test_Weathered_A4.svg` -> `overlays/usr/share/spaced-linux/print-test/spaced-testpage-a4.pdf`
- `Spaced_Medallion_Weathered.png` - the medallion artwork used in both.

Edit the SVG in Inkscape and export it as PDF over the matching file. Both
sizes exist so the 100 mm ruler and the 20 mm square print true to size: CUPS
shrinks a page that is larger than the paper.

`/usr/share/cups/data/default-testpage.pdf` (diverted from cups-filters, #441)
is a link to `/var/lib/spaced-linux/default-testpage.pdf`, which
`/usr/lib/spaced-linux/spaced-testpage-select` points at the Letter or A4 page
from the system's paper size.
