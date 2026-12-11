Spaced Linux 12.26.1 fixes a black screen after login, seen on AMD graphics.

On some machines 12.26 could start to a black screen with only a mouse cursor. Compiz, which draws the desktop, waited for the monitor's refresh signal with no time limit, and when that signal was lost right after a cold boot it never drew anything (#459). Compiz now waits at most a tenth of a second for the signal, carries on without it, and picks syncing up again by itself. This applies to every graphics card, and your Compiz settings are not changed. The same fix has been sent to the Compiz project and to Debian.

**Already on 12.26?** Spaced Update installs 12.26.1 like any other update. If your PC is stuck on the black screen, press Ctrl+Alt+F2, log in, and run:

```
sudo apt update && sudo apt full-upgrade
sudo reboot
```

If you used the workaround from the 12.26 release page, you can turn "Sync to VBlank" back on afterwards.

Validation: 1,593 unit tests, including the new Compiz code losing one and every refresh signal; KVM BIOS and UEFI live boots; VirtualBox boots on two graphics controllers; a two-machine file-sharing and network-print gate; encrypted install and install over an existing home folder; five desktop Restart rounds and one Shut Down from the real MATE dialog; the public 12.26 ISO upgraded to 12.26.1 from the signed repository and then passed the two-machine gate; and four cold boots of the affected AMD machine (two froze with 12.26, two came up normally with the fix).

Everything new in 12.26 is in its announcement: https://github.com/crhy/spaced/discussions/457

Check your download: `sha256sum spaced-linux-12.26.1-amd64.iso` must print `a8d89a91933bbcdf4ff6e682278c100c988f8301542d76a4906dc49013ffbf93`.
