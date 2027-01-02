# Release media: benchmarks, screenshots, theme video

How the numbers and pictures of a release are made, in the order to do it.
Everything comes from the **final release ISO**, after its gate says PASS: a
new ISO makes older pictures and numbers wrong.

## Before you start

- The host does nothing else: no build, no gate, no Strata. Look at `uptime`.
  Pause the Strata fleet with `~/strata-fleet/HOLD` and `HOLD.keep`, and unload
  its model; it takes half the memory.
- 60 GB free for the VM disks.
- One step at a time. Several scripts use the same SSH ports (2232 to 2251).

`V` is the version, `ISO` is `build/iso/spaced-linux-$V-amd64.iso`.

## 1. Spaced against older Spaced (about 11 minutes per start)

**Measure only the new release.** The older ones do not change: take their
numbers from `docs/releases/<version>/bench/` (12.26.2 to 12.26.4:
`docs/releases/1.27/bench/rc2/results.tsv`).

    bash scripts/vm/bench/installed-bench.sh 3 \
        $V=build/vm-tests/multiuser/spaced-linux-$V-amd64/disk.qcow2

The gate's multi-user check leaves that disk behind. Three starts are enough
when they agree; 1.27's were within 1 % on time, memory and processes. Measure
an old release again only when the rig changed (host, QEMU, VM settings, the
benchmark script) and then say so. Method and terms:
[VM-BENCHMARKS.md](VM-BENCHMARKS.md).

Copy `results.tsv` and `summary.txt` to `docs/releases/$V/bench/` so that the
next release can use them, then draw the chart for the announcement:

    python3 scripts/website/release-compare-chart.py docs/releases/$V/bench/summary.txt \
        $V 12.26.4 docs/releases/$V/bench/compare
    for t in light dark; do rsvg-convert -z 2 -o docs/releases/$V/bench/compare-$t.png \
        docs/releases/$V/bench/compare-$t.svg; done

## 2. Spaced against other distros (the website's chart)

`scripts/vm/bench/live-compare.py`, see [VM-BENCHMARKS.md](VM-BENCHMARKS.md).
Measure only the new Spaced; the other distros keep their
numbers, each with the date it was measured. Measure a distro again when it has
a new release worth showing. The values go to
`website/assets/bench/`, one JSON file per date, named in `website/benchmarks.js`.

Rules: medians, never the best run. Show where Spaced is behind, too. Name the
machine and the date. Never call a preview build by the release's name.

## 3. Screenshots of all themes (about half an hour)

    bash scripts/vm/qemu/website-theme-shots.sh "$ISO"

Every theme goes to `website/assets/themes/theme-<id>.webp`, the name the pages
use; change the `?v=` date in `website/index.html` and `website/themes.html` so
that browsers load the new one, and delete the `.png` copies. One theme again:
add its id. From late December to mid January set
`SPACED_SHOTS_DATE="2027-01-27 10:10"` (and `SPACED_VIDEO_DATE` for the video):
Cairo-Dock greets with "Happy new year" in every new dock. Look at every picture at full size before committing: right icons,
right panel, no notification, no half-drawn window.

## 4. The theme video (about 20 minutes)

    python3 scripts/website/record-theme-video.py "$ISO" build/theme-video

Every theme in a real session: the desktop, a zoom into the icons, the Brhysk
menu, and along the panel, with Compiz's Enhanced Zoom (Shift + Super + wheel).
One theme as a trial: add its id. `report.txt` has the frame rate of every clip and
each step that did not work. Watch the whole video before publishing: every
theme, one picture every two seconds is enough to see a fault.

The full film goes to the release as `spaced-linux-$V-themes.mp4` (and to
YouTube). The website has a limit of 5 MB for everything, so it gets a short
one: 1.3 s of the desktop, 1.4 s of the icons and 1.7 s of the menu per theme
(from second 0.2, 2.9 and 8.6 of each clip), 960 pixels wide, 20 frames a
second, `-c:v libx264 -crf 37 -preset veryslow`.

## 5. The boot video

    bash scripts/website/record-boot-video.sh DISK build/boot-video

DISK as in step 1. The seconds on screen are real, so the host must be quiet.
For the website: `-vf scale=960:-2 -crf 30 -preset veryslow`.

## 6. Publish

- Files under `website/assets/` are cached for a year: **a changed picture needs a
  new `?v=` date, a changed video a new file name** (`-take2`) in the pages.
- Put the numbers in `docs/releases/$V/TESTING.md`, `release-notes.md` and the
  website's text at the same time. Search for the old number afterwards.
- The website goes live from `main`. Look at it on a phone and a wide screen.
