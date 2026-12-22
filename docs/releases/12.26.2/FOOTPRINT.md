# Footprint benchmark: Spaced Linux 12.26.2 vs ErdOS

Issue #487. Spaced Linux 12.26.2 was measured on the same QEMU/KVM rig and
with the same methodology ErdOS publishes at
[erd.sh/guide/2/benchmarks.html](https://erd.sh/guide/2/benchmarks.html): a
fresh offline UEFI installation into a 2 vCPU / 2 GiB RAM / 24 GiB virtio
disk guest with a 1280x800 VirtIO display, no network adapter, no Bluetooth
and no 3D acceleration, booted from disk with the install ISO detached. Idle
RAM is the median of five `/proc/meminfo` `MemTotal - MemAvailable` samples
taken ten seconds apart after a two-minute settle; installed disk usage is
the used filesystem blocks on root and EFI, excluding swap and free space.

Raw per-run samples, the exact byte counts, the ISO SHA-256 and the rig
details are committed in [`footprint.json`](../../../footprint.json). The rig
scripts live in `scripts/vm/footprint/` and the guest sampler is
`scripts/measure-footprint.sh`.

## Results

Spaced figures are the median of three fresh installs (raw per-run samples in
[`footprint.json`](../../../footprint.json)); ErdOS figures are the published
measurements from [erd.sh/guide/2/benchmarks.html](https://erd.sh/guide/2/benchmarks.html)
and its raw data at [erd.sh/footprint.json](https://erd.sh/footprint.json).

| Metric | Spaced Linux 12.26.2 | ErdOS Frigate 2.1 | ErdOS Bison 1.1.0 |
| --- | --- | --- | --- |
| ISO download | 1,733,707,776 B (1.61 GiB) | 1,093,238,784 B (1.02 GiB) | 1,165,230,080 B (1.09 GiB) |
| Idle RAM, desktop up | 1,279,848,448 B (1.19 GiB) | 320,086,016 B (305.3 MiB) | 358,395,904 B (341.8 MiB) |
| Installed disk used | 9,503,424,512 B (8.85 GiB) | 1,491,951,616 B (1.39 GiB) | 1,877,258,240 B (1.75 GiB) |
| Installed packages | 1,205 | 582 | 591 |
| Boot to idle desktop | 19.74 s | 21.60 s | 21.72 s |

Spaced per-run medians (run 1 / run 2 / run 3): RAM 1,304,231,936 /
1,272,795,136 / 1,279,848,448 bytes; disk 9,432,875,008 / 9,503,653,888 /
9,503,424,512 bytes; boot-to-desktop 20.06 / 19.74 / 19.71 s. All three runs
installed the same tagged ISO (SHA-256
`fb3a66e27b0c122c6b7a783e17d6426e1336d2a7da5f7494b66445c9aa70de0b`) with the
same installer at git rev `e54de86`.

Spaced is about 4.0x ErdOS Frigate 2.1 on idle RAM and 6.4x on installed
disk, with roughly twice the package count. Boot-to-desktop is comparable.

## Where the extra weight is

Top five contributors by installed package size (from the sampler's dpkg
sizes):

1. `firmware-iwlwifi` - 202,667 KiB (~198 MiB)
2. `papirus-icon-theme` - 190,640 KiB (~186 MiB)
3. `firmware-nvidia-graphics` - 156,339 KiB (~153 MiB)
4. `libllvm22` - 147,055 KiB (~144 MiB)
5. `mesa-vulkan-drivers` - 134,890 KiB (~132 MiB)

(`firmware-atheros`, `linux-modules-7.3.8+deb14-amd64` and
`libwebkit2gtk-4.1-0` follow at ~122, ~101 and ~94 MiB.) ErdOS's installer
detects hardware and drops firmware it can do without; this rig has no
physical GPU or Wi-Fi, yet the Spaced image keeps the full firmware set.

At idle the running desktop also differs structurally: ErdOS runs a minimal
labwc session (largest process 33 MiB RSS), while Spaced runs Xorg plus the
full MATE panel stack with Compiz (largest single process, Compiz, at 280 MiB
RSS), and the installed system additionally runs Samba (`smbd` and helpers),
CUPS (`cupsd`, `cups-browsed`), chrony and Bluetooth daemons. A Timeshift
snapshot process with three `rsync` workers was also alive at measurement
time. These are the leads for the follow-up tuning task (sb3); nothing here
was tuned or removed for this measurement.

## Methodology notes

- Spaced: three fresh installs of the tagged
  `spaced-linux-12.26.2-amd64.iso` asset (SHA-256
  `fb3a66e27b0c122c6b7a783e17d6426e1336d2a7da5f7494b66445c9aa70de0b`) on
  QEMU 11.1.4 (Debian 1:11.1.4+ds-1) with host KVM; the unattended
  installer replays the image's own Calamares sequence; measurement signs
  in over the serial console and captures the sampler's JSON. The raw
  results disk carries the install log and status back to the host because
  the rig runs without root privileges for loop mounts.
- ErdOS: measured with Secure Boot enforced and a 1.5-core host CPU quota;
  this rig enforced neither, which if anything favours Spaced's numbers.
- No packages were installed or updated before measurement; APT indexes
  were retained in both.