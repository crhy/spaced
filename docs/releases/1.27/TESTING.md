# How Spaced Linux 1.27 was tested

Everything here can be rerun from this repository. Methods are described in
[docs/dev/RELEASE-GATE.md](../../dev/RELEASE-GATE.md),
[docs/dev/SOAK-TEST.md](../../dev/SOAK-TEST.md) and
[docs/dev/VM-BENCHMARKS.md](../../dev/VM-BENCHMARKS.md). All VM tests ran on
bigboy (AMD Ryzen 7 7800X3D, 96 GB, Spaced 12.26.3, QEMU/KVM) unless noted.


## Release candidate 2 (January 2, 2027)

Commit `c15cc75e4a5915faf19016ee5c472b8ce8eed7af`, ISO SHA-256
`c2b00d315d036b20aa4fd7b69759f025e57c770afc4a9738df1be3a070713369`. Gate verdict
**PASS**, all 19 steps one at a time, on bigboy
([report](https://github.com/crhy/spaced/releases/download/v1.27/release-gate-report-rc2.md)).
An earlier image of the same day (`b63b33de`) failed one step, screen-fit-gate:
the key list of the Hyprland theme did not open with GTK 4 typelibs installed
(#680, fixed in `229b4131`).

Installed, `scripts/vm/bench/installed-bench.sh`, 3 starts each, taking turns on a
quiet host, medians ([raw rows](bench/rc2/results.tsv)):

| | 1.27 RC2 | 12.26.4 |
|---|---|---|
| ready: panel, Caja and Compiz running | **6.96 s** | 12.36 s |
| screen settled on the final desktop | **7.32 s** | 11.07 s |
| memory in use at 5 minutes | **768 MiB** | 1,218 MiB |
| processes | **186** | 209 |
| context switches per second, minutes 5–10 | **68.4** | 214.1 |
| a terminal opens in | **0.32 s** | 0.47 s |

The first candidate settled only after 14 s because of a popup (#677); that is
gone. 12.26.3 and 12.26.2 start as fast as 12.26.4, but their context switches
jump between about 100 and 4,100 per second from one start to the next, so no
single number describes them.

Live session, two starts: 805 MiB, 188 processes, 55 context switches per second.

Everything below describes the first candidate.

## The release build

| | |
|---|---|
| commit | `2e6d29789867e587c0a52277734055995bfbccd6` on `release/1.27` |
| ISO | `spaced-linux-1.27-amd64.iso`, SHA-256 `c185ba2d63b17f0755dbcc5aefe9904df39474d5fef838f005c6d3942331d482` |
| built and gated with | `SPACED_SUDO_PW=... make release VERSION=1.27` |
| gate report | `build/release-gate/1.27/report.md` (copied below) |

Gate verdict **PASS**, generated 2026-12-31 16:46 UTC. The steps ran one after
another (`SPACED_GATE_LANES=0`) on a host doing nothing else; see RELEASE-GATE.md
for why the parallel lanes were not used for this run.

| step | result |
|------|--------|
| check.sh (run 1) | PASS |
| check.sh (run 2) | PASS |
| printing-gate | PASS |
| screen-fit-gate | PASS |
| panel-logins | PASS |
| iso-smoke-kvm | PASS |
| iso-smoke-kvm-efi | PASS |
| live-checks | PASS |
| network-services-gate | PASS |
| published-upgrade-network-gate | PASS |
| reboot-loop | PASS |
| idle-duplicates-gate | PASS |
| install-encrypted | PASS |
| install-reuse-home | PASS |
| undo-update-gate | PASS |
| boot-fallback-gate | PASS |
| multiuser-gate | PASS |
| boot-streak (3 boots) | PASS |
| soak-gate (20 min, desktop in use) | PASS |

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

The gate's soak (`SOAK_MINUTES=20`) on the release ISO: **PASS**, no memory
growth, no budget overrun, no dead service, no duplicate singleton, no kernel
oops or OOM.

| | |
|---|---|
| window | 16:25:14 to 16:45:37 UTC, 7 rounds, 40 samples over 19.5 minutes |
| guest | 4 GB, 4 vCPUs; load average 3.8 to 6.5; free memory never under 1,869 MB |
| pages loaded in Brave | 88, none failed (13 sites, 6 or 7 loads each) |
| chess games | 4 |
| Samba round trips (80 MB) | 7; min 42.2, median 68.9, max 75.5 MB/s |
| other actions | 6 or 7 each of Pluma saves, local copies, archives, Caja, Eye of MATE, calculator, sounds, notifications, theme switches, lock/unlock |
| real network | the Brother HL-L2480DW (192.168.88.175) and two Samba hosts found and used |
| regression checks | all 14 passed every time they ran (panel applets, theme monitor, tray, document portal, desktop icons, no share icon, dock theme, Samba speed, logs and crashes, CJK fonts, lock picture, first restore point, real printer, real Samba) |
| largest Spaced processes at the end | Compiz 221 MB (budget 600), Xorg 135 MB |
| log growth | `/var/log` +328 KB, no crash files |

Two things in the report are known and did not count against the verdict:

- `timeshift-missing`: the soak's own second Timeshift snapshot failed on the
  rig, as in every earlier run ([#672](https://github.com/crhy/spaced/issues/672));
  the first restore point itself was made (`first-restore-point` passed).
- The page titles in the report's website table are shifted by one tab (each
  site shows its neighbour's title): a bug in how the report pairs tabs with
  sites, not in Brave or the pages. Every load succeeded.

## Benchmarks

Live session on the release ISO (`scripts/vm/bench`, same rig as the published
numbers; two runs, host busy with the gate, so boot times are not used):

| | 1.27 | 1.27 preview |
|---|---|---|
| memory used at idle | 803 to 808 MiB | 895 MiB |
| processes | 187 to 189 | 208 |
| idle CPU | 0.0 % | |

The context-switch rate (54.7/s) was measured on a loaded host and will be
remeasured on a quiet one. 

### Installed: 1.27 against 12.26.4

`bash scripts/vm/bench/installed-bench.sh 5 1.27=DISK 12.26.4=DISK`, 2026-12-31,
5 rounds, the two systems taking turns. 1.27's disk is the one the gate's
multi-user check leaves behind; 12.26.4's is a Calamares install of the
published 12.26.4 ISO. Median (range) of 5 boots each:

| | 1.27 | 12.26.4 | |
|---|---|---|---|
| ready: panel, Caja and Compiz running | **6.97 s** (6.93–7.59) | 12.37 s (12.37–12.38) | 5.4 s sooner |
| memory in use at 5 minutes | **761 MiB** (757–768) | 1,223 MiB (1,211–1,228) | 462 MiB less |
| processes | **188** (186–188) | 208 (207–208) | 20 fewer |
| context switches per second, minutes 5–10 | **68.6** (68.4–71.3) | 214.6 (207.4–222.8) | 3.1x quieter |
| busy CPU, minutes 5–10 | **0.06 %** (0.04–0.14) | 0.13 % (0.09–0.44) | |
| a terminal opens in | **0.31 s** (0.28–0.32) | 0.47 s (0.45–0.48) | |
| screen settled on the final desktop | 14.06 s (13.82–14.35) | **11.32 s** (10.81–12.06) | 2.7 s later |

The last row is the one where 1.27 is behind: the desktop is up sooner, but
something on screen still changes until about 14 s (the frame the clock stops
on is the one that matches the desktop 20 s after it was ready). What changes is
being traced from a frame-by-frame recording.

**What changes on screen until 14 s:** NetworkManager's "Connection
Established" popup. 1.27's desktop is up before the wired connection finishes,
so nm-applet is already running and announces it; 12.26.4's desktop came after
the connection, so it never did ([#677](https://github.com/crhy/spaced/issues/677)).

### The website's boot figure

The website's installed chart times power on to the first frame with the
wallpaper and the panel (median of 5). Read the same way from five frame
recordings of 1.27 (`scripts/website/record-boot-video.sh`, 20 frames a second,
2026-12-31): 7.90, 7.90, 7.60, 7.89, 7.85 s, **median 7.89 s** (the 1.27
preview: 10.26 s). The recordings use `virtio-vga` at 1920x1080 where the
website's rig used plain VGA (QEMU shows plain VGA's screen as black once X
starts at that size).

Two notes on the run: the host's Strata coding agent resumed for part of the
batch (the rounds alternate, so both systems saw the same host), and the first
start failed because the terminal probe looked for the window by its title,
which 1.27's shell changes at once; it now finds it by its process
(`3c08d6b7`). Raw rows: [bench/results.tsv](bench/results.tsv), [bench/summary.txt](bench/summary.txt).

## Issues

Closed for 1.27 with their evidence on each issue: #610, #619, #643, #644,
#646–#652, #654, #657, #659, #660, #662, #663, #666, #667, #669, #670, #645.
Moved to 1.27.1: #641 (idle memory is 761 MiB against a 750 MiB target; its
boot, 100-boot and 50-rollback goals are met), #658 (OCR, recording and
pickers). Moved to 2.27: #304. Still open: #598 (battery life needs the
laptop). Found during the release and filed for 1.27.1: #672, #674–#679.
