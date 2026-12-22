# Spaced GPU Driver Manager: installation and recovery

Open **Spaced GPU Driver Manager** from the menu or run
`spaced-gpu-driver-manager`. The old `spaced-nvidia-installer` command remains
as a compatibility alias.
Use **Check Graphics** to collect a read-only report before changing drivers.
It includes PCI IDs, connected displays, desktop and NVIDIA PRIME renderers,
kernel boot arguments, and AMD TearFree configuration. **Copy Log** copies the report.

Validation boundary as of 23 October 2026: the 10.26.6 VM checks do not
establish a fix on affected physical NVIDIA/AMD hardware. Issue
[#334](https://github.com/crhy/spaced/issues/334) remains open: its later report
describes a working 470 driver replaced by a nonworking 550 driver. The
Pascal branch guard is partial progress, not proof that every recommended
branch works on that machine. Preserving a known-working installation and
testing recovery on the affected hardware remain follow-up work. Collect
before/after versions and logs; do not close from a successful package
installation alone. See the [post-release audit](../releases/10.26.6/10.26.6-POST-RELEASE-AUDIT.md).

Choose **Install NVIDIA Driver** on supported NVIDIA hardware, or **Install /
Repair AMD Drivers** on AMD hardware. The AMD action installs both the native
AMDGPU stack and the legacy Radeon Xorg driver with current Mesa and firmware;
it does not install the obsolete proprietary Catalyst driver. Finish all
updates in Spaced Update and reboot into
the updated kernel first. The NVIDIA path requires matching kernel headers
and rejects Secure Boot until it is disabled in firmware. Spaced does not manage
MOK enrollment automatically.

The NVIDIA path checks free space, verifies NVIDIA's downloaded repository
keyring package against its SHA-256, refreshes authenticated APT metadata,
and checks every NVIDIA display PCI ID against the support database supplied
by the signed `nvidia-driver-assistant` package. It accepts one validated
package recommendation and installs it with APT's removal prohibition.
Package conflicts stop the operation for review.

NVIDIA's upstream assistant selects a module flavor but can recommend the latest
package even for a legacy GPU. Spaced checks `legacybranch` separately: GTX 10
series Pascal cards use Devuan's Pascal-compatible packaged driver instead of
an incompatible latest NVIDIA branch. On Pascal systems the manager disables
NVIDIA's rolling APT source after reading its signed support database, refreshes
APT, and installs the exact Devuan version it saw beforehand. This prevents a
later routine update from crossing onto an unsupported branch. GT 730 Fermi variants require 390.xx and
Kepler variants require 470.xx; when those packages are unavailable, the card
keeps its existing driver. Unknown PCI IDs also stop safely. A modern card's successful check does
not override a second incompatible GPU. A 4K or five-monitor limit still requires
the actual connector, EDID, cable and PCI variant to diagnose.

Before offering reboot, the installer checks DKMS modules for the running
kernel, modprobe policy, initramfs, Xorg libraries, GRUB and the maintained
Compiz launcher. A failed transaction attempts recovery and reports any step
that did not complete. Do not assume recovery succeeded from the original
error code: **error 52 means recovery remains incomplete**, and no automatic
reboot is offered.

After reboot, startup checks verify NVIDIA PCI binding, `nvidia-smi`, loaded
modules, hardware OpenGL, Compiz, MATE panel and Caja. Hybrid Intel/AMD systems
may correctly render the desktop on the integrated GPU; a separate NVIDIA
PRIME test verifies the discrete GPU. Verification is tied to the individual
installation, so a successful reboot does not cause repeated reboot prompts.

If the screen is black, try a text console with **Ctrl+Alt+F2**. SSH is another
option only if you previously enabled and secured an SSH server; it is not
installed by default on the installed OS. From the console, inspect:

```sh
sudo tail -100 /var/log/spaced-nvidia-installer.log
lspci -nnk -d 10de:
sudo dkms status
```

To recover the last transaction, choose **Restore Graphics** in the application,
or run this from the console:

```sh
sudo /usr/lib/spaced-linux/spaced-nvidia-helper --rollback
```

Recovery also works when the installation itself was interrupted, for example
by a power loss or a stopped driver manager: the unfinished transaction is
recognised and the driver changes it had already made are undone. The helper
prints `The previous driver installation was interrupted; recovering its
partial changes.` before restoring them.

The helper records its work under `/var/lib/spaced-nvidia-installer/runs/`.
Each run contains `configuration.json`, the installed package list and previous
NVIDIA package versions. Recovery attempts to restore those exact versions,
removes newly added driver packages, and restores only files changed by that
transaction. Later administrator edits and unrelated files remain intact.
The CUDA repository source and public key are included in that backup. Missing
old packages, missing backups, or boot-image failures require attention before
reboot; blanket package purges and extracting an old full-system config archive
are not recovery steps for this release.

For DKMS build failures, inspect `/var/lib/dkms/` for the NVIDIA build's
`make.log`, compare `uname -r` with installed `linux-headers` packages, and
include the log in a support request. Kernel compatibility needs an actual
successful module build; a package download alone does not establish it.

| Code | Meaning |
| --- | --- |
| 3 | Administrator authentication is required |
| 10 | Secure Boot enabled; disable it before using this installer |
| 11–15 | Unsupported architecture, absent GPU/user, or insufficient disk space |
| 16–17 | Repository refresh failed or another graphics transaction is running |
| 18 | No AMD graphics device was detected |
| 20–23 | Headers, prerequisites, verified repository keyring, or assistant unavailable |
| 24 | Unsupported/unknown GPU or invalid package recommendation |
| 25 | An NVIDIA driver is already running successfully and was left unchanged; use the explicit Replace Driver action |
| 30 | Driver APT transaction failed; review the separate recovery result |
| 40–47 | Module, initramfs, Xorg, Compiz or GRUB verification failed |
| 50–51 | No verified reboot state or saved recovery transaction |
| 52 | Recovery incomplete; repair the reported failures before reboot |

Postboot details are saved in `~/.cache/spaced-nvidia-installer/verified-*`
or `failed-*.log`. Hardware reports should include the OS version, complete
PCI IDs, connection types and these logs.

AMD issue [#177](https://github.com/crhy/spaced/issues/177) is addressed by
`/etc/X11/xorg.conf.d/20-spaced-amdgpu.conf`: an AMDGPU-only `OutputClass`
enables `TearFree`. It carries the reporter's option while preserving automatic
GPU and monitor discovery. The native update package delivers the same file
to older installations. Reboot or log out and back in to apply it, then inspect
`xrandr --verbose` for the connected outputs' TearFree state. RX 7600 scrolling,
gaming and resume still require physical-hardware validation.

[Online help](https://spacedlinux.com/help.html) ·
[Discord](https://discord.gg/BMW9Y6NB3y) ·
[Telegram](https://t.me/+pjmFzHo-i9A2ZWY5)
