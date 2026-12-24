# Compiz performance

Where Compiz 0.8.18 spends its time, what was fixed, and what is left. Measured 2026-12-23 on bigboy (Ryzen 7 7800X3D) with
bigboy's Compiz profile: 32 plugins plus ccp.

## Summary

- **Start-up was mostly wasted on metadata searches.** 64% of the instructions Compiz ran at start-up went into looking up
  option settings by searching each plugin's whole translated metadata file again, once per setting.
  `patches/compiz/0008-metadata-option-lookups.patch` finds each option once and reads its settings from there.
- **Result:** start-up work went from 2,767 to 1,295 million instructions (−53%). Compiz goes idle after 160-170 ms of CPU
  time instead of 260 ms, about 0.1 s sooner. Slower CPUs save proportionally more.
- **Nothing changed in behaviour:** all 1069 options, values and metadata, compared byte for byte between the two builds.
- **What is left** is parsing the plugins' metadata files (19% of the new total), GL set-up (driver-dependent) and small
  file lookups that cost a few milliseconds. Details and options below.

## How it was measured

Everything runs on a private, rootless Xorg with the dummy driver (`scripts/tests/panel-race/start-dummy-xorg.sh`), never on
the desktop in use, with bigboy's profile (`scripts/tests/panel-race/compiz-profile/`) and a private HOME and session bus per
run. The scripts are in `scripts/tests/compiz-perf/`.

- **Instructions** per function with callgrind (`profile-startup.sh`). Exact and repeatable, unlike timings. Each profile is
  taken after one earlier start, so the compizconfig cache is warm, as at every login after the first.
- **CPU time** until Compiz goes idle (no CPU growth for 1.5 s), read from `/proc` (`startup-cpu.sh`). The builds are
  started alternately, 8 rounds each, and the first round (cold cache) is left out.
- **File opens** with strace (`profile-startup.sh`, summarised by `open-summary.py`).
- **Equivalence:** `dump-options.sh` writes every option's value and metadata as the dbus plugin reports them. The stock
  build and the patched build give identical files.
- **Single lookups:** `xpath-lookups.c` times the old and the new XPath forms on the installed metadata files.

The dummy driver has no GPU, so GL runs on llvmpipe there. The GL numbers below are llvmpipe's, not radeonsi's.

## Start-up, warm cache

Instructions in millions, inclusive (a function's own work plus everything it calls):

| Work | Stock | With 0008 |
| --- | ---: | ---: |
| Setting up options (`initOptionFromMetadataPath`) | 1,778 (64%) | 307 |
| Parsing the plugins' metadata files (31 `xmlReadFile` calls) | 250 (9%) | 249 |
| Screen set-up (`addScreen`), of which GL context creation 161 | 308 (11%) | 297 |
| **Whole start-up** | **2,767** | **1,295** |
| CPU time until idle | 260 ms | 160-170 ms |

With a cold cache (the first start after plugins change), libcompizconfig also parses every metadata file to rebuild its
cache: the whole start-up went from 3,795 to 2,325 million instructions, and stock Compiz used 350-360 ms of CPU.

## Why the option lookups were slow

Each plugin's metadata is two XML documents: first one that Compiz builds from the plugin's option list (types and limits,
no defaults), then the installed file, which carries every translation of every description (`core.xml` is 442 KB with
3,603 translated strings; the 84 installed files are 6.6 MB).

`initOptionFromMetadataPath()` found an option with `/compiz/<plugin>/screen//option[@name="..."]` and then looked up each
of its settings (`default`, `min`, `max`, `precision`, `passive_grab`, `allowed`, ...) as `<that path>/<setting>`, searched
from the top of every document until one had it. The built document has no defaults, so nearly every lookup went on to
search the translated file. And libxml2 cannot shortcut `//option[...]` when it has a predicate: it first builds a list of
every node in the section, translations included. A search through a translated file took 60 to 260 µs, and Compiz ran
3,212 searches per start.

The patch finds the option's nodes in each document once and reads the settings below them, document by document in the
same order as before, so every result is the same. The searches that remain use `/descendant::option[...]`, which selects
the same nodes and runs about 3 times faster (`xpath-lookups.c`: 153.5 µs to 45.8 µs per lookup in `core.xml`'s display
section, 259.8 µs to 75.0 µs in `animation.xml`).

## What is left at start-up

| Item | Cost | Assessment |
| --- | --- | --- |
| Parsing the plugins' metadata files | 249 M instructions, 19% of the new total | Compiz parses each active plugin's file in full, with every translation, and uses the untranslated text only. ccsm and libcompizconfig read the same files for their translated texts, so stripping translations needs separate files for Compiz itself. Parsing with `XML_PARSE_NOBLANKS` would shrink the trees, but the parse itself stays. Not tried. |
| GL set-up | 161 M instructions on llvmpipe | Depends on the driver. On radeonsi it cannot be measured in the private X server, which has no GPU by design. |
| File lookups | 474 files opened, 222 failed lookups per start | compizconfig opens its two config files 36 times and looks for the missing `/etc/compizconfig/presets.ini` 28 times. libXcursor looks for each cursor theme in `~/.icons` and `/usr/share/icons` (92 misses). With a warm page cache these cost a few milliseconds in total, so they are not worth patching. |
| compizconfig cache rebuild | about 1,030 M instructions (cold start minus warm start) | Only on the first start after plugins change. |

## While running

The live Compiz on bigboy, 17 hours into a session with windows updating on screen: 130 ms of CPU per 10 s (1.3% of one
core) and 376 wake-ups per second. The main thread accounts for 360 of them, the refresh helper thread from
`0005-bounded-vblank-wait.patch` for 108 (one per frame painted; it sleeps on a condition variable between frames), and the
radeonsi threads for 36. Compiz repaints only what changes, so these numbers follow what is on screen. A fully idle screen
was not measured.

`isTopLevelWindow()` from `0006-core-unmanaged-reparented-windows.patch` adds one X round trip per window added and per
synthetic ConfigureNotify, and never runs while a window is dragged (see
[#601](https://github.com/crhy/spaced/blob/main/docs/dev/601-PANEL-APPLETS.md)).

## Upstream

The patch applies unchanged to compiz-core's master branch, whose `src/metadata.c` is the same as 0.8.18's. Branch
`faster-option-metadata` is ready to open as a merge request.

## Reproducing it

On a private display started with `scripts/tests/panel-race/start-dummy-xorg.sh 97`:

```
scripts/tests/compiz-perf/startup-cpu.sh 97 8 /path/to/stock/compiz /path/to/patched/compiz
scripts/tests/compiz-perf/dump-options.sh 97 /path/to/stock/compiz stock.txt
scripts/tests/compiz-perf/dump-options.sh 97 /path/to/patched/compiz patched.txt && cmp stock.txt patched.txt
scripts/tests/compiz-perf/profile-startup.sh 97 /path/to/patched/compiz patched
callgrind_annotate --inclusive=yes callgrind-patched.out | head -40
python3 scripts/tests/compiz-perf/open-summary.py strace-patched.out
gcc -O2 -o xpath-lookups scripts/tests/compiz-perf/xpath-lookups.c $(pkg-config --cflags --libs libxml-2.0)
./xpath-lookups /usr/share/compiz/core.xml core display
```

The dbus plugin must be in the profile for `dump-options.sh`; bigboy's profile has it.
