Spaced Linux 12.26.3 is an emergency fix: on computers freshly installed from the 12.26.2 ISO, Flatpak apps would not start and Spaced Welcome could not install anything.

On the first boot after a fresh install, the GPU Manager's boot-time cache warm-up ran as root and created your `~/.cache` folder owned by root. After that every `flatpak run` and every Spaced Welcome install failed with "Permission denied" (#496). Computers that were installed before 12.26.2 and then upgraded were not affected. 12.26.3 runs the warm-up as you, and at the next boot it hands a root-owned `~/.cache` back to its owner, so an affected computer heals itself after this update and one restart.

A second fix found by the release checks: on a computer installed from a freshly built image, the 12.26.2-6 change that keeps cups-browsed's memory in check stopped cups-browsed from starting, so network printers were not found automatically. Upgraded computers were not affected; 12.26.3 fixes the install order.

Spaced Welcome 0.1.24 also checks the internet connection first: when the computer is offline it says so, offers the network settings and Try again, and keeps installs off instead of failing every app.

A new release check boots the ISO and fails the release when anything in the user's home folder belongs to another user, or when Flatpak does not work for the desktop user, so this cannot ship again unnoticed. This release skipped the usual 24-hour test-machine wait because of the emergency; every automated release check passed.

**Upgrading.** Spaced Update → OS Release installs 12.26.3 like any other update. Or run:

```
sudo apt update && sudo apt full-upgrade
```

Then restart the computer once. If you installed from the 12.26.2 ISO and want Flatpak working right now, without waiting for the update, run this once and log out and back in:

```
sudo chown "$USER": ~/.cache
```
