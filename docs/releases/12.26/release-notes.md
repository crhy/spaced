Spaced Linux 12.26 brings the Hyprland theme, a safety net for every update, and a GPU Manager that lets each graphics card do several jobs.

**Upgrading from 11.26.x? Run this once first.** Those releases point APT at a Devuan mirror that has shut down, so Spaced Update cannot refresh until it is swapped. Open a terminal, paste this line, then use Spaced Update as usual:

```
grep -rlZ mirror.hootsoftware.com /etc/apt | sudo xargs -0r sed -i 's#http://mirror\.hootsoftware\.com/devuan/merged#http://deb.devuan.org/merged#g'
```

It changes only that one mirror address and does nothing if it is already fixed. 12.26 itself uses Devuan's official mirror and repairs any leftover entry on its own (#451).

New:
- **Hyprland theme**: a dark, frosted remix of Windows 7 Aero with a slim top bar (menu on the left, clock in the middle, tray on the right) and a rounded dock along the bottom. Glass and blur turn themselves off on graphics that cannot keep up at 4K (#445).
- **A restore point before every update**: Spaced Update takes a Timeshift snapshot before it installs anything and keeps the newest three (#449).
- **Automatic boot fallback**: if a new kernel does not start, the next boot uses the previous one by itself and tells you how to go back fully with the restore point (#449).
- **GPU Manager roles**: tick several jobs per card (Desktop, Gaming, AI & Compute). Games and compute programs start on the cards you chose, and cards left unticked for compute are hidden from those programs (#426).
- **Moving your screen to another card** now prepares everything and shuts the PC down, so you move the cable while it is off, then confirm after you log in. No more black screen while the PC runs (#439).
- **Built-in graphics show their memory use** in GPU Manager and Spaced Monitor, even though that memory is shared with the system.
- **A new Spaced printer test page**, in Letter or A4 to match your region (#441).
- New wallpapers (Hyprland and Sun), a rounder, larger dock on HiDPI screens, and a new Spaced Monitor icon.

Fixes:
- Security: the X server is rebuilt from 21.1.26, which fixes eight X server CVEs.
- Updates no longer leave the PC without a network: Devuan's NetworkManager restart could quit with "Service already taken"; Spaced now waits for the old instance's D-Bus name before starting it.
- The kernel fallback remembers the previous kernel by its own GRUB entry (not menu position 0, which is the new kernel after an update), and upgraded systems on Spaced's stock GRUB setting are switched to it; a kernel you pinned yourself is left alone.
- A failed update of your own Flatpak apps is shown as a failure, never as success; the Flatpak documents portal stays mounted (#436).
- Printing: a normal print job is no longer shown as "Printer error" (#440). Opening a network folder no longer adds a desktop icon (#442). Compiz Grid is on by default (#446).
- Spaced Monitor 0.1.11: new icon, Intel GPU stats, built-in AMD shared memory (#453, #438).
- GPU Manager says exactly what each role steers today; NVIDIA cards it cannot identify are really hidden from CUDA; the Steam menu entry only shows when Steam is installed.
- The docks of the Hyprland, macOS and Android themes come back by themselves if they close, and scale with HiDPI screens.
- Window title buttons follow the desktop's HiDPI scale on every theme.
- No empty gap between the volume and network icons in the tray.
- Flatpak apps and runtimes without a version number update again.
- The NVIDIA repository is switched off again once the driver install is verified.
- The Audacious Flatpak keeps its chosen audio output after login.

Validation: 1,583 unit tests; KVM BIOS and UEFI live boots; VirtualBox boots on two graphics controllers; a two-machine file-sharing and network-print gate; encrypted install and install over an existing home folder; five desktop Restart rounds and one Shut Down from the real MATE dialog; the public 11.26.4 ISO, after the one command above, upgraded to 12.26 from the signed repository and then passed the two-machine gate; and on an installed 12.26 system, a deliberately broken new kernel fell back to the previous one by itself while a good one became the default.

The full list of everything since 11.26 is in the announcement: https://github.com/crhy/spaced/discussions/457

Check your download: `sha256sum spaced-linux-12.26-amd64.iso` must print `64c243b738bb63bd97dc7081a422c55ac90f001b4341181976f82c3b07a9ce79`.


## Try it in VirtualBox

No install needed: `spaced-linux-12.26-amd64.vdi.xz` is an already-installed Spaced Linux 12.26 on a virtual disk.

1. Download `spaced-linux-12.26-amd64.vdi.xz` and its `.sha256` from this page, then check and unpack it:
   `sha256sum -c spaced-linux-12.26-amd64.vdi.xz.sha256` (must print `OK`), then `unxz spaced-linux-12.26-amd64.vdi.xz`.
2. VirtualBox: **Machine → New**, type **Linux**, version **Debian (64-bit)**, 4096 MB memory, 2 processors.
3. Hard disk: **Use an existing virtual hard disk file** and pick `spaced-linux-12.26-amd64.vdi`. Leave **EFI disabled**.
4. Start it and log in as `spaced` with password `spaced`. You'll be asked to choose your own password at first login.

The disk is 20 GB virtual and grows as you use it. Each copy gets its own machine identity and SSH host keys on first boot.
