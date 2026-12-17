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

The CUPS banner that prints the page is `/usr/share/cups/data/testprint`
(diverted from cups-filters, #495). It carries only `#PDF-BANNER` and
`Template default-testpage.pdf`: no `Show` line, because CUPS stamped the
printer and job fields as a monospace text block over the design - it covered
the end of section 02 and all of section 03, and the make-and-model line ran
off the right edge on a real printer. The page carries its own information,
so the overlay is off; do not add a `Show` line back without redesigning the
page around it.

## Regression gate

`scripts/printing-gate.sh` is the permanent printing regression gate (#495,
follow-up to #455). It runs a scratch CUPS instance with an `ippeveprinter`
driverless printer on a free port and proves the test page carries only the
Spaced template (Letter and A4, no overlay), that an unresolvable dnssd://
queue reports the stall and offers the IP fallback, that an unreachable
printer never leaves a job silently pending, that the paper default follows
the locale, and that plain-text and PDF jobs complete. Run it by hand:

```bash
bash scripts/printing-gate.sh
```

It needs no root and skips honestly (exit 0, one SKIP line) where CUPS,
`ippeveprinter`, poppler-utils or python3-cups are missing. `make release`
runs it as the `printing-gate` gate before the VM gates.
