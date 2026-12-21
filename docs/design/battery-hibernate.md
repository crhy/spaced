# Battery and hibernation design (issue #447)

What Omarchy ships today, what Spaced can actually do with it, and the first
safe step. Spaced is Devuan + sysvinit + elogind: nothing here may use
systemd units, and every mechanism below works with elogind and sysvinit.

## 1. What Omarchy does

Sources (all in `omacom/omarchy`, branch `quattro`; the announcement is the
OmarchyUpdates post of 2026-12-01,
`https://x.com/OmarchyUpdates/status/2127700259271020841`):

### Battery visibility and charge limit — PR #20379, merged 2026-11-27

Merge commit `f7bdd8378e5e14463e4c5587e747feede409489c`, "Add sleep drain
visibility, battery health, and charge limit to power panel" (shipped in
4.6 RC2):

- `bin/omarchy-battery-status` — one CLI that reports charge, health
  (`energy_full / energy_full_design`, clamped to 100 %), power draw
  (sysfs `power_now`, else `current_now * voltage_now`), and the active
  charge limit. It treats sysfs `charge_control_end_threshold` as the ground
  truth and only falls back to UPower when no sysfs file exists, because
  UPower 1.91+ prints hwdb defaults (75 %/80 %) as an active limit even when
  `ChargeThresholdEnabled` is false. Spaced ships upower 1.91.5, so the same
  trap applies here.
- `bin/omarchy-battery-limit` — `status|on|off|once|toggle`, backed by
  UPower's `org.freedesktop.UPower.Device.EnableChargeThreshold` D-Bus method
  (passwordless for the active local session via upstream
  `org.freedesktop.upower.policy`). Covers Framework, ThinkPad, ASUS, Lenovo
  conservation mode, Dell and Apple Silicon firmware. "Once" charges to 100 %
  and re-arms the limit automatically (state file
  `top-up-once`, re-armed event-driven in
  `shell/plugins/services/battery/Service.qml`, zero polling).
- `default/systemd/system-sleep/omarchy-sleep-stats` — a pure-bash hook
  (<10 ms) that records pre/post battery energy and AMD S0ix residency across
  every suspend/hibernate into `/run/omarchy/last-sleep` and a capped 50-entry
  `/var/lib/omarchy/sleep-history.tsv`. It uses `CLOCK_BOOTTIME` (`/proc/uptime`)
  to survive NTP jumps, clamps 32-bit PMC counter wraps, ignores AC-plugged
  sleeps, and warns when an s2idle sleep stayed shallow (S0ix < 80 %). The
  panel shows "Last sleep 0.4%/h".
- `shell/plugins/panels/power/Panel.qml` + `Model.js` — the power panel UI:
  battery health, last-sleep drain, a `CHARGE LIMIT · 80%` toggle and
  "Top up to 100% once".
- Low battery: `bin/omarchy-battery-low` sends a toast and runs user hooks
  (`config/omarchy/hooks/battery-low.d`); `manual/05-mac-support.md` states
  automatic hibernation at critical battery exists (and is refused before it
  suspends when the FaceTime HD camera driver is loaded). The current tree has
  no built-in critical-battery action in logind — the same is true of elogind
  (see §2), so a distro must own that piece.

### Hibernation — setup is opt-in, one command

- `bin/omarchy-hibernation-setup` — creates a Btrfs `/swap` subvolume
  (`chattr +C`), a swap file sized to RAM (`btrfs filesystem mkswapfile`),
  adds it to `/etc/fstab` with `pri=0`, writes `resume=<device>
  resume_offset=<offset>` onto the boot-loader command line, adds the
  mkinitcpio `resume` hook, and enables `rtc_cmos.use_acpi_alarm=1` on s2idle
  machines (needed for suspend-then-hibernate wake). Refuses on Apple
  Silicon, when hibernation is disabled, or when the running kernel drops
  `disk` from `/sys/power/state` (lockdown, `nohibernate`, secretmem). The
  resume device is named by filesystem UUID, not kernel name, because kernel
  names follow probe order and can name a different disk after a reboot;
  `/dev/mapper/*` names (encrypted installs) are kept as-is.
- `bin/omarchy-hibernation-available` — `disk` in `/sys/power/state`, total
  non-zram swap larger than `/sys/power/image_size`, and the resume config
  present.
- `bin/omarchy-hibernation-encrypted` — every swap path must lead through a
  `crypt` mapping (LUKS), so a hibernation image never lands on unencrypted
  disk.
- `manual/37-system-sleep.md` — "Hibernation takes one command to set up";
  needs RAM-sized free space; works with systemd-boot or Limine; **not while
  Secure Boot is on**; not on Apple Silicon.
