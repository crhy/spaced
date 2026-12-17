# Printing coverage: what every Spaced install can print to (issue #495)

Working note for task s1228q (2026-12-17). Inventory measured on the reference
machine (rhY's Devuan Ceres workstation) and from the package archive the ISO
is built from (deb.devuan.org/merged ceres); sizes are `Installed-Size` in the
ceres archive as of 2026-12-17. The gate that keeps this honest is
`scripts/printing-gate.sh` cases f-i plus `scripts/check.sh`.

## What a Spaced install could print to before this task

The CUPS backends present, and the package that puts each one there
(`dpkg -S` measured):

| Backend | Ships in | Present before? |
|---|---|---|
| usb, lpd, snmp, socket, dnssd | cups (`backend-available/`, hardlinked into `backend/` by its postinst from the debconf default `lpd, socket, usb, snmp, dnssd`; `mdns` is a hardlink of dnssd) | yes |
| ipp, ipps, http, https, testfile | cups-daemon (a cups Depends) | yes |
| beh, cups-brf, parallel, serial, driverless-fax | cups-filters | yes |
| driverless | cups-filters-core-drivers (a cups-filters Depends) | yes |
| implicitclass | cups-browsed | yes |
| smb | smbclient (symlink to /usr/bin/smbspool; network group) | yes |

So every backend a Spaced queue can name existed. What did not exist:

- **ipp-usb** - not installed. It is a *Recommends* of cups-daemon, and the
  ISO build runs with `--apt-recommends false` (live-build/auto/config), so
  Recommends never reach the image. Without it, a USB-only IPP/AirPrint
  printer (the 2020s norm for USB-connected HP/Lexmark/Brother/Canon/Pantum/
  Xerox) has no path at all: the usb backend needs a driver or PPD, and the
  driverless backend only speaks IPP over a network or an ipp-usb bridge.
- **Every driver package** - no printer-driver-*, no hplip, no gutenprint, no
  foomatic. A legacy USB or LPD printer (the vast second-hand installed base:
  older HP/Brother/Canon/Epson/Samsung) had no driver to select. system-
  config-printer could only offer driverless and the generic cups-filters PPDs.

The Spaced layer that already worked: cups-browsed auto-creates queues for
LAN IPP/mDNS printers, spaced-configure-printing enables supported LAN IPP
queues, and the s1228i/n/o fixes cover the driverless test page, the dnssd
stall report and the locale paper default.

## Debian and Linux Mint defaults (the comparison the task asks for)

- Debian has no task named `task-print-service`; the tasksel printing task is
  **task-print-server** (verified in the Debian/Devuan archive): Depends
  cups, cups-client, cups-bsd; Recommends **foomatic-db-engine,
  printer-driver-all, hplip, hp-ppd, openprinting-ppds**. With recommends
  enabled, `printer-driver-all` (a metapackage) pulls 20 driver packages:
  brlaser, c2050, c2esp, cjet, dymo, escpr, foo2zjs, fujixerox, gutenprint,
  hpcups, indexbraille, m2300w, min12xxw, oki, pnm2ppa, postscript-hp,
  ptouch, pxljr, sag-gdi, splix.
- **Linux Mint 21+/22** (user guide + the community driver tutorial, edited
  2026-02-03): driverless printing is standard since Mint 21; **ipp-usb is
  installed by default**; **hplip is "already installed by default"**;
  cups-browsed is present (removing it is Mint's documented way to stop
  auto-created queues); the per-manufacturer driver list is essentially the
  printer-driver-all recommends.

Spaced before this task matched neither: no ipp-usb, no hplip, no drivers.

## What this task adds to the printing group

Each addition is a Debian package (free), justified by the printer class it
covers; the seven `printer-driver-*` names are the mainstream subset of
`printer-driver-all`'s recommends:

| Package | Installed-Size | Printer class it covers |
|---|---|---|
| ipp-usb | 7.0 MiB | USB-only IPP/AirPrint printers of the 2020s (Mint default; cups-daemon Recommend the ISO build excludes). Ships a systemd unit + udev rule only, so the image starts it through `overlays/etc/init.d/ipp-usb` (standalone mode), shipped by spaced-mate-default-settings and enabled at boot for images and upgrades. |
| hplip (+hplip-data, libsane chain) | ~53.5 MiB | HP, the most common printer brand: the only complete HP solution (GDI/host-based models via hpmud + hp-plugin firmware, hp-setup tools, HP MFP scanning). Debian task-print-server recommends it; Mint installs it by default. |
| printer-driver-hpcups (+libhpmud0) | 2.5 MiB | HP LaserJet/JetAll PCL printing. |
| printer-driver-postscript-hp | 1.9 MiB | HP PostScript laser models. |
| printer-driver-gutenprint (+libs) | 9.8 MiB | Legacy and photo inkjets (Canon/Epson/Lexmark/Sony/Olympus...) - the broadest legacy driver set. |
| printer-driver-brlaser | 93 KiB | Brother laser GDI (HL/DCP/MFC). |
| printer-driver-splix | 186 KiB | Samsung/Capsel/Xerox SPL lasers. |
| printer-driver-escpr | 573 KiB | Epson ESC/P-R inkjets. |
| printer-driver-foo2zjs (+common) | 3.2 MiB | ZjStream budget MFPs (Samsung/HP/Lexmark/Kyocera/Brother/Dell). |

Measured ISO cost (`apt-get -s install` of the whole set on the reference
machine, 2026-12-17): 32 newly installed packages, 80,714 KiB (~78.8 MiB) -
of which the hplip chain is ~53.5 MiB (hplip-data 10.4, libsane1 13.3,
libsane-common 6.5, fonts-dejavu-extra 6.6, libsnmp 7.6, python3-reportlab
3.5...). A bare image additionally pulls python3-pil (2.7 MiB) and
fonts-urw-base35 (15.2 MiB) through python3-reportlab's Depends if they are
not already present, so the real image delta is closer to ~97 MiB. The
eight cups-stack packages in the simulation are upgrades the image already
carries. #488's rule was about giant *metapackages*; hplip is a real suite,
and the delta is recorded here so it can be rejected with one line if rhY
wants it leaner - dropping hplip alone removes ~54 MiB and leaves HP printing
covered by hpcups.

## Deliberate omissions (and the escape hatch)

- **printer-driver-all** (metapackage, 8 KiB): with `--apt-recommends false`
  it installs nothing by itself; the seven mainstream drivers are named
  explicitly above, which is what the metapackage would recommend.
- **foomatic-db** (12.5 MiB), **foomatic-db-compressed-ppds** (0.7 MiB),
  **foomatic-db-engine** (0.8 MiB), **openprinting-ppds** (8.2 MiB - one
  8.35 MB driver-finder script): the legacy long tail. `sudo apt install
  foomatic-db-compressed-ppds foomatic-db-engine openprinting-ppds` covers
  it on demand.
- The other 13 printer-driver-all recommends (c2050, c2esp, cjet, dymo,
  fujixerox, indexbraille, m2300w, min12xxw, oki, pnm2ppa, ptouch, pxljr,
  sag-gdi): niche/legacy classes (label printers, braille embossers, specific
  old models), all `apt install`-able.
- **hpijs** (removed from Debian years ago; hpcups replaced it) and **hp-ppd**
  (0.3 MiB legacy package, superseded by printer-driver-postscript-hp from
  the hplip source).

## How each class prints on Spaced now

| Printer | Path |
|---|---|
| Modern AirPrint/IPP network printer (2015+) | driverless: cups-browsed auto-queue, ipp:// and dnssd:// (gate cases a/b) |
| USB-only IPP/AirPrint printer | ipp-usb serves it as an IPP printer at boot (new; gate case g asserts the wiring) |
| HP (any class) | hplip + hpcups + postscript-hp (new) |
| Brother / Samsung laser | brlaser / splix (new); newer models driverless |
| Epson ESC/P-R inkjet | escpr (new) |
| Legacy photo inkjet | gutenprint (new) |
| ZjStream budget MFP | foo2zjs (new) |
| Generic PCL/PostScript printer | pxlmono.ppd (cups-filters, existing) - gate case h prints the test page through it to a real PXL/UCL stream |
| Raw network printer (port 9100) | socket:// backend (existing) - gate case i delivers the job to a local listener |
| LPD printer | lpd backend (existing) |
| SMB-shared printer | smb backend via smbclient (existing) |

The PPD filter chain (gate cases h/i) needs ghostscript, which the image
already guarantees: cups-filters Depends on it, and gstopxl/gstoraster drive
`gs` measured directly.

## Verification

`bash scripts/check.sh && bash scripts/printing-gate.sh && test -s
docs/notes/printing-coverage.md` - the gate's new cases: f (every expected
backend present and executable), g (ipp-usb in the image set with a sysvinit
start path; the installed-system check runs where the package is present), h
(PPD file: queue renders the test page to PXL), i (socket:// queue delivers
the job to a local listener). Both were green twice on 2026-12-17.