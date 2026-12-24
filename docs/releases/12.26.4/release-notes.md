Spaced Linux 12.26.4 lets you undo an update, gives every theme its own window frame, adds battery settings, and fixes more than a hundred problems found by users and by a full review of the system.

**Updates you can undo.** Spaced Update takes a restore point before every upgrade, and Undo Last Update puts it back (#449). If a computer does not start after an update, it goes back to the previous boot entry. Spaced Update asks before it removes anything, never removes the kernel, the boot loader or the login service (#518), and one Flatpak that cannot update no longer fails the whole update (#522).

**Looks.** Every theme has its own window frame and buttons (#502), the default theme is one clear pane of glass (#499), and Appearance Preferences is sharp on 4K screens (#476). Your panel, terminal colours and window buttons stay the way you set them (#509).

**Panel.** The Menu, or another part of the panel, no longer vanishes during a session (#594) or comes up blank after login (#601), the Menu is not empty when there are two of them (#595), and the tray no longer crashes and stays away (#513). If Compiz ever quits by itself, it is started again.

**Graphics, sound and printing.** The GPU Driver Manager installs the driver for GTX 10-series cards (#507) and brings back the driver you replaced (#531). The Sound Manager's Effects page works (#536) and Bluetooth headsets show their real profiles (#539). Modern USB printers work without a driver again (#510).

**New.** Battery settings with a charge limit (#447), Users in Control Center (#593), Spaced Workspaces 1.6.0 by Logansfury (installed, and off until you turn it on), Spaced Monitor 0.1.12, and programs you install for yourself, such as Claude Code, work in every terminal (#597).

**Hibernation is new and has not been tested on a real laptop yet.** Battery settings can set it up on computers that support it. Secure Boot must be off, and you need free disk space of at least the size of your memory. Save your work before you try it for the first time, and please tell us how it went.

**Measured.** Three starts of each live image on the same virtual machine (4 processors, 8 GB): 12.26.4 reaches the desktop in 29.7 seconds, 12.26.3 needed 31.8. Five minutes later it uses 1,011 MB of memory instead of 970: the live system now has compressed swap as well, and protection against running out of memory.

The [changelog](https://github.com/crhy/spaced/blob/main/CHANGELOG.md) lists every change.

**Upgrading.** Spaced Update → OS Release installs 12.26.4 like any other update. Or run:

```
sudo apt update && sudo apt full-upgrade
```

Then restart the computer once. If Spaced Update stops with "status 66" and "Permission denied" (#516), restart the computer, or run `sudo rm -f /run/lock/spaced-update.lock`, and update again.