- `bin/omarchy-system hibernate` — manual hibernate from the menu;
  `bin/omarchy-hibernation-remove` undoes the setup.

## 2. What Spaced already has (verified on this machine and in this repo)

- **elogind 257.13-1+spaced11.26.4** (`dpkg -l elogind`; built by
  `scripts/iso/stage-elogind.sh`, `BASE_VERSION=257.13-1`, patches in
  `patches/elogind/`). The upstream 257.13 source confirms every mechanism
  Spaced needs is present:
  - `src/sleep/sleep.conf`: `HibernateDelaySec=`, `AllowHibernation=`,
    `AllowSuspendThenHibernate=`, `HibernateMode=platform shutdown`,
    `HibernateOnACPower=`, `SuspendEstimationSec=60min`.
  - `src/login/logind.conf.in`: `SleepOperation=`, `HandleLidSwitch=`,
    `HandlePowerKey=`, `IdleAction=` / `IdleActionSec=` — the man page
    (`man/logind.conf.xml`) lists `hibernate`, `hybrid-sleep`,
    `suspend-then-hibernate`, `sleep`, `lock` as valid actions.
  - `README.md`: `loginctl` has the `poweroff`, `reboot`, `suspend`,
    `hibernate`, `hybrid-sleep` and `suspend-then-hibernate` commands.
  - `src/sleep/sleep.c`: sleep is integrated in the elogind daemon (not a
    separate helper); it runs suspend hooks from `/usr/libexec/system-sleep`
    and `/etc/system-sleep`, estimates battery discharge per hour itself
    (`src/sleep/battery-capacity.c`), and drives suspend-then-hibernate with
    a `CLOCK_BOOTTIME_ALARM` timer and battery trip-point alarms.
  - There is **no critical-battery action** in elogind's logind.conf — same
    gap as systemd. Whoever wants "hibernate at 3 %" must own a watcher.
- Config lives in `/etc/elogind/logind.conf` + `logind.conf.d/`, and
  `/etc/elogind/sleep.conf` + `sleep.conf.d/` (all present on a real Spaced
  install; drop-ins override the main file by leading number).
- **upower 1.91.5** is installed (`dpkg -l upower`), and
  `mate-power-manager` is shipped (`config/packages.yaml`). busctl and
  loginctl are present.
- **initramfs-tools** (not mkinitcpio): `/usr/share/initramfs-tools/hooks/resume`
  exists and honours `RESUME=` from `/etc/initramfs-tools/conf.d/resume` and
  the kernel `resume=` parameter; it rejects zram and ephemeral (urandom-key)
  crypt swaps when auto-detecting.
- **GRUB**: the installed system uses `/etc/default/grub`
  (`overlays/etc/default/grub`) + `update-grub`;
  `overlays/usr/lib/spaced-linux/spaced-nvidia-helper` already edits
  `GRUB_CMDLINE_LINUX*` keys, which is the precedent for adding `resume=`.
- **Installer**: Calamares with the standard `partition` module (a swap
  partition is whatever the user chose; nothing auto-creates one), LUKS
  support with `cryptsetup-initramfs` and a crypttab guard
  (`overlays/etc/calamares/modules/spacedfstabguard`,
  `tests/test_calamares_encrypted_root.py`).
- This dev machine is itself Spaced 11.26.4: `/sys/power/state` is
  `freeze mem disk`, `image_size` is ~37 GiB, `mem_sleep` is `s2idle [deep]`,
  there is one 8 GiB swap file and **no battery** (desktop) — so the status
  tool must report "no battery" cleanly.

## 3. Spaced design

### 3.1 Hibernation readiness and setup (installer / setup step)

A future `spaced-hibernation-setup` (run post-install or from Settings, gated
on confirmation) does what Omarchy's setup does, translated to Spaced's stack:

1. **Refuse when the kernel says no**: `disk` must be in `/sys/power/state`
   and `/sys/power/image_size` must read. Lockdown or `nohibernate` drops
   `disk`; re-check at setup time, not only at install time.
