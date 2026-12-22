# HiDPI and 4K scaling (#460)

How Spaced Linux scales the desktop, every scaling knob and who owns it, the
half-resolution wallpaper bug fixed in 12.26.1-2, and the numbers measured in
a 3840x2160 virtual machine.

## The measured bug: wallpaper drawn at half resolution

On bigboy (2026-12-12) at 3840x2160 with `window-scaling-factor 2`
(`Xft.dpi 192`, `QT_SCALE_FACTOR=2`), the desktop drew the 3840x2160 wallpaper
at 1920x1080 and stretched it. A root-window screenshot matched the image
downscaled to 1920x1080 and upscaled again (RMSE ~0.009-0.012 on five
bare-wallpaper patches) far better than the real 4K image (RMSE ~0.045-0.062):
every 4K wallpaper was shown at 1080p.

Cause, in Caja's desktop (`eel/eel-background.c`, shipped in the caja package) -
two layers, both measured:

1. `drawable_get_adjusted_size()` returned `WidthOfScreen / scale` - logical
   pixels, not device pixels - and GTK paints the widget with a device-scale
   CTM (2x), which stretched that half-resolution surface over the screen.
2. Making the surface device-sized alone is not enough: `mate_bg_create_surface()`
   draws through `mate_bg_draw()` with `root = TRUE`, whose `draw_each_monitor()`
   path paints each monitor's *logical* rectangle (`gdk_monitor_get_geometry()`)
   into the destination. On a 2x screen a device-sized 3840x2160 surface
   therefore receives the picture only in its top-left logical 1920x1080
   quadrant and the background colour everywhere else - verified by dumping
   `bg_surface` from a diagnostic build: the dump was 3840x2160 with the
   wallpaper trapped in the top-left quarter.

mate-settings-daemon's background plugin divides by the scale the same way
(`msd-background-manager.c`), but it is dormant here: `draw_background()`
returns early while the Caja desktop window exists, and Caja is the drawer in
a normal session. The patch therefore targets `eel-background.c`.

## The fix (12.26.1-2, caja 1.26.4-3+spaced12.26.1)

`patches/caja/0004-hidpi-desktop-wallpaper-device-resolution.patch` makes
four edits, all inert at scale 1:

1. `drawable_get_adjusted_size()` returns device pixels (the `/ scale`
   division is identity at 1x), so the desktop surface is built at the
   screen's full resolution.
2. `eel_background_ensure_realized()` no longer builds the scaled desktop
   surface with `mate_bg_create_surface()`: it renders the wallpaper into a
   device-sized pixbuf with `mate_bg_draw(bg, pixbuf, screen, FALSE)` -
   `root = FALSE` takes the `draw_once()` path, which fills the whole
   destination - and wraps that pixbuf in an ARGB32 image surface whose
   device scale is 1.
3. `eel_background_draw()` reads the paint's actual mapping for the desktop -
   the widget CTM (`cairo_get_matrix`) and the device scales of the target and
   source surfaces (`cairo_surface_get_device_scale`) - and undoes their
   product. Cairo maps each source pixel through
   `device = ds_target * CTM * (px / ds_source)`, so scaling by
   `(ds_source / ds_target) / CTM` maps the device-sized surface one-to-one
   onto the screen whether the scale lives in the CTM or in a surface's
   device scale.
4. `init_fade()` skips the wallpaper crossfade above 1x: the crossfade
   composites its surfaces without accounting for the scale and would show a
   stretched picture. Wallpaper changes are instant at 2x instead of
   animated wrongly.

Delivered as an APT package revision of Caja (1.26.4-3+spaced12.26.1), so
installed systems get it without a new ISO.

The paint mapping was verified on the host before the VM run: under Xvfb at
3840x2160 with `GDK_SCALE=2`, the paint target reported a device scale of 2
with an identity CTM, and a device-sized surface painted after inverting that
device scale (`cairo_scale(cr, 1/2)`) landed exactly one-to-one - probe pixels
and quadrant boundaries appeared at their exact device coordinates in a root
screenshot.

## VM measurement: scripts/vm/4k-wallpaper-rmse.sh

Method:

- Boot the live ISO at 3840x2160 (KVM, `-vga std` with `VGA.xres/yres` like
  `iso-smoke-kvm-4k`, 4096 MiB, 2 CPUs), log in as the live user.
