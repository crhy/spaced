# Spaced Linux 12.26 is here

Spaced Linux 12.26 brings the **Hyprland theme**, a **safety net for every update**, a **GPU Manager that gives each graphics card its jobs**, a new **printer test page**, the **Sun wallpaper**, and a long list of fixes. This post covers everything that changed since 11.26, release by release.

**Download:** https://github.com/crhy/spaced/releases/tag/v12.26 (ISO and a ready-to-run VirtualBox disk) · https://spacedlinux.com

## Upgrading from 11.26.x? Run this once first

The Devuan mirror that 11.26.x points at has shut down, so Spaced Update can't refresh until it is swapped. Open a terminal, paste this one line, then use Spaced Update as usual:

```
grep -rlZ mirror.hootsoftware.com /etc/apt | sudo xargs -0r sed -i 's#http://mirror\.hootsoftware\.com/devuan/merged#http://deb.devuan.org/merged#g'
```

It changes only that one mirror address and does nothing if it's already fixed. 12.26 itself uses Devuan's official mirror and repairs any leftover entry on its own (#451). Restart your PC after the update: it brings a new kernel.

---

## New in 12.26

- **Hyprland theme** (#445): a dark, frosted remix of Windows 7 Aero. A slim top bar (menu left, clock centred, tray right) and a rounded dock along the bottom. Glass is used only on windows that suit it (terminals, Caja, Pluma, the Spaced apps), never on games. Blur turns itself off on built-in graphics that can't keep up at 4K. The Compiz cube's sky matches each theme.
- **A restore point before every update** (#449): Spaced Update takes a Timeshift snapshot before it installs anything and keeps the newest three. If the snapshot fails, nothing is installed and you get the choice to update anyway.
- **Automatic kernel fallback** (#449): if a new kernel doesn't boot, the next boot uses the previous one by itself and the desktop explains how to go back fully with the restore point. The previous kernel is remembered by its own GRUB entry, so it really is the old kernel that comes back. Upgraded systems on Spaced's stock GRUB setting are switched over; a kernel you pinned yourself is left alone. (The one-click "Undo last update" button follows in 1.26.)
- **GPU Manager roles** (#426, #439): tick several jobs per card (Desktop, Gaming, AI & compute):
  - Cards ticked for AI are the ones CUDA programs see.
  - Steam started from the Spaced menu entry uses the Games card.
  - Roles apply at login.
- **Moving your screen to another card, safely** (#439): GPU Manager prepares the switch and shuts the PC down, so you move the cable while it's off, then confirm after you log in. No more black screen while the PC runs. On a 4K screen it offers to make everything twice as big.
- **Built-in graphics show their memory** in GPU Manager and Spaced Monitor, even though that memory is shared.
- **Spaced Monitor 0.1.11** (#453, #438):
  - a new icon;
  - Intel GPU stats and names;
  - built-in AMD shared memory;
  - its dock and window icon now match.
- **A new Spaced printer test page** (#441), in Letter or A4 to match the language and region you choose when installing, for new installs and upgrades alike.
- **The Sun wallpaper** (#443), plus the Hyprland nebula wallpaper.
- **Docks:** the Mac OS X and Android themes get their own dock looks with dot indicators. Docks scale with HiDPI screens, come back by themselves if they close, and the Spaced Monitor launcher shows its icon.
- **Compiz Grid is on by default** (#446): drag or snap windows into halves and quarters.
- **`spaced-mirrors`** (#451): see and change the Spaced package mirror.
- **One release command** (#450): `make release VERSION=…` builds the ISO and runs every release check, so every release is tested the same way.

## Fixed in 12.26

- **Security:** the X server is rebuilt from 21.1.26, which fixes eight X server CVEs.
- **Upgrades no longer lose the network.** Devuan's NetworkManager restart could start the new daemon before the old one had released its D-Bus name, so it quit and the machine stayed offline until a reboot. Spaced now waits for the name before starting it. 10 of 10 restarts kept the network in testing.
- **Mirror:** APT uses Devuan's official `deb.devuan.org` mirror, and updates repair systems still pointing at the retired one (#451).
- **Flatpak:**
  - Apps and runtimes without a version number update again.
  - A failed update of your own Flatpak apps is shown as a failure, never as "Updates installed successfully".
  - Flatpak apps can always open files: the documents portal stays mounted (#436).
- **Printing:** a normal print job is no longer shown as "Printer error" (#440).
- **Desktop:**
  - Opening a network folder no longer creates a stray desktop icon (#442).
  - No empty gap between the volume and network icons.
  - Window title buttons follow the HiDPI scale on every theme.
- **Audio:** the Audacious Flatpak keeps the sound output you picked.
- **NVIDIA:** the NVIDIA repository is switched off again once the driver install is verified.
- **GPU Manager honesty:**
  - The Games role describes exactly what it steers today.
  - NVIDIA cards that can't be identified are really hidden from CUDA, as the app says.
  - The Steam menu entry only appears when Steam is installed.
- **Installer:** we could not reproduce GRUB going to the MBR when a partition was chosen (#448). A VM test proves the partition choice is honoured and keeps it that way; tell us more if it happens to you.
- **Benchmarks:** the idle benchmark no longer counts its own sampling as context switches.

## 11.26.4-2 (2 December)

- **Flatpak:** the documents portal stays alive, so Flatpak apps keep their file access.
- **Spaced Update:**
  - It asks for your password once per update run.
  - It offers newer versions of Spaced apps even when they come from a different remote.

## 11.26.4 (26 November)

- **Spaced GPU Manager:** choose which card drives the desktop, and see each card's memory, PCIe link, display and free ports in plain words. Every change is a trial that rolls back by itself unless you confirm it.
- **Spaced Sound Manager** replaces MATE Sound Preferences: real device names, level meters and one-click output switching, on PulseAudio and PipeWire.
- **Spaced Bazaar 0.1.16:**
  - AppImage is a third way to install apps.
  - Every app page starts with "Recommended for you".
- **A new shared look** for all Spaced apps.
- **Network discovery:** Spaced-to-Spaced and Windows network discovery come back after a late network connection.
- **Printing:**
  - LAN printers appear on Spaced clients (cups-browsed).
  - The legacy CUPS browsing protocol stays off (CVE-2024-47176).
- **Caja:** right-click "Open Terminal Here".
- **`spaced-init-gen`** turns a systemd service file into a sysvinit script, for software that no longer ships one.
- **Release checks:**
  - A two-machine file-sharing and printing check.
  - Proof of a working upgrade is required before packages are published.

## 11.26.3 (21 November)

- **Updates:** a login-service (elogind) update can no longer restart the login daemon under your desktop, and its restart advice stays visible.
- **Encrypted installs:** they include `cryptsetup-initramfs` and are checked against the installer's encryption setup.
- **xkill:** the red-X cursor appears however xkill is started (#422).
- **App fixes:**
  - OrcaSlicer renders correctly (#423).
  - FreeCAD no longer deadlocks on startup (#425).
- **Calendar:** the selected date is readable again in every theme (#428).
- **Compiz:**
  - Shift+Super+left-drag is Fire Writing again.
  - The five-minute Compiz tutorial is linked from help and the website.
- **Spaced Monitor 0.1.10** and **Spaced Welcome 0.1.23.**

## 11.26.2 (14 November)

- **Updates:**
  - Login-service updates are installed all at once, so they can't half-apply.
  - Spaced Update finishes cleanly when run from the live USB.
- **Compiz:** Fire Writing is back for upgraded accounts.
- **xkill:** the red Spaced xkill cursor stays with Spaced themes.
- **Theme monitor:** it cleans up the settings watchers it stops.
- **Release checks:** a new two-machine Samba check.

## 11.26.1-2 (13 November)

- **Updates:** the desktop stays alive through a login-service update.
- **Website:** it says the install USB doubles as a rescue disk.

## 11.26.1 (13 November)

- **Flatpak:** a damaged portal permission database is repaired (#408).
- **Desktop icons:** new, moved and hot-plugged icons stay on the visible screen (#406, #407, #412).
- **xkill:** it has a proper cursor again (#414).
- **Caja:** "Set as Wallpaper…" with crop or fit suggestions (#303).
- **Spaced Bazaar:** Easy Effects is hidden while Spaced uses PulseAudio.
- **Spaced Monitor 0.1.9** and **Spaced Welcome 0.1.22.**
- **Quieter, faster login:**
  - The display power watcher is quieter and ends cleanly.
  - A restarting theme monitor no longer re-themes the desktop.
  - The NVIDIA startup report is quick and honest.
  - The spreadsheet shortcut no longer silences the desktop.
- **Updates:**
  - An unhealthy APT transaction is stopped before it unpacks anything.
  - A cosmetic step can't stall an update.
  - Cleanups are reported truthfully.
  - An interrupted graphics-driver install is recovered.
  - The update repository expires if it stops being published.
- **Maintenance:** daily maintenance runs even on machines that are off at night.
- **elogind:** upstream fixes for the reboot-helper crash and an XML lookup failure (#409).
- **Installer:**
  - A separate or reused `/home` always reaches the installed system, and is protected during installation (#413).
  - The failsafe boot entries work from Ventoy and other loopback media.
  - The live USB is a rescue system.
- **Release checks:**
  - Every test in the tree runs on every release.
  - Component downloads are pinned by checksum.
  - The website only advertises a download once its checksum comes from the real ISO.
- **Licence:** Spaced's own sources moved to the rhY License 1.0, with GPL-3.0-or-later as an alternative.

---

**How 12.26 was tested:**
- 1,583 automated tests.
- KVM BIOS and UEFI boots.
- VirtualBox on two graphics setups.
- Two machines sharing files and printing across a LAN.
- Encrypted install, and install over an existing home folder.
- Five desktop restarts plus a shut-down from the real menu.
- The published 11.26.4 ISO upgraded to 12.26, then the two-machine check again.
- A real kernel-fallback test on an installed system.

Thank you to everyone who reported bugs on GitHub and Discord. Keep them coming.
