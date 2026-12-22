# Boot benchmark: Spaced Linux 12.26.2 cold boot to idle desktop

Issue #490. Spaced Linux 12.26.2 was measured on the same QEMU/KVM rig and
with the same footprint as issue #487: a fresh offline UEFI installation into
a 2 vCPU / 2 GiB RAM / 24 GiB virtio disk guest with a 1280x800 VirtIO
display, booted from the installed disk with the installation media detached.
The rig scripts live in `scripts/vm/boot/`.

The headline number is the host epoch from just before QEMU starts — power on,
including the OVMF firmware and the shipped 5 s GRUB menu — to the arrival of
the guest-side desktop-ready marker on the serial console: a rig-only inittab
sysinit hook that waits for the autologin `mate-session` process and prints
`SPACED-BOOT-MARKER uptime=<s> epoch=<s>`. The guest's own `/proc/uptime` at
that marker is published alongside it. Five cold boots were measured — each a
full power cycle of the same installed disk — and the median is reported.
Disclosed deviation: the instrumented boots replace the shipped quiet boot
with `loglevel=7 console=ttyS0,115200` for the stage log.

Raw per-run samples, the exact seconds, the ISO SHA-256, the median boot's
stage timeline and the rig provenance are committed in
[`boot.json`](../../../boot.json).

## Results

| Metric | Spaced Linux 12.26.2 |
| --- | --- |
| Cold boot, power on to signed-in idle desktop | 19.569 s (median of 5; range 19.481–19.631 s) |
| Guest uptime at the desktop-ready marker | 12.820 s (range 12.740–12.870 s) |

Per-run raw samples (host power-on to desktop / guest uptime at the marker):
19.579 / 12.830, 19.569 / 12.820, 19.481 / 12.740, 19.631 / 12.870,
19.548 / 12.820 seconds. All five boots ran the installed system from git rev
`7f6490f` built from the tagged ISO (SHA-256
`fb3a66e27b0c122c6b7a783e17d6426e1336d2a7da5f7494b66445c9aa70de0b`); a sixth
verify boot preceded the counted runs (19.59 s host, 12.85 s guest uptime).
The footprint task (#487) measured 19.74 s median over three fresh installs —
consistent with this benchmark within noise.

## Where the time goes

The median boot's stage timeline (27 milestones, host clock laid over the raw
serial capture) in [`boot.json`](../../../boot.json):

- 0 → 6.561 s: OVMF firmware and the shipped 5 s GRUB menu, then kernel start.
- 6.561 → 8.350 s: kernel start, initramfs, switch to the real root.
- 8.395 → 18.605 s: the rcS runlevel. `udevadm settle` ("Waiting for /dev to
  be fully populated") holds the runlevel for ~10 s; the last udev worker is
  `/usr/lib/udev/hwclock-set` on `rtc0`, which fails with exit code 1 at guest
  uptime 12.03 s. The guest also logs
  `clocksource: Watchdog remote CPU 1 read timed out` at 3.3 s — vCPU
  starvation on a host under load during the measurement window.
- 18.6 → 19.07 s: the remaining rcS steps and the runlevel 2 services
  (rsyslogd, anacron, chrony, cron, dbus, bluetooth, avahi, cups-browsed,
  lightdm, smbd).
- 19.073 → 19.569 s: smbd start to the desktop-ready marker (autologin MATE
  session).

Top five slowest stages of the median boot:

1. 10.087 s — rcS: hotplug events synthesized → keyboard layout set (the
   udev settle stage above).
2. 6.561 s — power on → kernel start (OVMF firmware + the shipped GRUB menu).
3. 0.953 s — initramfs runs → switch to real root.
4. 0.836 s — kernel start → initramfs runs.
5. 0.496 s — smbd → desktop-ready marker.

## ErdOS comparison

ErdOS publishes no boot number on its benchmarks page
([erd.sh/guide/2/benchmarks.html](https://erd.sh/guide/2/benchmarks.html)) —
say it plainly: there is nothing there to compare against. The only
boot-like figure is `desktop_ready_uptime_seconds` in their raw data
([erd.sh/footprint.json](https://erd.sh/footprint.json)): Frigate 2.1 =
21.6 s, Bison 1.1.0 = 21.72 s, Frigate 2.0 = 18.07 s. No methodology note
accompanies that field; their rig is documented as Secure Boot enforced with
a 1.5-core host CPU quota on QEMU 11.1.3. A strict comparison is therefore
not possible, and no ErdOS figure is invented here. Directionally: read as
guest uptime, Spaced's 12.820 s sits below all three ErdOS builds; read as
host power-on, Spaced's 19.569 s sits below Frigate 2.1 and Bison but above
Frigate 2.0. ErdOS's rig is handicapped by Secure Boot and the CPU quota —
which, if anything, favours Spaced's numbers.

## Follow-ups (recorded, not fixed here)

1. The 10.087 s rcS udev-settle stage is the top boot cost. The next step is
   to time `/usr/lib/udev/hwclock-set` directly in the guest and decide
   whether the rule belongs in a VM install at all (it failed with exit code
   1 here); the watchdog timeout points at host CPU contention as a second
   factor. Not a one-line ordering or service fix, so it was left alone.
2. `live-config` runs from rcS.d on the installed system and fails instantly
   on every boot (`live-config: Permission denied`, then startpar reports the
   failure). It belongs to the live session; on an installed rootfs it is
   dead weight. A packaging decision for a follow-up task.
3. QEMU 11.1.4's q35 machine auto-creates a default e1000e NIC (00:01.0, MAC
   52:54:00:12:34:56) with a SLIRP user-mode netdev (10.0.2.0) even without
   `-net`/`-netdev`, so both this rig and the #487 rig carry a network device
   the "no network adapter" spec does not mention. The guest's NetworkManager
   brings eth0 up at 13.0 s — after the 12.82 s marker — so the headline is
   unaffected. The rig needs `-net none` or a spec correction; changing the
   rig changes its identity, so that belongs to the next rig task.

## Methodology notes

- Spaced: fresh unattended installation of the tagged
  `spaced-linux-12.26.2-amd64.iso` asset (SHA-256
  `fb3a66e27b0c122c6b7a783e17d6426e1336d2a7da5f7494b66445c9aa70de0b`) on
  QEMU 11.1.4 (Debian 1:11.1.4+ds-1) with host KVM; the five counted boots
  are full power cycles of that one installed disk.
- The fresh-install Timeshift restore point stays pending: the snapshot
  daemon settles for 120 s before snapshotting, and every rig boot powers off
  well before that, so no measured boot window overlaps it.
- The published `boot.json` omits each run's byte-level serial arrival table
  (~44,000 entries per run); the full 18.7 MB report and the raw timestamped
  serial captures stay in `/media/rhy/data/sb4-work/` on the measurement
  host, and each run's capture sha256 is recorded in the report.