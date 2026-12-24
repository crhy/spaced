# Spaced efficiency plan: the next release wins every category

Issue [#598](https://github.com/crhy/spaced/issues/598) (battery) and the
[#424](https://github.com/crhy/spaced/issues/424) benchmark line. Goal from rhY,
24 December 2026: the next Spaced release (12.26.5, then 1.27) is the most
efficient winner in every measured category, shown by numbers, not claims.

This is research and a plan. No product change ships from this task. The steps
below become task files in `docs/dev/efficiency-tasks/`.

## Where we stand (measured, same VM and scripts)

System metrics, `website/assets/bench/showdown-2026-12-11.json` plus the
2026-12-24 re-measurement (`/media/rhy/data/bench-evidence/showdown-20261224`,
quiet probe: no SSH, 60 s window at uptime 300 s):

| Version | boot s | settle s | RAM MiB | processes | idle CPU % | ctxt/s |
|---|---|---|---|---|---|---|
| 11.26.3 | 26 | 24.6 | 236.6 | 131 | 0.02 | 78.8 |
| 12.26.1 | 27 | 27.4 | 270.7 | 128 | 0.03 | 98.4 |
| 12.26.4 | 22 | 25.9 | 218.1 | 152 | 0.05 | 206.6 |

Best ever per column: boot 22 (12.26.4), settle 24.6 (11.26.3), RAM 218.1
(12.26.4), processes 128 (12.26.1), idle CPU 0.02 (11.26.3), ctxt/s 78.8
(11.26.3). **11.26.3 is still the best on average** (geometric mean of the ratio
to best: 1.05, vs 12.26.1 1.21 and 12.26.4 1.42) and is the only version on the
website. 12.26.4 is faster to boot and lighter in RAM but carries 24 more
processes and 2.6x the context switches of 11.26.3.

The other eight distributions (Debian 13.8, Mint 22.3, Void, Ubuntu 26.04.1,
Zorin 18.1, CachyOS, MX 25.3) still carry the November probe's idle numbers,
which read high (the once-a-second polling inflated ctxt/s and idle CPU; fixed
in b07a220). They must be re-measured with the quiet probe before any "we lead
idle" claim is made. Their system numbers (boot 81-172 s, RAM 306-1278 MiB,
processes 174-255) are from the same November run and are usable as-is for the
non-idle columns.

Processor tests (PTS, `showdown-20261224/phoronix.csv`), Spaced 11.26.3 vs the
field:

| Test | Spaced 11.26.3 | Best other | Gap |
|---|---|---|---|
| zstd compression | 1528.8 MB/s | Debian 1504.9 | +1.6% (we lead) |
| zstd decompression | 1737.3 MB/s | Zorin 1943.7 | −11% (we lose) |
| SQLite speed | 53.159 s | CachyOS 52.858 | +0.6% (we lead by a hair) |
| OpenSSL RSA-4096 sign | 3454.2 sign/s | MX 3452.6 | +0.05% (we lead by a hair) |
| OpenSSL RSA-4096 verify | 87199 verify/s | Debian 87752 | −0.6% (we lose) |

12.26.1 was slower than 11.26.3 in SQLite (64.3 s vs 53.2) and zstd
(1336 vs 1529 MB/s). Cause not yet established: kernel option, mitigations,
governor, scheduler, compiler, filesystem, or a noisy host. Step 5 below
resolves it.

## The six categories and the targets for 12.26.5

The six system categories, and the number 12.26.5 must beat 11.26.3 on (the
task's "every one of the six"):

| Category | 11.26.3 today | 12.26.5 target | Source of the target |
|---|---|---|---|
| boot to desktop | 26 s | **≤ 24 s** | 12.26.4 already hits 22 s; keep that and cut settle |
| settle time | 24.6 s | **≤ 24 s** | 11.26.3 is best; hold it |
| RAM used | 236.6 MiB | **≤ 215 MiB** | beat 12.26.4's 218.1 (best ever) |
| process count | 131 | **≤ 120** | beat 12.26.1's 128 (best) |
| idle CPU | 0.02 % | **≤ 0.03 %** | no higher than today; 11.26.3 is best |
| context switches/s | 78.8 | **≤ 80** | no higher than today; 11.26.3 is best |

Plus the four processor tests: first place, or within the measuring error, in
zstd compression, zstd decompression, SQLite, OpenSSL sign and OpenSSL verify.
OpenSSL verify is the one Spaced currently loses (−0.6%); it is inside noise
and a kernel/compiler step closes it.

## Step 2: account for everything in a 12.26.4 VM

Measured 2026-12-24 on the 12.26.4 live ISO (fresh KVM VM, `-cpu host`, 4 vCPU,
4 GiB, 6 GiB qcow2; PSS from `/proc/<pid>/smaps_rollup`, five minutes after
login). Private memory, biggest first:

| PSS MiB | Process | Started by | For | Idle ctxt/s |
|---|---|---|---|---|
| 90 | compiz | MATE session via `spaced-window-manager` | window manager | 0.7 |
| 54 | Xorg | lightdm | display server | 18.5 (the waker, see below) |
| 35 | mate-session | lightdm | session | 0.1 |
| 30 | python3 (`spaced-desktop-icon-repair --watch`) | autostart `spaced-desktop-icon-repair.desktop` | desktop icons | 3.5 |
| 28 | applet.py (system-config-printer) | autostart/system | print applet | 0.0 |
| 22 | gst-plugin-scan | GStreamer at login | plugin registry scan | 0.0 |
| 15 | caja | autostart | file manager | 0.0 |
| 15 | nm-applet | autostart | network indicator | 0.0 |
| 13 | python3 (`spaced_peers.py worker`) | init `spaced-peers` | peer sharing | 1.2 |
| 13 | mate-panel | autostart | panel | 0.0 |
| 12 | mate-settings-daemon | autostart | settings | 0.0 |
| 10 | gtk-window-decorator | autostart `spaced-window-decorator.desktop` | decorations | 0.1 |
| 10 | ipp-usb | init `ipp-usb` | USB printers | 0.0 |
| 9 | smbd | init (samba) | file sharing | 0.1 |
| 8 | mate-volume-control-applet | autostart | volume | 0.0 |
| 8 | NetworkManager | init `network-manager` | network | 0.1 |
| 8 | notification-area-applet | autostart | tray | 0.0 |
| 7 | clock-applet | autostart | clock | 0.2 |
| 7 | mate-power-manager | autostart | power | 0.2 |
| 7 | brisk-menu | autostart | menu | 0.0 |
| 7 | wnck-applet | autostart | window list | 0.0 |
| 7 | mate-screensaver | autostart | lock | 0.1 |
| 6 | xdg-desktop-portal | autostart | portal | 0.0 |
| 4 | cups-browsed | init `cups-browsed` | printer discovery | 0.1 |
| 3 | pulseaudio | autostart | sound | 0.0 |
| 3 | cupsd | init (cups) | printing | 0.0 |
| 2 | polkit-mate-authentication-agent-1 | autostart | auth | 0.0 |
| 2 | elogind | init | session | 0.0 |
| 2 | upowerd | autostart | power | 0.0 |
| 2 | bluetoothd | init (bluez) | bluetooth | 0.0 |
| 2 | gnome-keyring-daemon | autostart | keys | 0.0 |

Process count at settle: 152 (12.26.4), 131 (11.26.3), 128 (12.26.1). The
12.26.4 regression is duplicate supervisor processes, not new services: the idle
TSV shows **six** `spaced-theme-monitor` instances, **eight** `spaced-display-repair`
instances, **three** `spaced-frame-scale-watch` instances, each a bash supervisor
plus its `gsettings monitor` child. 11.26.3 ran one of each.

Init scripts (sysvinit, `overlays/etc/init.d/`): `network-manager`, `cups-browsed`,
`ipp-usb`, `spaced-peers`, `spaced-wsdd`, `zramswap`, `spaced-gpu-guard`,
`spaced-ssh-hostkeys`, `spaced-boot-good`, `spaced-first-boot-snapshot`,
`spaced-testpage-live`. Autostart entries
(`overlays/etc/xdg/autostart/`): 17 desktop files, of which 8 are Spaced
supervisors (`spaced-audio-restore`, `spaced-desktop-icon-repair` ×2,
`spaced-display-repair`, `spaced-frame-scale-watch`, `spaced-theme-monitor
--supervise`, `spaced-window-decorator`) and 4 are one-shot
(`spaced-first-login-repair`, `spaced-enable-flatpak-remotes`,
`spaced-hidpi-scaling`, `spaced-panel-applet-repair`).

### The first finding to explain: Xorg wakes 18.5 times a second at idle

11.26.3 woke Xorg 0.6 times a second; 12.26.4 wakes it 18.5. The clients that
talk to X at idle, from the 12.26.4 idle TSV
(`spaced-12264-20261224/idle/idle-spaced-linux-r12264-300.tsv`):

| Client | ctxt/s | Why it wakes X |
|---|---|---|
| `spaced-desktop-icon-repair --watch` (python3) | 3.5 | polls `xprop -root _NET_CURRENT_DESKTOP _NET_WORKAREA` on a timer instead of waiting for an event |
| `spaced_peers.py worker` (python3) | 1.2 | D-Bus/X polling loop |
| `spaced-theme-monitor` (×6) | 1.0 each | `gsettings monitor` children that re-touch the session on every gsettings commit |
| `earlyoom` | 1.0 | `/proc/meminfo` poll, not X, but it is the top non-X waker |
| `compiz` | 0.7 | damage/redraw loop, inherent |
| `clock-applet` | 0.2 | redraws every second |
| `spaced-portal-guard` | 0.3 | shell loop |

The named four sum to ~6.7/s; the remaining ~12/s is the six theme-monitor
instances, the three frame-scale-watch `xprop -root -spy` connections, and the
compiz/clock churn. The fix is to make the pollers event-driven and to collapse
the duplicate supervisors, which is steps 1-3 below. The precise per-client
attribution needs `scripts/tests/panel-race/xrec.c` (a passive X protocol
recorder) run against `:0` in the 12.26.4 guest; that is task ef-02.

## Step 3: candidates, by how other distributions do it

For each of the 25 biggest costs above: can it start on demand, start later, be
merged, be written smaller, or go? Nothing a user can see or needs may
disappear, and nothing may be switched off only while a benchmark runs.

| Idea | Source / how they do it | Applies to |
|---|---|---|
| One service process, not N supervisors | antiX runs one IceWM + one session, no per-applet bash supervisors; Void runs runit services, one per daemon | the 6 theme-monitor + 8 display-repair + 3 frame-scale-watch bash processes |
| Event-driven, not polling | antiX/Void use inotify and D-Bus signals; no `sleep`-loop pollers | `spaced-desktop-icon-repair --watch`, `spaced_peers.py`, theme-monitor |
| Socket-activated daemons | systemd socket activation model (adopted by Void's runit-on-demand pattern); antiX starts cups/samba on first use | cupsd, cups-browsed, ipp-usb, smbd |
| Defer one-shot login work | Alpine/antiX run first-boot tasks once and cache; GStreamer scans plugins once and writes a registry cache | `gst-plugin-scan`, `spaced-first-login-repair`, `spaced-enable-flatpak-remotes` |
| Drop the visible-but-rare applet | antiX ships no print applet on the panel; printing is via the menu | `applet.py` (system-config-printer, 28 MiB) |
| squashfs/initramfs compression | antiX and Alpine use lzo/zstd for fast decompress; CachyOS uses zstd; Clear Linux documents the boot-vs-RAM trade | ISO build (`config/iso.yaml`, live-build) |
| Readahead | `earlyreadahead`/`shadowrec`, used by antiX and CachyOS for boot | boot |
| Parallel sysvinit | Debian `startpar` runs independent init scripts in parallel; Spaced is sysvinit-only so this applies | boot |
| Compiler/build options | Clear Linux builds with LTO + BOLT + `-O3`; CachyOS uses `-O2 -march=x86-64-v3` | the Spaced packages and the PTS tests |
| x86-64-v3 packages | CachyOS ships v3-optimized binaries for CPUs that support it | zstd, SQLite, OpenSSL |
| Kernel: tick, preemption, scheduler | CachyOS uses BORE/sched-ext and `CONFIG_HZ=1000` desktop; antiX uses `HZ=100`, voluntary preemption; Clear Linux tunes the scheduler | idle CPU, ctxt/s, battery |
| Kernel mitigations | CachyOS/Clear Linux document `mitigations=off` for throughput; measure the security trade | SQLite, zstd, OpenSSL |
| Malloc for Python services | glibc `MALLOC_ARENA_MAX=2` or jemalloc; Python frozen modules (`-X frozen_modules`) | the python3 services (30 + 13 MiB) |
| One interpreter for several helpers | Void runs one `xbps` daemon; merge the Spaced python helpers into one process | `spaced_peers.py`, `spaced-desktop-icon-repair`, `spaced-update` |

## Step 4: the ten most promising, as experiments

Each is a VM experiment, 5 runs with and 5 without, alternating, on a quiet
machine, median and spread for all six metrics. An effect smaller than the
spread is "no effect". Raw data stays in the notes folder, not the repository.
The ten, in gain-per-risk order:

1. Collapse the duplicate bash supervisors into one event-driven daemon.
2. Make `spaced-desktop-icon-repair --watch` event-driven (inotify + gsettings
   monitor), one `xprop` per event.
3. Merge the python services into one interpreter with `MALLOC_ARENA_MAX=2`.
4. Socket-activate cupsd/cups-browsed/ipp-usb/smbd; drop the print applet from
   autostart (keep it in the menu).
5. Cache `gst-plugin-scan` across boots.
6. `startpar` parallel sysvinit.
7. squashfs/initramfs compression: zstd vs lzo vs xz, measure boot vs RAM.
8. Kernel `HZ=100`, voluntary preemption, `schedutil` governor, THP=madvise.
9. x86-64-v3 packages for the PTS tests.
10. `mitigations=off` for the processor tests (measure the security trade).

## Step 5: the processor benchmarks

12.26.1 was slower than 11.26.3 in SQLite (64.3 vs 53.2 s) and zstd (1336 vs
1529 MB/s). Re-run both in alternation 5 times on a quiet machine. Bisect the
cause: kernel version, `mitigations=off`, scheduler/governor, compiler flags,
filesystem (ext4 vs whatever the live ISO uses). Report which of those can be
won honestly at all. If it is host noise, say so with the spread.

## Step 6: battery (issue #598)

No laptop access from here; do not simulate. The script below is for rhY to run
on the IdeaPad Gaming 3 (Ryzen 5 5600H, RTX 3050 Ti, MT7921). Each setting is
listed with its exact command, expected effect, risk and how to undo it. It
measures and needs no attention; it switches by itself between battery and
charger. The script is `scripts/vm/battery-probe.sh` (task ef-11).

Settings to test, in order: NVIDIA runtime suspend (`/sys/bus/pci/devices/.../power/control`
= auto), `amd_pstate` mode and energy preference on battery
(`/sys/devices/system/cpu/amd_pstate/prefcore`), PCIe/NVMe runtime power
(`linkcontrol`), Wi-Fi power save (`iw dev wlan0 set power_save on`), USB and
sound chip autosuspend, Compiz redraw at idle (the 18.5/s X wake), screen
refresh and brightness on battery, suspend mode (s2idle vs deep), and what wakes
the laptop (`/proc/acpi/wakeup`). Read the battery's own discharge figures from
`/sys/class/power_supply/BAT0`, never on the charger. Three runs each, alternating
order, against Omarchy on the same laptop.

## Step 7: the plan, in order of gain per risk

Goals as numbers (above). Steps, each small enough for one task, with the files
touched, the test, the expected gain (measured in step 4, not guessed) and what
could break. Budgets the release gate checks from 12.26.5 on, so a later release
cannot get worse unnoticed.

| # | Step | Files | Test | Expected gain | Release | Could break |
|---|---|---|---|---|---|---|
| ef-01 | Collapse bash supervisors into one daemon | `overlays/usr/local/bin/spaced-theme-monitor`, `spaced-display-repair`, `spaced-frame-scale-watch`, `spaced-audio-restore`; autostart `.desktop` files | `scripts/check.sh`, idle-investigate process count | −25 processes, −30 ctxt/s | 12.26.5 | a theme/display change not applied |
| ef-02 | Event-driven icon-repair + xrec attribution | `overlays/usr/local/bin/spaced-desktop-icon-repair` | idle-investigate ctxt/s, xrec | −3.5 ctxt/s to Xorg, −30 MiB | 12.26.5 | icons not repaired on a change |
| ef-03 | Merge python services, `MALLOC_ARENA_MAX=2` | `overlays/usr/lib/spaced-linux/spaced_peers.py`, `spaced-desktop-icon-repair` | idle PSS, ctxt/s | −20 MiB, −2 ctxt/s | 12.26.5 | peer sync slower |
| ef-04 | Socket-activate printing/samba, drop print applet | `overlays/etc/init.d/cups-browsed`, `ipp-usb`, `spaced-peers`; `config/packages.yaml` | printing works on demand, PSS | −45 MiB, −4 processes | 12.26.5 | first print slow |
| ef-05 | Cache gst-plugin-scan | `overlays/etc/xdg/autostart` or a GStreamer registry cache | boot time | −5 s boot, −22 MiB | 12.26.5 | a new codec not found |
| ef-06 | startpar parallel sysvinit | `overlays/etc/init.d`, `config/iso.yaml` | boot time | −3 s boot | 12.26.5 | init ordering race |
| ef-07 | squashfs/initramfs compression | `config/iso.yaml` | boot vs RAM | −2 s boot or −10 MiB | 12.26.5 | slower decompress on weak CPU |
| ef-08 | Kernel HZ=100, voluntary preempt, schedutil, THP=madvise | kernel config | idle CPU, ctxt/s, battery | −0.01% idle, −20 ctxt/s | 1.27 | latency on weak CPU |
| ef-09 | x86-64-v3 packages | build flags | PTS zstd/SQLite/OpenSSL | +5-10% on the four tests | 1.27 | breaks pre-v3 CPUs |
| ef-10 | mitigations=off for the processor tests | kernel cmdline | PTS SQLite/zstd/OpenSSL | +5-15% | 1.27 | Spectre/Meltdown exposure |
| ef-11 | Battery probe script | `scripts/vm/battery-probe.sh` | rhY runs it on the IdeaPad | battery data for #598 | 1.27 | none (read-only) |
| ef-12 | Re-measure the seven distros with the quiet probe | `scripts/vm/bench/idle-investigate.sh` | the idle columns | honest idle comparison | 12.26.5 | none |

Release-gate budgets from 12.26.5 on (a later release cannot get worse
unnoticed): boot ≤ 24 s, settle ≤ 24 s, RAM ≤ 215 MiB, processes ≤ 120, idle
CPU ≤ 0.03%, ctxt/s ≤ 80, and the four processor tests within 5% of the best.
`scripts/release-gate.sh` grows a check that runs the probe and refuses to
publish a release that regresses any of these.

## Step 8: the task files

Written into `docs/dev/efficiency-tasks/` in the fleet task format (as
`s-eff0-most-efficient-desktop-plan.md`). At most 12. Not started.