- Build caja 1.26.4-3+spaced12.26.1 inside the guest from the pinned source
  (`dpkg-source -x`, apply `patches/caja/0001..0004` via a quilt series,
  `dpkg-buildpackage` against Devuan ceres) and install the four new packages.
- Force `org.mate.interface window-scaling-factor 2`. Auto-detect returns 1
  on a VM (the monitor's reported millimetre size is bogus, and auto needs a
  physical density above ~173 dpi on both axes plus 1440 logical rows), so the
  explicit setting is what puts the session at 2x. mate-settings-daemon
  publishes `Gdk/WindowScalingFactor` live: `xsettings_callback` special-cases
  the scaling key, re-reads it and notifies XSETTINGS, so a restarted Caja
  runs at scale 2.
- Set a generated 3840x2160 fine-detail test wallpaper (`picture-options
  zoom`), restart Caja, screenshot the bare desktop with `import -window root`.
- Compare five 256x256 patches (right of the icon grid, above the panel)
  against the full-resolution image and against a 1080p round trip (LANCZOS
  downscale then upscale). Pass: mean RMSE vs full resolution < 0.02 and
  better than the round trip.

The screenshot's panel band height independently confirms the session ran at
2x: the panel is 30 px at 1x and 60 px at 2x, so a passing RMSE cannot be a
vacuous scale-1 pass.

### Results

| Run | Mean RMSE vs full resolution | Mean RMSE vs 1080p round trip | Panel band | Verdict |
|-----|------------------------------|-------------------------------|------------|---------|
| 3840x2160, scale 2, final patch | 0.0 | 0.0464 | 60 px | PASS |

Every one of the five 256x256 patches equals the source image exactly
(RMSE 0.0) while the 1080p round trip scores 0.039-0.049, so the pass cannot
be a vacuous scale-1 or downscaled pass. Artifacts land in
`build/test-artifacts/4k-wallpaper-rmse/` (`rmse.json`, `screen.ppm`,
`guest.log`).

## Scaling knob inventory