2. **Refuse when Secure Boot is on** (Omarchy: hibernation "isn't available
   ... while Secure Boot is on"). Detect and tell the user plainly.
3. **Swap sized to RAM.** Prefer a swap partition the user created in
   Calamares (no `resume_offset` needed; `resume=UUID=<swap-uuid>`).
   Otherwise create a swap file on the root filesystem: RAM-sized, no holes
   (fallocate on ext4/xfs, `btrfs filesystem mkswapfile` on Btrfs, `dd` as
   the portable fallback), `chmod 600`, `mkswap`, fstab entry with `pri=0`.
   Total non-zram swap must be ≥ `image_size` (Omarchy's available check).
4. **Resume parameters.** `resume=UUID=<fs-uuid> resume_offset=<offset>` on
   the GRUB command line (`/etc/default/grub` + `update-grub`), never a bare
   kernel device name (probe-order bug Omarchy fixed with UUID naming). For a
   swap file, the offset comes from `filefrag -v` (ext4/xfs) or
   `btrfs inspect-internal map-swapfile` (Btrfs). On LUKS installs the resume
   device is the mapper name (`/dev/mapper/<root>`), which crypttab unlocks
   early in the initramfs — the same stable-name rule Omarchy keeps.
5. **initramfs**: the `resume` hook ships by default; add
   `/etc/initramfs-tools/conf.d/resume` with `RESUME=UUID=<swap-uuid>` (or
   `auto`) and run `update-initramfs -u -k all`.
6. **s2idle machines**: set `rtc_cmos.use_acpi_alarm=1` when
   `/sys/power/mem_sleep` offers s2idle, so the RTC alarm can wake the machine
   for suspend-then-hibernate (Omarchy does the same).
7. **Encrypted-swap guard**: before enabling, check every swap path leads
   through a crypt mapping (Omarchy's `omarchy-hibernation-encrypted`), so an
   image never lands unencrypted on disk. On a standard LUKS Spaced install
   the swap lives inside the encrypted root and passes this check.

### 3.2 Hibernation at critical battery (Spaced-owned watcher)

Neither elogind nor systemd has a critical-battery action, so Spaced owns a
small watcher (later step, `spaced-battery-watch`): reads
`/sys/class/power_supply/*/capacity` (inotify, no polling), and when the
level drops to the critical threshold (3 %) while discharging and hibernation
is ready, runs `loginctl hibernate`; with hibernation unavailable it falls
back to `loginctl suspend`. Runs inside the session (started from an
Xsession.d hook), respects elogind inhibitors by going through loginctl.
Configurable threshold later; the first version hardcodes 3 % and is opt-in
through Settings. Omarchy's equivalent surface is the battery-low toast plus
hooks (`bin/omarchy-battery-low`); the manual promises automatic critical
hibernation, and this is how Spaced delivers it without systemd.

### 3.3 Suspend-then-hibernate (elogind-native, opt-in)

Elogind 257.13 does this natively — no new code, only configuration:

- `/etc/elogind/sleep.conf.d/10-spaced.conf`: `HibernateDelaySec=30min`,
  `HibernateOnACPower=no` (battery only).
- `/etc/elogind/logind.conf.d/10-spaced.conf`: `SleepOperation=suspend-then-hibernate
  suspend` (lid/power key behaviour) or `IdleAction=suspend-then-hibernate`
  + `IdleActionSec=` for idle hibernation.
- elogind itself estimates the discharge rate and wakes on the trip point or
  timer (`src/sleep/sleep.c`), so no Spaced daemon is needed for this path.
- Settings exposes one toggle ("Hibernate instead of sleep when the lid is
  closed for a long time"); it writes the drop-ins and tells the user to
  reboot (elogind reads config at start).

### 3.4 Charge thresholds (steal Omarchy's 80 % limit)

- Read: sysfs `charge_control_end_threshold` /
  `charge_control_start_threshold` under the battery — ground truth, per
  Omarchy's UPower-1.91 bugfix. Spaced ships upower 1.91.5, so never trust
  `upower -i`'s printed thresholds while `ChargeThresholdEnabled` is false.
- Write (later step, `spaced-battery-limit on|off|once`): write sysfs where
  the file exists and is writable; otherwise call UPower's
  `EnableChargeThreshold` over D-Bus with busctl (passwordless for the active
  local session via upstream policy). "Once" keeps Omarchy's semantics:
  charge to 100 %, then re-arm the limit (state file under
  `/var/lib/spaced/battery` or the user's state dir; re-arm on reaching 100 %
  or unplugging).
- Supported firmware per Omarchy: Framework, ThinkPad, ASUS, Dell, Lenovo
  conservation mode, Apple Silicon. Spaced is x86-only today, so Apple
  Silicon is out of scope but the design keeps the door open.

### 3.5 Sleep-drain visibility (steal omarchy-sleep-stats)

Ship `spaced-sleep-stats` into `/usr/libexec/system-sleep/` (elogind runs
hooks from there and from `/etc/system-sleep`; the directory is installed by
the elogind package). Record pre/post energy (`energy_now`, or
`charge_now * voltage_min_design` for charge-based batteries) and
`CLOCK_BOOTTIME` elapsed across each suspend/hibernate into
`/run/spaced/last-sleep` and a capped `/var/lib/spaced/sleep-history.tsv`;
show "last sleep drain" in `spaced-battery-status` and later in the Settings
UI. S0ix residency is AMD-PMC-specific and optional; the shallow-sleep warning
only applies when it reads.

### 3.6 Settings UI

One plain dialog (`spaced-battery-settings`, GTK3, following the desktop
theme like every Spaced app): charge % and health, the 80 % charge-limit
toggle with "top up once", the hibernation toggle (runs the setup step), the
suspend-then-hibernate toggle, and a "last sleep drain" line. Every control
degrades to "this machine does not support that" using the read-only status
tool's report, so nothing is offered where the firmware or kernel says no.
Reachable from the battery applet's right-click menu and the menu system.

### 3.7 First safe step (this task): `spaced-battery-status`

Read-only bash tool at `overlays/usr/local/bin/spaced-battery-status`, no
writes anywhere, no D-Bus, no root needed. It reports:

- Battery: present/absent, capacity, status, health
  (`energy_full/energy_full_design`, clamped to 100 %; charge-based fallback
  `charge_full/charge_full_design`), and power draw when readable.
- Hibernation: kernel support (`disk` in `/sys/power/state`), `image_size`,
  total non-zram swap vs image size (enough / not enough / none), and whether
  resume is configured (`resume=` in `/proc/cmdline` or `RESUME=` in
  `/etc/initramfs-tools/conf.d/resume`).
- Charge thresholds: whether the sysfs files exist, the current end/start
  values, and whether a limit is active (0 < end < 100).
- elogind: configured `IdleAction`, `IdleActionSec`, `HandleLidSwitch`,
  `SleepOperation`, `HibernateDelaySec`, `AllowSuspendThenHibernate` from
  `/etc/elogind/logind.conf[.d]` and `/etc/elogind/sleep.conf[.d]` (drop-ins
  override the main file), marked "not set" when absent.
- Sleep mode (`s2idle`/`deep`) from `/sys/power/mem_sleep`.

Every path is overridable through `SPACED_ROOT` (default `/`) so the tests
build fake `/sys`, `/proc` and `/etc` trees — the same pattern Omarchy uses
(`OMARCHY_SYS_POWER_PATH`, `OMARCHY_SWAPS_PATH`) and Spaced's own test stubs
use. Output is stable `Key: value` lines that the future Settings UI can
parse.

## 4. Risks

- **Encrypted swap / LUKS**: the image is written to swap; on LUKS installs
  the mapper must be unlocked early (crypttab + cryptsetup-initramfs, already
  shipped) and `resume=` must name the mapper device. Refuse to enable
  hibernation when any swap path is unencrypted (Omarchy's guard).
- **Secure Boot**: Omarchy states hibernation does not work while Secure Boot
  is on; detect and refuse, with a plain explanation.
- **Kernel lockdown / `nohibernate`**: `disk` silently disappears from
  `/sys/power/state`; check at runtime, not only at install time.
- **Swap smaller than RAM**: the image will not fit; compare against
  `image_size` and report "not enough swap" instead of failing at hibernate
  time.
- **zram**: must be excluded from swap totals (Omarchy and initramfs-tools'
  resume hook both reject it).
- **Resume device naming**: kernel names follow probe order; always use
  filesystem UUID or the mapper name (Omarchy's rename fix).
- **Firmware charge limits**: only some laptops expose
  `charge_control_end_threshold` or UPower `ChargeThresholdSupported`; the UI
  must say "not supported on this machine" rather than fail silently.
- **Hardware hangs on hibernate** (Omarchy's FaceTime HD camera and Qualcomm
  DSP recovery hooks): no such hardware targets in Spaced today, but
  `/usr/libexec/system-sleep` hooks are the place such workarounds would go.
- **HibernateMode**: `platform` is faster but needs firmware support;
  elogind's default `platform shutdown` tries platform first — leave it.

## 5. Phasing

1. **This task**: design doc + read-only `spaced-battery-status` + tests
   with fake `/sys` and `/proc` trees.
2. `spaced-hibernation-setup` (swap + resume + GRUB + initramfs) with the
   encrypted and Secure Boot guards.
3. `spaced-battery-limit` (sysfs/UPower writer) + the Settings toggle.
4. `spaced-sleep-stats` hook + drain display.
5. `spaced-battery-watch` critical-battery hibernation + the
   suspend-then-hibernate drop-ins, both opt-in through Settings.

Nothing in this design adds a systemd unit; every mechanism runs under
elogind, sysvinit, GRUB and initramfs-tools as Spaced ships them.