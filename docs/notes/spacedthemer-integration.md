---
name: spacedthemer-integration
description: Logan's Spaced Workspaces theming app (crhy/spacedthemer, discussion #411) lands as the optional spaced-themer package (issue #482): installed but OFF, enabled by one XDG autostart entry, sysvinit-safe; rhY License 1.0 since 2026-12-22
metadata:
  type: project
---

Issue #482, discussion https://github.com/crhy/spaced/discussions/411. The
2026-12-15 review conclusion: integrate Logan's theming app as an **optional**
desktop component (per-workspace wallpaper and Conky); replacing LightDM is not
required. It ships as `packages/spaced-themer`, a locally authored package
installed into the image but OFF until enabled.

## What spacedthemer does today

`spaced-workspaces` (v1.5.1) gives each Compiz cube face its own wallpaper,
Conky widgets, desktop-icon set, icon theme, mouse pointer, fonts and
apps-menu button. Compiz keeps ONE wide desktop split into viewports, so the
app derives the current face from `_NET_DESKTOP_VIEWPORT` /
`_NET_DESKTOP_GEOMETRY` and watches X root-window property changes through
libX11 via ctypes — no polling, so it idles at no CPU cost. It sets the
wallpaper through MATE's own `org.mate.background picture-filename` key (the
same one Spaced's theme tools and Appearance Preferences use) and coordinates
with `spaced-theme-monitor`: it waits out the theme restore, then puts the
saved wallpaper back. `spaced-workspaces-settings` is a plain GTK 3 window for
all of it, including the "Start at login" switch. Conky itself is optional
(`apt install conky-all`).

Upstream is crhy/spacedthemer (tracking issue crhy/spacedthemer#1), currently an
**empty repository** — no commits, no releases. The real source is Logan's
`spaced-workspaces-1.5.1.tar.gz` (MediaFire); it was cloned read-only into
`build/spacedthemer-src/` and vendored byte-identical into
`packages/spaced-themer/`.

## Runtime deps

- `spaced-workspaces` (daemon): Python 3 + libX11 (ctypes); it shells out to
  `gsettings` (wallpaper/theme), `xrdb`/`xsetroot` (pointer/theme), `fc-list`
  (fonts) and `caja` (desktop) — all already part of the MATE desktop — and to
  `conky` when a workspace lists one.
- `spaced-workspaces-settings` (GUI): Python 3 + GObject introspection
  (`gi.repository` Gtk/GdkPixbuf/GLib/Pango), i.e. `python3-gi` +
  `gir1.2-gtk-3.0`.

So the package's hard `Depends` are `python3, python3-gi, gir1.2-gtk-3.0`;
`conky-all` is a `Recommends`. The desktop tools above ship with the MATE
desktop group, and the daemon degrades gracefully (and logs) when one is absent.

## Licence of every asset

**Decided by rhY on 2026-12-22:** the app and its Conky samples ship under the rhY License 1.0, like the rest of
Spaced, with Logansfury named as author. No statement from Logansfury is on record here yet. The text below is the
state before that decision.

There is **no licence anywhere**: no LICENSE file, no copyright header, no SPDX
identifier in the daemon, the settings window, the two Conky samples, the
.desktop file, install.sh/uninstall.sh or the README — and the empty
crhy/spacedthemer repo has no history to infer one from. The app is "built for
Spaced Linux" by Logan but its terms are unstated. The wallpapers its default
config references (`/usr/share/backgrounds/spaced/*.jpg`) are owned by
spaced-wallpapers and already under Spaced's own terms.

**Before this package is published** (to the APT archive or a shared ISO), rhY
and Logan must settle a licence for the spacedthemer code and Conky samples —
add a LICENSE or confirm they ship under the distribution's terms. Until then
the assets are vendored byte-identical and the gap is recorded here.

## What had to change to be a Spaced package

- **Paths.** The upstream installer is user-scoped (`~/.local/bin`,
  `~/.config`). The package installs system-wide like the other Spaced apps: the
  two binaries to `/usr/local/bin`, the Conky samples to
  `/usr/share/spaced-themer/conky/`, and the menu entry to
  `/usr/share/applications/spaced-workspaces-settings.desktop`. The app itself
  is byte-identical except one line of its built-in default config: the
  workspace-2 wallpaper, which upstream points at the removed Euclid picture
  (see below). The daemon still
  reads its config and Conky files from `~/.config/spaced-workspaces/`, so the
  shipped samples are a starting point the user (or the settings window) copies
  from.
- **Sysvinit-safe autostart, XDG only** ([[spaced-no-systemd]]). There is no
  init script and no service. The component ships **installed but OFF**: the
  package writes no autostart entry. A new `spaced-themer` CLI
  (`enable`/`disable`/`status`) creates or removes the single XDG autostart
  entry `~/.config/autostart/spaced-workspaces.desktop` — byte-for-byte the same
  one the settings window's "Start at login" switch writes, so either control
  keeps the same state. The MATE session starts it from XDG autostart; nothing
  here reaches for an init system or systemd.
- **Follows the desktop theme** ([[spaced-apps-follow-theme]]). The settings
  window is plain GTK 3 with no own colour scheme, so it takes the active desktop
  theme. The only hardcoded colours are the daemon's two status colours;
  matching them to the live theme is a follow-up, not a blocker.
- **Optional, not core.** It is deliberately **not** in spaced-meta's Depends
  and not in `config/packages.yaml`. It is built by
  `scripts/iso/build-local-packages.sh` (`stage_spaced_themer`) and listed in
  `dependency.json`'s `localDebianPackages.sources`. When crhy/spacedthemer gets
  a real release, the component can move to the pinned external-artifact path
  used by spaced-monitor/spaced-welcome.

## Left for later

- An enable toggle in a dedicated Spaced appearance-settings panel; today the
  switch lives in the app's own settings window plus the `spaced-themer` CLI.
- Fixed (12.26.3 verification): the default config used to reference
  `/usr/share/backgrounds/spaced/euclid-galaxy-garland.jpg`, which
  spaced-wallpapers does not ship (the ESA Euclid pictures were removed in
  12.26.2). The vendored default now points workspace 2 at the shipped
  `spaced-orbit-4k.jpg`; `tests/test_spaced_themer.py` checks every wallpaper
  the built-in default names is really shipped.
- Per-workspace video/slideshow wallpapers, and matching the two status colours
  to the live theme.

## 1.6.0 (2026-12-22)

The settings window uses `spaced_family_style` when it is installed and the plain GTK theme otherwise. Settings that
change while the daemon runs count as the user's own (`Originals.notice`). `tests/test_spaced_workspaces_live.py` runs
a whole session on a private screen.

## 1.7.0 (2026-12-27)

Logansfury's 1.7.0 (discussion #411) merged into the Spaced copy (#621): a slideshow, a live video and a panel layout
and background for each workspace. Changed here: the new groups use the family cards, the daemon still sleeps for a
minute when it has no widget or video to look after, and the line it wrote to `/tmp/startup-status.log` is gone,
because a fixed name there can be a link placed by another user. mpv stays optional (Suggests).
