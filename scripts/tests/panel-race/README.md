# Panel login race harness (issue #601)

These are the tools that found and verified the cause of #601, where panel applets
stay 1 pixel wide after login. Nothing here touches the desktop you are using.

- `start-dummy-xorg.sh N`: a private, rootless Xorg on display `:N` with the
  `dummy` video driver (from the `xserver-xorg-video-dummy` package; point
  `DUMMY_MODULES` at a directory holding `drivers/dummy_drv.so`). It runs inside
  `bwrap` with `/dev/dri` and `/run/udev` hidden and `LIBSEAT_BACKEND=noop`, so
  it can never open, probe or take a real GPU or seat. Unlike Xvfb it can switch
  modes, so the 3840x2160 to 1920x1080 change that bigboy makes at login can be
  replayed with `xrandr --addmode`/`--output DUMMY0 --mode`.
- `login-trial.sh N DELAY`: one "login" on `:N` with a private HOME, runtime
  directory and session bus: Compiz (`COMPIZ_BIN`, default `compiz`; with
  `PROFILE=bigboy` and `COMPIZ_PROFILE_DIR=compiz-profile` it uses bigboy's
  plugin set), mate-settings-daemon and mate-panel (`PANEL_LIBS` puts a GTK
  build in front for the panel only) on a 3840x2160 screen, then 1920x1080
  `DELAY` seconds later. `FREEZE=SECONDS` stops Compiz while the panel starts,
  as Compiz's busy start-up does on real hardware. Prints one line from
  `applet-widths.py`: every applet's real window width against its slot,
  `BROKEN` where they differ.
- `applet-widths.py`: the check on its own, for any display.
- `xrec.c`: a passive X protocol recorder (XRecord): every ConfigureWindow,
  ReparentWindow, Map/Unmap and ChangeWindowAttributes request, every RandR
  request, and the ConfigureNotify/ReparentNotify events the server delivers,
  each with the client's process name. Build with
  `gcc -O2 -o xrec xrec.c -lXtst -lXRes -lX11`.

With stock Compiz and bigboy's profile, 12 of 80 logins broke; the recorded
failures show Compiz sending a synthetic ConfigureNotify to a plug that
mate-panel had already embedded, and mate-panel never resizing it afterwards.
With `patches/compiz/0006` (or the GDK change prepared for GTK) no login broke.
