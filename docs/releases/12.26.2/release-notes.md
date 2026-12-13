Spaced Linux 12.26.2 makes the desktop sharper and faster: a new default theme, 4K wallpapers, working sound outputs, and Spaced Update fixes.

The new default theme is Spaced Clear — clear glass panels and menu in neutral greys with the Carina Nebula wallpaper — and HyprSpaced joins the theme list. Every wallpaper now ships at 4K, and the desktop draws your wallpaper at the screen's real resolution, so it is sharp again on 4K and scaled screens instead of blurry half-size (#460). The theme chooser shows a preview tile for every theme, the Sound Manager lists and switches audio outputs by name (#467), login is faster because portal repair moved off the critical path, and booting no longer starts a second file-sharing daemon or a second D-Bus session bus (#424). Spaced Update now finds a missing Spaced source and restores it in one click (#468), and its transaction lock can no longer outlive a failed run (#454). Chinese, Japanese and Korean text renders natively (#456).

**Upgrading.** Spaced Update → OS Release installs 12.26.2 like any other update. Or run:

```
sudo apt update && sudo apt full-upgrade
```

Log out and back in for the new Caja and Compiz. If your machine is on 11.26.4 and has no Spaced source, Spaced Update cannot see the new release; restore the source first with:

```
echo 'deb [signed-by=/usr/share/keyrings/spaced-archive-keyring.gpg] https://crhy.github.io/spaced-apt spaced main' | sudo tee /etc/apt/sources.list.d/spaced-apt.list && sudo apt update
```

then run `sudo apt full-upgrade` as above.