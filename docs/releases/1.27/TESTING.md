# How Spaced Linux 1.27 was tested

Everything here can be rerun from this repository. Methods are described in
[docs/dev/RELEASE-GATE.md](../../dev/RELEASE-GATE.md),
[docs/dev/SOAK-TEST.md](../../dev/SOAK-TEST.md) and
[docs/dev/VM-BENCHMARKS.md](../../dev/VM-BENCHMARKS.md). All VM tests ran on
bigboy (AMD Ryzen 7 7800X3D, 96 GB, Spaced 12.26.3, QEMU/KVM) unless noted.

## The release build

| | |
|---|---|
| commit | `GATE_COMMIT` on `release/1.27` |
| ISO | `spaced-linux-1.27-amd64.iso`, SHA-256 `GATE_ISO_SHA256` |
| built and gated with | `SPACED_SUDO_PW=... make release VERSION=1.27` |
| gate report | `build/release-gate/1.27/report.md` (copied below) |

GATE_REPORT_TABLE

## Beyond the gate

These are the long versions of the gate's short runs, plus measurements, run on
the 1.27 candidate ISO (`67ca9546…`, commit `360e415c`, the same system the
release was built from apart from the Compiz rebuild and test-only changes):

| Test | Result | Command | Issue |
|---|---|---|---|
| 100 boots in a row of one installed system | **100 / 100**; reboot to panel median 14 s, p95 26 s, worst 41 s (host also running the gate) | `bash scripts/vm/qemu/installed-boot-streak.sh DISK 100` | [#659](https://github.com/crhy/spaced/issues/659) |
| the streak fails on a bad boot | boot 1 PASS, boot 2 FAIL (terminal made unrunnable), exit 1 | `SPACED_STREAK_BREAK_AT=2 bash scripts/vm/qemu/installed-boot-streak.sh DISK 3` | #659 |
| 50 update/undo cycles, then an interrupted update undone | **50 / 50**, interrupted undo PASS; ~3 min per cycle; 1,099 packages and every home file identical each time | `SPACED_UNDO_CYCLES=50 bash scripts/vm/qemu/undo-update-gate.sh ISO` | [#660](https://github.com/crhy/spaced/issues/660) |
| multi-user | **19 / 19** (12.26.4 for comparison: 16 / 19; it lacks the #669 Users app and new accounts' pinned apps) | `bash scripts/vm/qemu/multiuser-gate.sh ISO` | [#669](https://github.com/crhy/spaced/issues/669), [#670](https://github.com/crhy/spaced/issues/670) |
| live reboots from the MATE menu | 61 / 61 (stopped there to free memory for the gate) | `SPACED_REBOOT_TRIGGER=desktop bash scripts/vm/qemu/reboot-loop.sh ISO 100` | #409 |
| lock, blank, unlock: Compiz, Xorg, mate-screensaver | quieter locked and after unlock than before (Compiz 3.9 → 0.8 switches/s, Xorg 6.3 → 0.9, mate-screensaver 4.1 → 0.2); Compiz memory flat (148.7 → 146.7 MiB) | `bash scripts/vm/bench/lock-idle-trace.sh DISK 180` | [#645](https://github.com/crhy/spaced/issues/645) |
| Bazaar installs for all users | Calculator from Bazaar's Install button lands in the system installation, user installation empty (1.27 live VM) | see [#670](https://github.com/crhy/spaced/issues/670) | #670 |

`DISK` is the installed disk the multi-user gate leaves behind
(`build/vm-tests/multiuser/<iso-name>/disk.qcow2`).

## The soak

SOAK_RESULTS

## Benchmarks

BENCH_RESULTS

## Issues

Closed for 1.27 with their evidence on each issue: #619, #644, #646–#652,
#654, #659, #660, #662, #663, #666, #667, #669, #670, #645. Moved: #658 (OCR,
recording and pickers) to 1.27.1, #304 to 2.27. Still open: #641, #657 and #610
(see Benchmarks), #643 (the installed benchmark exists; its full paired run is
in Benchmarks), #598 (battery life needs the laptop).
