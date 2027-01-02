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

    bash scripts/vm/bench/installed-bench.sh 5 \
        1.27=build/vm-tests/multiuser/spaced-linux-1.27-amd64/disk.qcow2 \
        12.26.4=DISK 12.26.3=DISK

Five rounds, the systems take turns. Each DISK is an installed system whose user
`tester` has signed in once; the gate's multi-user check leaves one for the new
release. Keep the disk of every release for the next one. Method and terms:
[VM-BENCHMARKS.md](VM-BENCHMARKS.md).

Copy `results.tsv` and `summary.txt` to `docs/releases/$V/bench/`, then draw the
chart for the announcement:

    python3 scripts/website/release-compare-chart.py docs/releases/$V/bench/summary.txt \
        $V 12.26.4 docs/releases/$V/bench/compare
    for t in light dark; do rsvg-convert -z 2 -o docs/releases/$V/bench/compare-$t.png \
        docs/releases/$V/bench/compare-$t.svg; done

## 2. Spaced against other distros (the website's chart)

`scripts/vm/bench/live-compare.py`, see [VM-BENCHMARKS.md](VM-BENCHMARKS.md).
Measure the new Spaced and at least one other distro again. If the other one
lands where it was, the older numbers of the rest still hold and the page says
when each was measured. If not, measure all of them again. The values go to
`website/assets/bench/`, one JSON file per date, named in `website/benchmarks.js`.

Rules: medians, never the best run. Show where Spaced is behind, too. Name the
machine and the date. Never call a preview build by the release's name.

## 3. Screenshots of all themes (about half an hour)

    bash scripts/vm/qemu/website-theme-shots.sh "$ISO"

Every theme goes to `website/assets/themes/theme-<id>.webp`. One theme again:
add its id. Look at every picture at full size before committing: right icons,
right panel, no notification, no half-drawn window.

## 4. The theme video (about 20 minutes)

    python3 scripts/website/record-theme-video.py "$ISO" build/theme-video

Every theme in a real session: the desktop, a zoom into the icons, the Brhysk
menu, and along the panel, with Compiz's Enhanced Zoom (Shift + Super + wheel).
`SPACED_VIDEO_GL=1` draws with the host's graphics card and is smoother. One
theme as a trial: add its id. `report.txt` has the frame rate of every clip and
each step that did not work. Watch the whole video before publishing.

## 5. The boot video

    bash scripts/website/record-boot-video.sh DISK build/boot-video

DISK as in step 1. The seconds on screen are real, so the host must be quiet.

## 6. Publish

- Files under `website/assets/` are cached for a year: **a changed picture or
  video needs a new file name** (`-take2`, a date), and the pages must name it.
- Put the numbers in `docs/releases/$V/TESTING.md`, `release-notes.md` and the
  website's text at the same time. Search for the old number afterwards.
- The website goes live from `main`. Look at it on a phone and a wide screen.
