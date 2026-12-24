# Blank panel applets after login (issue #601)

Status, 2026-12-23: root cause found and proven, fixed in Compiz (shipping in 12.26.4) and in GTK (prepared for upstream).
Tracking issue: [#601](https://github.com/crhy/spaced/issues/601).

## What users saw

After logging in, the Menu, the window list or Show Desktop could be blank. Restarting the panel, switching the theme or resizing
the panel brought them back. Nothing crashed: mate-panel and every applet process kept running. Each blank applet's X window was
1 pixel wide inside its full-size place in the panel (for example the Menu's window was 1x30 inside a 73x30 slot).

It is the same failure as [#479](https://github.com/crhy/spaced/issues/479) ("On Reboot Brisk Menu Missing"). The login-time
applet repair from 12.26.2-2 and the applet load retry from [#594](https://github.com/crhy/spaced/issues/594) do not touch it,
because the applet is not missing or dead, only squeezed.

On bigboy it happened after the automatic login at 4:16 a.m. on 2026-12-23 and was noticed at 11:20 a.m.

## The cause in one paragraph

At login Compiz is busy loading its plugins (on bigboy it ran at full CPU for its first 2.2 seconds, according to
`~/spaced-login-recorder/runs/20261223-041635-compiz6982`), so it handles X events late. Meanwhile mate-panel reparents each
applet's window (an XEMBED plug) into a GtkSocket and maps it. When Compiz then handles the plug's old CreateNotify, it finds a
viewable window and manages it as a top-level window, although the window is inside the panel by now. Handling the plug's old
ConfigureRequest, Compiz sends it a synthetic ConfigureNotify (ICCCM 4.1.5) with StructureNotifyMask, so mate-panel receives it
too. GDK in mate-panel stores that geometry as the plug's real one. When the GtkSocket then gives the plug its size,
`gdk_window_move_resize()` thinks nothing changes and sends no request, and GtkSocket never tries again. The X server keeps the
window 1 pixel wide while the panel and the applet both believe it has its full width.

## How it was found

1. The other session's gdb readings of bigboy's panel at 13:22 were the key constraint: for the Menu, GtkSocket's
   `current_width` was 73, GDK's cached width of the plug window was 73 and brisk-menu itself believed 73, while the X server
   had 1. So a resize had been lost between GTK and the X server, and something had told GTK a size that was not true.
2. A passive X protocol recorder (`scripts/tests/panel-race/xrec.c`, XRecord) was run on bigboy's display. It recorded a TV
   HDMI event at 14:53:40: every client got RRScreenChangeNotify, mate-settings-daemon re-applied the same 1920x1080 mode, and the
   panel and applets did nothing. So the TV events seen in Xorg.0.log about every 75 minutes are not the trigger.
3. Ruled out with measurements on bigboy: the GtkSocket windows still hold SubstructureRedirect (all event masks `0x5b8000`), so
   no other client could have resized a plug. Socket and plug windows share visual `0x57b` at depth 32, so the X server's implicit
   Composite redirection (which can refuse resizes with BadAlloc) does not apply. mate-panel's second X connection lives for
   1 ms at start-up. GDK keeps the position of foreign child windows in root coordinates (the Menu: x=0, y=1048), which is a GDK
   bug of its own (see below) but could not explain the gdb readings.
4. The other session's VMs and a new VM with the TV's 4K preferred mode, bigboy's panel settings, bigboy's Compiz profile and
   the 1080p switch at login did not reproduce it (30 logins clean).
5. A private, rootless Xorg with the dummy driver (`scripts/tests/panel-race/start-dummy-xorg.sh`, isolated from the real GPU
   and seat with bwrap) can switch from 3840x2160 to 1920x1080 like bigboy does at login. With bigboy's Compiz profile
   (`scripts/tests/panel-race/compiz-profile`) 7 of 40 logins broke: Show Desktop 1 px inside its 28 px slot.
6. Two broken logins were recorded with every request and event. Both show the same sequence (times in seconds, Show Desktop's
   plug window `0x1800007`):

```
27.418  mate-panel   ReparentWindow plug into its socket
27.420  mate-panel   ConfigureWindow plug x=0 y=0 w=1 h=30        (first, squeezed layout, X now has 1x30)
27.440  wnck-applet  ConfigureWindow plug w=28 h=30                (the applet asks for 28, redirected to the panel)
27.445  compiz       ChangeWindowAttributes plug event mask         (Compiz adds the plug from its old CreateNotify)
27.446  compiz       ConfigureWindow plug w=28                      (Compiz "constrains" its new managed window)
27.446  compiz       synthetic ConfigureNotify 28x30+0+0 -> wnck-applet AND mate-panel
27.446  compiz       ConfigureWindow plug w=200 h=200               (Compiz forwards the applet's request from before it was embedded)
27.454  mate-panel   synthetic ConfigureNotify 28x30 -> wnck-applet (GtkSocket answers the applet, no real resize follows)
```

   After the synthetic ConfigureNotify, mate-panel never sends a ConfigureWindow for the plug again.

## The code paths

Compiz (compiz-core 0.8.18):
- `src/event.c`, `case CreateNotify` calls `addWindow()` for the stale event.
- `src/window.c`, `addWindow()`: `XGetWindowAttributes()` reports `map_state == IsViewable` (the plug is mapped inside the
  panel), so the window becomes `managed` and goes through `mapWindow()` and `updateWindowAttributes()`.
- `src/event.c`, `case ConfigureRequest` with `w->managed`: `moveResizeWindow()` constrains the size and, for a request that
  changes nothing, calls `sendConfigureNotify()`, which uses `XSendEvent(..., StructureNotifyMask, ...)`.
- `src/event.c`, `case ReparentNotify` finally removes the window, too late.

GTK 3.24:
- `gdk/x11/gdkdisplay-x11.c`, ConfigureNotify translation: the synthetic event updates the foreign plug window's cached
  geometry (`window->width`, `window->x`).
- `gtk/gtksocket.c`, `gtk_socket_size_allocate()`: resizes the plug only when the allocation differs from `current_width`,
  records `current_width` either way, and drops X errors (`gdk_x11_display_error_trap_pop_ignored`).
- `gdk/gdkwindow.c`, `gdk_window_move_resize_internal()`: "bail early if no change" compares with the cached geometry, so the
  real request is never sent.

## The fixes

| Where | Change | State |
| --- | --- | --- |
| Compiz core, `patches/compiz/0006-core-unmanaged-reparented-windows.patch` | `addWindow()` treats a window that is no longer a child of the root like a destroyed one (kept in the list until its ReparentNotify, never managed, mapped, grabbed or given an input selection). `sendConfigureNotify()` does nothing for a window that is not top-level. Both cases are logged. | On release/12.26.4, Compiz `2:0.8.18-9+spaced12.26.4`. Upstream: [compiz-core!186](https://gitlab.com/compiz/compiz-core/-/merge_requests/186) |
| GTK 3.24, two commits | GDK ignores synthetic ConfigureNotify events for embedded foreign windows and keeps their position relative to their parent. GtkSocket always sends the plug's new size itself and reports X errors from configuring the plug instead of dropping them. | Prepared for upstream (gitlab.gnome.org), not shipped by Spaced |

Either fix alone prevents the failure. The Compiz fix removes the trigger, the GTK fix makes GTK robust against any window
manager that does the same.

`isTopLevelWindow()` costs one XQueryTree round trip. It runs once per window that Compiz adds and once per synthetic
ConfigureNotify, which Compiz sends only on map (for windows using _NET_WM_SYNC_REQUEST) and for client ConfigureRequests
that change nothing. Dragging a window never calls it: the move plugin uses `moveWindow()` and `syncWindowPosition()`, and no
installed Compiz plugin imports `sendConfigureNotify()`.

## Verification

40 logins per row on the private Xorg, bigboy's Compiz profile, 3840x2160 switched to 1920x1080 at a random 0.3 to 4 s:

| Compiz | GTK in mate-panel | Broken logins |
| --- | --- | --- |
| stock 0.8.18-9+spaced12.26.1 | stock 3.24.52 | 2, 4 (earlier runs 7, 5) |
| local build of the same source, unpatched | stock | 5 |
| local build of the same source with 0006 | stock | **0** |
| stock | local build of 3.24.52, unpatched | 1 |
| stock | local build with the GDK fix | **0** |

The unpatched local builds reproduce it, so the zeros come from the patches and not from the builds. In the traces of the patched
Compiz there is no synthetic ConfigureNotify for any embedded window, only for the panel's own top-level window.

Still to run: 40 logins with the Compiz packages from the 12.26.4 build itself, and the panel matrix (below).

## Other crashes found on the way

| Program | What happened | Fix |
| --- | --- | --- |
| Compiz (focuspoll plugin) | Aborted when the accessibility bus could not be reached (a stale `AT_SPI_BUS` root window property after at-spi-bus-launcher died): `AccessibilityWatcher()` passed the NULL connection to `atspi_set_main_context()` and libdbus aborted. | `patches/compiz-plugins-main/0003-focuspoll-no-a11y-bus.patch` (logs that focus following is off and carries on), [compiz-plugins-main!94](https://gitlab.com/compiz/compiz-plugins-main/-/merge_requests/94). The NULL check also belongs in at-spi2-core's `atspi_set_main_context()`, still unfixed upstream. Prepared. |
| gtk-window-decorator | Aborted when the session bus was unavailable: `init_settings()` used the NULL connection. | `patches/compiz/0007-gwd-null-dbus-connection.patch` (logs the reason, default shadow settings), [compiz-core!187](https://gitlab.com/compiz/compiz-core/-/merge_requests/187). |
| mate-settings-daemon | Crashed on exit, and logged two `G_IS_OBJECT` criticals at every logout: the housekeeping plugin is stopped twice (deactivate and finalize) and released its objects without clearing them. | [mate-settings-daemon#458](https://github.com/mate-desktop/mate-settings-daemon/pull/458). Tested: stock crashed once and logged the criticals every time, patched exited cleanly 3 of 3. |
| mate-panel | Leaked one reference per applet property read and logged `g_variant_ref: assertion 'value != NULL'` plus "Operation was cancelled" whenever a read was cancelled (this is what bigboy logged at 04:16:37). | [mate-panel#1632](https://github.com/mate-desktop/mate-panel/pull/1632) |
| GDK | Foreign child windows are tracked in root coordinates, and a window-scale change moves every GtkSocket plug out of its socket with them. | Part of the first GTK commit. |

## Errors that are still swallowed

- Compiz ignored every X error unless built with `DEBUG` (`errorHandler()` in `src/display.c`). Fixed by
  `patches/compiz/0009-core-log-x-errors.patch` (branch `compiz/faster-start-logged-errors`): each kind of error is logged
  once with the request and the resource, then again at 10, 100, 1000, ... errors of that kind. 3000 windows created and
  destroyed as fast as possible cause about 33,000 errors, which make 10 log lines.
- GtkSocket has 13 more `gdk_x11_display_error_trap_pop_ignored()` calls, all on plug windows that may already be gone
  (expected XEMBED races). Logging them would cost an X round trip each and a GTK built by Spaced, which Spaced does not
  ship, so they stay as they are. The upstream commit logs the one that mattered, the plug resize.
- mate-screensaver logs `gdk_pixbuf_calculate_rowstride: assertion 'width > 0'` at every TV HDMI event (it builds a
  background for a monitor of width 0). Not investigated further.

## Reproducing it

Everything is in `scripts/tests/panel-race/` (see its README). It is on the `release/12.26.4` branch until 12.26.4 is released. Nothing touches the desktop in use: the X server is private,
rootless, without access to `/dev/dri` or the seat, and every test session has its own HOME, runtime directory and buses.

```
DUMMY_MODULES=/path/with/drivers COMPIZ_PROFILE_DIR=scripts/tests/panel-race/compiz-profile \
  bash scripts/tests/panel-race/start-dummy-xorg.sh 97 &
PROFILE=bigboy COMPIZ_PROFILE_DIR=scripts/tests/panel-race/compiz-profile \
  bash scripts/tests/panel-race/login-trial.sh 97 3
```

`COMPIZ_BIN` picks another Compiz binary and `PANEL_LIBS` puts a GTK build in front of mate-panel only. Expect about one
broken login in ten with stock Compiz (4 of 40 with 12.26.1 in the last runs). `FREEZE=2` stops Compiz for two seconds
while the panel starts, but that does not reproduce the fault: 0 of 120 logins broke with 12.26.1, because the stale event
has to land between an applet's creation and its first resize, and a long stop moves it past that.

The 12.26.4 Compiz packages broke 0 of 40 logins in the release check (4 of 40 with 12.26.1 beside them), and the
12.26.5 build (start-up and X error patches) 0 of 80.

## Upstream

| Project | Change | State |
| --- | --- | --- |
| compiz-core (gitlab.com) | the 0006 fix | [!186](https://gitlab.com/compiz/compiz-core/-/merge_requests/186) opened 2026-12-23 |
| compiz-core (gitlab.com) | the 0007 gtk-window-decorator fix | [!187](https://gitlab.com/compiz/compiz-core/-/merge_requests/187) opened 2026-12-23 |
| compiz-plugins-main (gitlab.com) | the focuspoll fix | [!94](https://gitlab.com/compiz/compiz-plugins-main/-/merge_requests/94) opened 2026-12-23 |
| GTK 3.24 (gitlab.gnome.org) | the two GTK commits | needs a GNOME GitLab account |
| at-spi2-core (gitlab.gnome.org) | NULL bus check in `atspi_set_main_context()` | needs a GNOME GitLab account |
| mate-panel (GitHub) | applet property reference | [#1632](https://github.com/mate-desktop/mate-panel/pull/1632) opened 2026-12-23 |
| mate-settings-daemon (GitHub) | stop twice | [#458](https://github.com/mate-desktop/mate-settings-daemon/pull/458) opened 2026-12-23 |

## What is next

- Fleet task `s601b`: `scripts/panel-matrix-gate.sh`, every panel in every theme at 1366x768, 1600x900, 1920x1080,
  2560x1440 (scale 1 and 2) and 3840x2160 (scale 1 and 2), several logins each with Compiz's busy start induced, with crashes
  (core files and backtraces), process deaths, criticals and X errors collected into a report.
- Fleet task `s601c`: the same checks inside real Spaced VMs (lightdm, mate-session, every autostart).
- Compiz start-up: done. `docs/dev/COMPIZ-PERFORMANCE.md` on branch `compiz/faster-start-logged-errors` has the
  breakdown; patch 0008 halves the start-up work.

## How these fixes stay alive over releases

- Every rebuilt package is pinned at 990 from the Spaced origin
  (`scripts/gen-patched-pins.sh` -> `/etc/apt/preferences.d/spaced-patched-packages`,
  a conffile), so a Devuan update of the same package cannot replace the repair.
- `scripts/check-patched-upstream.sh` runs daily: when Devuan ships a newer version
  of a patched source it files "Devuan has a newer <name>: move our patches over".
- `make release` refuses to start on a divergence older than 14 days unless a reason
  is recorded in `config/patched-upstream-accepted.txt`.
- `tests/test_patch_guards.py` proves every patch is live in its pinned source, and
  the `panel-logins` release-gate step replays 40 logins with the candidate packages.
