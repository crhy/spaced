Spaced Linux 1.27 is the January release: a faster, lighter desktop, menus shaped like the systems each theme recreates, a computer that is easy to share with your family, and the most thoroughly tested Spaced so far. This is a pre-release: please try it and tell us what you find.

**1.27 against 12.26.4.** Installed on the same computer and started five times each, 1.27 is ready 5.4 seconds sooner, uses 463 MiB less memory, runs 20 fewer processes and is three times quieter in the background:

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/crhy/spaced/release/1.27/docs/releases/1.27/bench/compare-dark.png">
  <img alt="Spaced 1.27 against 12.26.4: ready after power on 7.0 s against 12.4 s; memory in use 761 MiB against 1,223 MiB; 188 processes against 208; 69 context switches per second against 215; a terminal opens in 0.30 s against 0.47 s." src="https://raw.githubusercontent.com/crhy/spaced/release/1.27/docs/releases/1.27/bench/compare-light.png" width="800">
</picture>

**Faster and lighter.** Installed systems start up to 10 seconds faster (the clock setup waited for a tick some computers never send) and the live USB reaches the desktop in half the time. An idle desktop runs fewer background programs: the watchers share their event readers, the USB printer service and the print queue icon only run when there is a printer, update sharing sleeps until there is something to share, and Windows network discovery uses the small native `wsdd2` (about 29 MB less). Every icon theme has its cache again (almost 300 MB less for a desktop), panels no longer wake the processor twice a second after loading an icon, and Compiz starts with about half the work.

**Menus that look like the originals.** The Brhysk menu takes the shape of each theme's system: the Start menus of Windows XP and 7, Windows 11's centred grid with Pinned and All apps, Launchpad on macOS, Ubuntu's app grid, Mint's sidebar, Geoworks' Express Menu, the Windows 3.11 Program Manager and an Android drawer, with real glass where the original had it, from a 1366x768 laptop to 4K. New accounts start with ten pinned apps.

**Share the computer.** Apps are shared by everyone on the computer: what an administrator installs, every account gets, without a password prompt for administrators. The Users app sets any password you choose (the strength meter is advice, not a lock). Bazaar 0.1.17 installs for all users by default and keeps shared apps updated.

**Everything else.** Spaced tells you once a day when updates are waiting (never on a metered connection). Laptops save power on battery by themselves and wait a minute before dimming. A new Based Spaced theme, a better Linux Mint theme, theme-specific Compiz settings, docks that keep their settings, Spaced Workspaces 1.7.0, and `spaced-mirrors` can change the Devuan mirror too. The full list is in [CHANGELOG.md](https://github.com/crhy/spaced/blob/release/1.27/CHANGELOG.md).

**How it was tested.** Every step of the release gate passed on this exact build: the test suite twice, printing, screen fit, 40 panel logins, BIOS and UEFI boots, live checks, Samba and printer sharing between two machines, an upgrade from 12.26.4, an encrypted install, a reinstall that keeps your files, five reboots, no duplicate background processes, two update-and-undo cycles, a fallback after a failed kernel, the multi-user check (19 of 19), three boots in a row, and a 20-minute soak in which the desktop is used the whole time: Brave with our websites, a game of Brutal Chess, writing, copying files over Samba, archives, theme and dock switches, locking and unlocking, the first restore point, real printers and shares on the network, and checks for bugs that shipped in earlier builds. Beyond the gate: 100 installed boots in a row and 50 update-and-undo cycles all passed. Every test, its result and how to run it yourself: [docs/releases/1.27/TESTING.md](https://github.com/crhy/spaced/blob/release/1.27/docs/releases/1.27/TESTING.md).

**Known.** With automatic login, Brave's first start asks for a new keyring password (signing in with a password unlocks the keyring and avoids it).

**Upgrading.** Spaced Update → OS Release installs 1.27 like any other update, or run `sudo apt update && sudo apt full-upgrade` and restart once.