| Knob | Who sets it | At 1x | At 2x | Who reads it |
|------|-------------|-------|-------|--------------|
| `org.mate.interface window-scaling-factor` | user (control-center); GPU Manager offers 2 after a confirmed move onto a 4K-or-wider screen still at 1x (task r12hd, #439 item 7) and remembers the answer; default 0 = auto | 0/1 (auto picks 1 unless physical density > ~173 dpi both axes and >= 1440 logical rows) | 2 | msd-xsettings (publishes live), `spaced-dock-supervise`, `spaced-window-frame-scale` |
| XSETTINGS `Gdk/WindowScalingFactor` | msd-xsettings on every interface-schema change | 1 | 2 | GDK 3: monitor scale factor, widget draw CTM |
| XSETTINGS `Xft/DPI` | msd-xsettings: base dpi (user font-DPI setting, else the X server's, clamped) x scale | 96 | 192 | GTK 3 font sizing, other Xft clients |
| XSETTINGS `Gdk/UnscaledDPI` | msd-xsettings: base dpi (scaled dpi / scale) | 96 | 96 | GDK |
| XSETTINGS `Gtk/CursorThemeSize` | msd-xsettings: cursor size x scale | base | 2x base | GTK |
| `QT_SCALE_FACTOR`, `QT_FONT_DPI` | msd's `scale_change_workarounds` when `window-scaling-factor-qt-sync` (default true) and scale is 2, via `g_setenv` plus the session manager `Setenv` D-Bus call; propagation to later-launched apps depends on the session manager implementing it | unset/1 | 2 (env reach is best-effort; bigboy had it set) | Qt 5 apps |
| `QT_QPA_PLATFORMTHEME=gtk3` | `overlays/etc/profile.d/spaced-application-theming.sh` (Xsession.d 40) | gtk3 | gtk3 | Qt: route through GTK theming |
| `QT_AUTO_SCREEN_SCALE_FACTOR=1` | `install-spaced-linux` (installer context only) | 1 | 1 | Qt auto scale |
| `GDK_SCALE`, `GDK_DPI_SCALE` | `spaced-dock-supervise` pins both to 1 for Cairo-Dock: with 2x MATE scaling Cairo-Dock doubled its own geometry, so the dock preset is scaled instead (12.26, #445-era work) | 1 | 1 (forced) | Cairo-Dock (GTK 2) |
| Desktop scale for frame metrics | `spaced-window-frame-scale` (#445): reads `window-scaling-factor`, else `Xft.dpi/96`; doubles frame distances and borders, centres glyphs, symlinks 2x artwork from `/usr/share/spaced-themes/hidpi-2x`; marker `.spaced-frame-scale` | 1x metrics | 2x metrics | Marco/gtk-window-decorator path |
| Compiz window decorations | `gtk-window-decorator` forces GDK's window scale to 1 (noted in `spaced-window-frame-scale`), so the frame script compensates by doubling metrics | 1x drawing | 1x drawing, 2x metrics | window frames |
| GTK 2.x apps generally | no global env is set; GDK 2 ignores XSETTINGS scaling | native | native (small on 4K) | - |
| Electron/Chromium apps | no `--force-device-scale-factor` anywhere in Spaced | native | native (small/blurry on 4K) | - |
| Flatpak apps | session environment is inherited; `25spaced-flatpak-exports` only extends `XDG_DATA_DIRS` | session env | session env | GTK 3 flatpak apps pick up XSETTINGS themselves; Electron-based ones do not scale |

Session wiring: `overlays/etc/X11/Xsession.d/` runs 05 (reset session env),
25 (Flatpak exports), 35 (GPU roles), 40 (application theming exports).

## Giant text and blurry icons: causes

**Wallpaper** - the measured bug above; fixed.

**Text** - the suspect pairing is `window-scaling-factor 2` together with
`Xft/DPI 192`: GTK 3 converts point font sizes through the screen resolution
(the published Xft DPI) and then scales the whole widget by the monitor scale
factor, so text can end up at roughly 4x the 1080p baseline. mate-settings-daemon
publishes the scaled DPI by design (`scaled_dpi = base x scale`), and Spaced
does not override it; whether the result reads as "giant" on a given panel is
a session observation, recorded under VM observations below. Fixing it would
mean changing what msd publishes or adding a GDK-side compensation, and
mate-settings-daemon has no build path on the current host (unmet build-deps,
no sudo), so this is documented rather than patched here.

**Icons** - Spaced's own icon themes (`overlays/usr/share/icons/Spaced-Icons-*`)
are scalable SVG (a `scalable/` directory, no fixed-size PNGs), and the shipped
`papirus-icon-theme` (config/packages.yaml) is SVG too, so theme icons stay
crisp at 2x. Blur at 2x comes from fixed-bitmap icons shipped inside
third-party apps and from toolkits that do not scale (GTK 2, Electron), not
from Spaced's themes.

**Docks and frames** - Cairo-Dock runs unpinned-scaling with a scaled preset
(12.26 changelog); window frames double their metrics at 2x (#445) because
`gtk-window-decorator` forces GDK scale 1.

**Panel applets and Brisk menu** - GTK 3, so they follow `Gdk/WindowScalingFactor`
and the Xft DPI like every other GTK client; the VM observations below show
what that looks like at 2x.

## VM observations

The 3840x2160 run of `scripts/vm/4k-wallpaper-rmse.sh` (window scale forced
to 2, generated fine-detail wallpaper, `picture-options zoom`) measures:

- The session ran at 2x: `window-scaling-factor` reads 2 after the restart and
  the panel band in the screenshot is 60 px (30 px at 1x).
- The wallpaper renders at full device resolution: all five sample patches
  equal the source image exactly (RMSE 0.0); the same image downscaled to
  1080p and upscaled again scores 0.039-0.049.

Limitations of the headless proof: the Brisk menu needs a click to open and no
Flatpak app is installed in the fresh live session, so those two views are not
captured; the desktop screenshot shows the panel, the desktop icons and the
wallpaper at 2x, and its panel band and wallpaper patches are measured above.

## Limits and follow-ups

- The scaled desktop path draws the wallpaper once across the whole desktop
  surface (`mate_bg_draw` with `root = FALSE`), not per monitor; on a
  multi-monitor setup with mixed scale factors the one-to-one mapping is
  exact only for uniform scaling.
- A live scale-factor change without a session restart leaves the desktop
  surface at its old size until Caja unrealizes it; MATE scaling changes are
  applied at session start in practice.
- The wallpaper crossfade is disabled above 1x (instant wallpaper changes).
- mate-settings-daemon's background plugin carries the same `/ scale`
  division; it is dormant while the Caja desktop window exists, but it would
  resurface if that window ever disappeared.
- Giant text, if confirmed on a real panel, needs a decision about the scaled
  Xft DPI msd publishes - outside what can be built and tested on the current
  host.