# The soak test: 20 minutes of a desktop in use

The soak test is the last step of the release gate (`scripts/release-gate.sh`,
lane "people"). It installs the release ISO, signs in, and then uses the desktop
for 20 minutes the way a person would, while it samples every process every 30
seconds. It fails the release on a memory leak, a process over its memory
budget, a service that died, a duplicate background process, a kernel oops or
OOM kill, a regression check that fails, or a desktop load that did not really
run.

Until 1.27 the soak was an idle hour. An idle desktop hides most of what goes
wrong on a real one, so 1.27 replaced it with a shorter soak under load (rhY,
2026-12-31: "make sure apps are being used during it so that you can check a
system under actual load as if a person was using it").

## How to run it

```
SOAK_MINUTES=20 bash scripts/vm/soak-gate.sh
```

| Variable | Default | Meaning |
|---|---|---|
| `SOAK_MINUTES` | 60 (the gate passes 20) | length of the sampled window |
| `SOAK_ISO` | `build/iso/spaced-linux-<VERSION>-amd64.iso`, else the published asset | the image under test |
| `SOAK_WORK_DIR` | the first directory with 20 GB free | VM disks, caches, the pulled guest records |
| `SOAK_VNC_PORT` | 127 | VNC display, so two soaks can run side by side |
| `SOAK_DESKTOP_LOAD` | 1 | 0 soaks an idle desktop (the pre-1.27 behaviour) |

Needs: KVM, QEMU, OVMF, `ippeveprinter` (CUPS), `xorriso`, `python3`, and for
the real-network part `avahi-browse` on the host. Exit code 0 = PASS, 1 = FAIL,
2 = could not run. The records land in `build/soak/<UTC stamp>-<ISO sha prefix>/`
with `build/soak/latest` pointing at the newest.

## What the rig is

- **The machine:** a QEMU/KVM guest with 4 GB of memory, 4 vCPUs, UEFI (OVMF),
  `virtio-vga` at 1280x800 without 3D (Compiz draws with Mesa's software
  renderer), an e1000 NIC on QEMU's user network, and a serial console the host
  drives (`scripts/vm/soak/serial-session.py`).
- **The install:** `scripts/vm/footprint/install.sh` does what Calamares does
  (300 MiB EFI + ext4 root, the whole squashfs, fstab, a `user`/`spaced` account
  with LightDM autologin). The installed image is cached per ISO checksum, and
  every soak boots a fresh overlay of it.
- **A host printer:** `ippeveprinter` on the host, reached at 10.0.2.2; the
  guest prints a page to it every five minutes (the cups-browsed leak of issue
  s1228s only shows under a print load).
- **The real network:** QEMU's user network lets the guest reach the LAN by
  address but not hear its broadcasts, so before the guest boots the host runs
  `avahi-browse` for `_ipp._tcp` (printers) and `_smb._tcp` (Samba hosts) and
  pushes the list into the guest (`/var/tmp/spaced-soak-network.conf`). A host
  with nothing on its LAN hands over an empty list and those checks do not
  apply.

## What the desktop load does

`scripts/vm/soak/guest-desktop-load.sh` runs as root in the guest and does
everything a person would do as the autologin user, inside that user's own
session (its `DISPLAY`, D-Bus and runtime directory, read from `mate-panel`).
Every action has a timeout (120 s, 300 s for Samba) and logs what it printed to
`actions.log`, so one stuck program costs one round, not the soak.

**Before the window starts** (the "prepare" step, up to 40 minutes):

- installs Brave from Flathub as a system app (`com.brave.Browser`, the browser
  Spaced Welcome offers) and Brutal Chess from the Devuan archive;
- shares a folder over Samba on the guest itself (`[soak]`, guest-writable);
- adds every real printer the host found as a driverless CUPS queue
  (`lpadmin -m everywhere`).

**Once per soak, in the background:**

- waits for the first-boot "Fresh install" snapshot to finish (its own state
  files under `/var/lib/spaced-linux/first-boot-snapshot/`) and checks that it
  exists (#574);
- takes a Timeshift snapshot of the system disk the way Spaced Update does
  (`timeshift --create --rsync --scripted --snapshot-device <root>`), finds it
  by the name Timeshift prints, and deletes it again; up to five tries a minute
  apart, each failed try recording its evidence. This step is reported, not
  required: on the soak rig a second snapshot after the first-boot one fails
  with "Backup location not mounted" (crhy/spaced#672); Spaced Update's restore
  points are proven by the undo-update gate on a real Calamares install;
- refreshes the package lists through the Spaced Update helper
  (`spaced-update-helper apt-refresh`).

**Every round** (about five minutes each):

1. Brave with rhY's websites (spacedlinux.com, rhydesk.com, rhyciv.com/.org,
   coinkitty.org, pencilbook.org, weedkipedia.org, thortontechs.com,
   openairships.com, supermox.me, voxaai.me, spacedos.org, github.com/crhy) open
   as tabs: each tab is activated, reloaded, and its page title read.
2. Brutal Chess plays a game, its Brutal engine against its Random player; a new
   game every six minutes.
3. Pluma: a sentence is typed into a notes file and saved.
4. A terminal job (`ls -lR /usr/share/doc`, `du -sh ~`).
5. Files: 40 files of 2 MB are made, copied locally through GVFS and checked
   against their SHA-256 sums, then copied to the Samba share and back through
   GVFS (what Caja's copy and paste does), checked again and deleted over Samba;
   the throughput is recorded.
6. An archive is made, listed, unpacked and checked with 7-Zip.
7. The regression checks below.
8. A theme switch to Spaced-Dark and back, through the setting Appearance changes.
9. The screen is locked and unlocked by typing the password, like a person.
10. A sound through the user's sound server and a desktop notification.
11. Caja browses a folder, Eye of MATE shows a wallpaper, the calculator sums.
12. A screenshot of the whole screen (640 px wide) for the report.

Every action logs one line to `workload.log`, for example
`site-ok https://spacedlinux.com/ | Spaced Linux`, `samba-copied 40 files round 2
81.1 MB/s` or `regress-FAIL panel-applets ...`.

## The regression checks

Each one re-creates, under load, a bug that shipped in an earlier build.

| Check | Bug it re-creates | Passes when |
|---|---|---|
| `panel-applets` | #601 applets stay 1 px wide; #594 an applet vanishes mid-session | every applet present at the start is still there; Menu, clock and volume are at least 16 px wide (read like `scripts/tests/panel-race/matrix-check.py`) |
| `theme-monitor` | #398 the theme monitor dies; #504 it spins a core | `spaced-theme-monitor` runs and used under 20 % of a core since the last round |
| `tray` | #513 the tray is gone after a program used its own D-Bus session | after `dbus-run-session notify-send`, the `_NET_SYSTEM_TRAY_S0` selection still has an owner (asked of Xlib) |
| `doc-portal` | #436 Flatpak apps cannot open files: the document portal is not mounted | `/run/user/<uid>/doc` is a FUSE mount in `/proc/mounts` |
| `desktop-icons` | #540 only the last copied file gets its icon; #412/#389/#406 new items land out of sight | five files copied to the desktop all get a Caja icon position inside the screen |
| `no-share-icon` | #442 opening a network folder creates a desktop icon | the desktop folder is unchanged after the Samba mount |
| `dock-theme` | #583/#606 Cairo-Dock not started by a dock theme or not closed after it | switching to Spaced-MacOS starts `cairo-dock`, switching back closes it |
| `samba-speed` | #363 SMB transfers far slower than they should be | 80 MB there and back over the loopback share at 5 MB/s or more |
| `logs-and-crashes` | #527 logs grow without a limit; #557 crash files fill the disk | `/var/log` grew under 50 MB and `/var/crash` gained nothing |
| `cjk-fonts` | #456 Asian text does not display | a font for Japanese is installed |
| `lock-picture` | #590 the lock screen has no picture | the lock screen picture file exists |
| `first-restore-point` | #574 the first restore point is never made | the first-boot snapshot finished |
| `real-printer` | #600/#591/#495 printing to network printers | each real printer's queue is enabled and takes a held job, which is then cancelled (nothing is printed) |
| `real-samba` | #432 Windows networking broken | each real Samba host lists its shares and one opens through GVFS as the user (read only; nothing is written) |

## How the verdict is decided

`scripts/vm/soak/analyze-soak.py` reads the pulled guest records and writes
`summary.txt` and `report.md`. The soak fails on any of:

- **Memory growth:** a process alive at the end whose resident set grew more
  than 20 MB on a 30-minute scale (least-squares fit over the window, less a
  two-minute warm-up), where the most recent third of the window agrees. Under
  the desktop load, the load's own programs (`brave*`, `chrome*`, `zypak*`,
  `brutalchess`) are listed but not judged, since a browser that opens pages is
  supposed to grow; every Spaced process is judged. **Compiz** has a 200 MB
  limit under the load: the soak VM draws with software GL, which keeps the
  textures of Brave's constantly redrawn pages in Compiz's own memory (94 MB on
  the 30-minute scale in a healthy run), while bigboy's hardware-rendered Compiz
  sat at 91 MB in total after eight days. The idle soak keeps 20 MB.
- **Budgets:** any process over its entry in `config/memory-budgets.txt`
  (Compiz: 600 MB).
- **Services:** a service in `config/soak-service-lifecycle.txt` that died.
- **Duplicates:** a singleton from `config/singleton-processes.txt` running twice.
- **Kernel:** an oops, a segfault, or an OOM kill in `dmesg`.
- **Regression checks:** any `regress-FAIL` line.
- **Proof of load:** fewer action lines than `config/soak-workload.txt` requires
  (for example 10 pages loaded, 2 chess games, 3 Samba round trips, the first
  restore point present). `require-if` lines apply only when the trigger
  happened (the real-network checks only when the host found such devices).

## The report

`report.md` (also inside `summary.txt`) has: an overview; one row per round
with its length, load average, free memory, swap, disk use, process count and
screenshot; every action with its count and requirement (failures flagged);
every regression check with its passes, failures and last detail; every website
with its loads, failures and page title; the real network found; Samba
throughput (min, median, max); the long jobs (Timeshift with its duration, the
update check, chess, Pluma, the terminal); the 20 largest processes at the end;
the last 40 lines the actions printed; and failed Timeshift tries.

## How the 1.27 soak was developed (and what it found)

The load was built and debugged on 2026-12-31 in seven soak runs against the
1.27 candidate ISO before it went into the gate. Each run's report showed what
to fix next:

| Run | What its report showed | What changed |
|---|---|---|
| v2 | only one round ran: window lookups "succeeded" with no window, then Engrampa blocked for 17 minutes | every action got a timeout; window lookups need a real window |
| v3 | Compiz +164 MB and Eye of MATE +143 MB; tray and doc-portal checks failed | Eye of MATE windows are closed (they piled up); the tray owner is asked of Xlib (GDK only sees its own windows); the portal is read from `/proc/mounts` (root cannot stat a user's FUSE mount) |
| v4 | no memory failures; Brave's titles all "Untitled" | Brave's first start under autologin sat behind GNOME Keyring's "Choose password for new keyring" dialog: Brave now starts with `--password-store=basic` |
| v5 | 48 pages loaded, every check passing; Compiz +94 MB | Compiz calibrated to the software-GL rig (above) |
| v6 | 4 load actions left | Brutal Chess's parser rejects "faile" (it is only in its help text); Engrampa's command line always opens dialogs, so archives use 7-Zip |
| v7 | everything passed except the soak's own Timeshift snapshot ("Backup location not mounted" after the first-boot snapshot) | that step became reported, not required, with its evidence in the report (crhy/spaced#672); a leftover Engrampa block removed |

Two findings matter beyond the soak:

- **Brave and autologin:** with autologin, no keyring is unlocked at login, so
  Brave's first start asks for a new keyring password. A person who signs in
  with a password never sees it.
- **Compiz on real hardware:** 91 MB after eight days on bigboy (12.26.3), so
  the soak VM's growth is software rendering, not a leak.
