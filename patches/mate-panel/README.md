# mate-panel fixes

`0001-retry-applet-load-when-factory-goes-away.patch` brings back a panel
applet that fails to load in the middle of a session. mate-panel asks an
out-of-process factory for its applet as soon as the factory owns its bus name,
but `mate_panel_applet_factory_finalize()` unregisters the D-Bus object before
it releases the name. In that window the name has an owner while the object is
gone, so `GetApplet` answers `UnknownMethod` and the panel destroys the frame
and never asks again (Spaced issue #594, the same symptom as #479 at login).

The patch retries the call up to five times with a growing delay - 200, 400,
800, 1600 and 2000 ms, about five seconds in total - when the failure is
`UnknownMethod`, `UnknownObject`, `NoReply` or `ServiceUnknown`. The retry runs
against the factory's well-known name, so D-Bus starts the factory again and the
applet loads into the frame that is already waiting for it, at the position
saved in dconf; no position code is touched. Any other error, and the failure
after the fifth retry, are reported exactly as today. A load that is cancelled
stays cancelled, the name watcher starts no second load while a retry is
running, and the retry holds its own references to the task, container and
connection so a container disposed during a retry does not use freed memory.

`0002-resize-an-applet-window-that-lost-its-size.patch` repairs a panel whose
Menu, Show Desktop or window list is empty although the programs run. Their
windows were one pixel wide in the X server, while the panel and the applet both
believed the right width; GtkSocket never compares. The panel now asks the X
server one second after every change and every ten seconds, sends the size again
and logs `its window is 1x30, its place in the panel is 73x30`. The cause of the
lost resize is unknown; that line in `~/.xsession-errors` is the evidence to look for.

`sources.sha256` pins the Devuan/Debian 1.27.1-6 source archives. Build with
`make marco`; `scripts/iso/build-mate-panel.sh --prepare-only` can also prepare
the patched source without compiling. The package version is
`1.27.1-6+spaced12.26.4.1`.

The ISO and APT builders stage mate-panel, mate-panel-common,
libmate-panel-applet-4-1 and gir1.2-matepanelapplet-4.0 together. Remove this
backport when the distribution package includes the retry.