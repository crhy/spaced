# 12.26 milestone verification: #476, #482, #471 on 12.26.3

Task s1264m3 (2026-12-22). These three 1.26-milestone issues are still open even
though fixes were merged (s1227a/s1228a for #476, s1228l for #482, s1228e for
#471). Every point the reporter raised is checked below against the merged
tree (origin/main, 12.26.3): how it was verified, and what is still open.
Issues are NOT closed here — Claude closes them after review.

Verification method: code reading on the merged tree plus the repository's own
tests (`python3 -m unittest`), and the GitHub state of the component repos.
No ISO/VM run was needed; nothing below claims a runtime result that was not
run on hardware.

## #476 — 12.26.2 App Preferences / theme issues

| Point | Status on 12.26.3 | Verified how |
|---|---|---|
| At least 6 themes visible at a reasonable window size, sizing uniform | Fixed in code; runtime confirmation open | `patches/mate-control-center/0003-show-shipped-theme-previews.patch` scales every card to the 128 px shipped tile on all three thumbnail paths (`theme_scale_to_card`, 4 occurrences); `tests/test_theme_previews.py` (6 tests) green. The merge-time probe counted 12 themes visible at the 790x560 default dialog; rhY's hardware confirmation is still asked for. |
| Invalid `g_object_unref(monitor)` on the borrowed monitor (crash contributor) | Fixed in code; runtime confirmation open | The patch has no `g_object_unref(monitor)`; `theme_desktop_scale()` reads a borrowed reference; `tests/test_theme_previews.py::test_the_monitor_reference_is_borrowed_and_never_unrefed` asserts it. Delivered in `mate-control-center 1.28.1-2+spaced12.26.2`. |
| Background tab crashes Appearance Preferences | Fixed in code (the unref above); runtime confirmation open | Same fix and test; the Background-tab crash on clean and upgraded profiles needs the hardware check rhY asked for. |
| No backgrounds display | Catalog complete on main; runtime confirmation open | `overlays/usr/share/mate-background-properties/spaced-linux.xml` lists 26 wallpapers and every path exists under `overlays/usr/share/backgrounds/spaced` (checked); `tests/test_wallpaper_slideshows.py` and `scripts/check.sh` assert the catalog. The symptom was on the 12.26.2 installed system. |
| Skybox not changing on theme switch (always the purple-with-stars one) | Fixed in code; runtime persistence open | `themes.json` names a `skydome_image` for spaced-clear, winxp, win7, win7-aero-dark and hyprspaced; `overlays/usr/local/bin/spaced-theme-opacity` `set_skydome()` switches the cube picture per theme, never replaces a user-chosen picture, and picks the 8k sibling when the desktop cannot hold 16k; `tests/test_sky_skyboxes.py` (7 tests) green. Reboot persistence on rhY's test machine is open. |
| Uneven tile sizes at 4K (old `mate-control-center 1.28.1-1`) | Fixed in the 1.28.1-2 package; code side verified | Card-scaling test above; the even grid ships in the rebuilt package. Hardware confirmation open. |
| Appearance Preferences comes up with no themes (inotify watcher exhaustion) | Fixed on main (12.26.4) | `overlays/etc/sysctl.d/70-spaced-watchers.conf` raises `fs.inotify.max_user_instances` to 1024; `tests/test_window_frames.py` asserts it. |
| Tiles sharp at 4K (draw from `preview@2x.png` as a scaled surface) | Open — themes session | The patch already loads `preview@2x.png` at scale >= 2 and scales to the card; the sharper 4K surface is the item rhY listed, owned by the theme-polish session (`scripts/render-*`, `overlays/usr/share/themes`). |
| Themes not showing folder/panels; messed-up Spaced transparency | Open — themes session | Theme content (#499 and the preview tiles); owned by the theme-polish session. Reported, not changed here. |

## #482 — Logan's Spaced Workspaces (spacedthemer)

| Point | Status on 12.26.3 | Verified how |
|---|---|---|
| Integrate as an optional component, not replacing LightDM | Done | `packages/spaced-themer` ships the vendored 1.5.1 app plus a `spaced-themer` enable/disable/status CLI; default OFF; `enable` writes only the XDG autostart entry. `tests/test_spaced_themer.py` (8 tests) green; wired into `dependency.json`, `scripts/iso/build-local-packages.sh` and the `check.sh` exact-set. |
| Debounce workspace changes | Verified in the vendored app | `debounce_ms = 250` in the built-in default config. |
| Preserve original settings | Verified in the vendored app | `originals.json` saved on start, restored on clean exit, recovered after a crash (`Originals`/`restore`). |
| Coordinate with the theme tooling so they do not overwrite each other | Verified | The daemon waits out the theme monitor's restore (`startup_delay = 3`) then puts the saved wallpaper back; `docs/notes/spacedthemer-integration.md` records the coordination with `spaced-theme-monitor`. The review named `spaced-switch-theme`; the app coordinates with the theme monitor's restore window. |
| Track and stop only the Conky processes the app started | Partial — upstream default | The app tracks its own conky PIDs and stops them with `killpg`, but the shipped default `killall_conky = true` kills every conky the user runs (the app's documented behaviour, configurable to `false`). Upstream default; reported. |
| Clean up timers and children on exit | Verified in the vendored app | Restore on exit; conky process groups terminated (SIGTERM, then SIGKILL). |
| Video wallpaper opt-in | Open — later | Per the discussion; not in 1.5.1. |
| Acceptance runtime tests (four workspaces, rapid switching, slideshow timing, logout/reboot persistence, disable/restore, idle CPU) | Open — need a live desktop session | The integration note records the daemon watches X root-window properties with no polling (no idle CPU cost) and the originals restore covers persistence; the four-workspace/rapid-switch/slideshow-timing runs need a real session. |
| Release the component, pin the artifact, publish to APT | Open — blocked upstream | `crhy/spacedthemer` is an empty repo (no release, tag or licence); blocked on rhY/Logan. |
| Default config referenced the removed Euclid wallpaper | **Fixed in this task** | The vendored default pointed workspace 2 at `/usr/share/backgrounds/spaced/euclid-galaxy-garland.jpg`, which spaced-wallpapers does not ship (the ESA Euclid pictures were removed in 12.26.2). It now points at the shipped `spaced-orbit-4k.jpg`; the new `tests/test_spaced_themer.py::test_every_default_config_wallpaper_is_shipped` checks every wallpaper the built-in default names is really shipped (it failed on the Euclid path before the fix, passes after). |

## #471 — Spaced Monitor not showing Intel GPU performance

| Point | Status on 12.26.3 | Verified how |
|---|---|---|
| Keep the monitor unprivileged; compare the pinned artifact with upstream | Verified | `docs/notes/spaced-monitor-intel-gpu-471.md`: the pinned 0.1.11 SHA matches the v0.1.11 release asset; the release has the unprivileged i915 reader (`rc6_residency_ms`, `gt_*_freq_mhz`, RAPL) and no xe paths. The pin on main is still 0.1.11 (`scripts/check.sh` asserts it). |
| Extend discovery beyond card0 / the actual driver layout | Open — unreleased | The xe frequency discovery (globbed `tile*/gt*/freq0/{act,cur,rp0}_freq`) is on `crhy/spacedmonitor` branch `strata/s1228e-spaced-monitor-intel-gpu` (pushed, not released). |
| Measurement distinction: rc6 estimate labelled, unavailable shown as unavailable, RAM not VRAM | Open — unreleased | Same branch; the note records the `usage_note` label and the honest None → "—" semantics. |
| Fixtures: missing/unreadable counters, counter reset, suspend/resume | Open — unreleased | `tests/test_intel_gpu.py` in the branch; component-side. |
| Real Intel idle/load check as an ordinary user | Open — needs rhY's Intel machine | This host has no Intel GPU (NVIDIA 4070 Ti SUPER + AMD Raphael 610M). |
| Release 0.1.12, bump the pin, publish to APT | Open | Latest `crhy/spacedmonitor` release is v0.1.11 (2026-12-10); no 0.1.12 tag exists. The pin moves with that release. |

## What this task changed

- `packages/spaced-themer/usr/local/bin/spaced-workspaces`: the built-in default
  config's workspace-2 wallpaper now points at the shipped
  `spaced-orbit-4k.jpg` instead of the removed `euclid-galaxy-garland.jpg`.
- `tests/test_spaced_themer.py`: new
  `test_every_default_config_wallpaper_is_shipped` (reproduced the failure on
  the Euclid path, passes after the fix).
- `docs/notes/spacedthemer-integration.md`: records the one-line divergence from
  the byte-identical upstream vendoring and the fixed wallpaper reference.

Nothing in the theme-polish session's files (`overlays/usr/share/themes`,
`spaced-themes`, `scripts/render-*`, `docs/THEME-POLISH.md`) was touched.

## Still open (bigger, listed not fixed)

- #476: hardware confirmation of the Background-tab crash, skybox persistence
  and the >= 6 visible themes on 12.26.2-3/12.26.3; the sharp-at-4K tile surface
  and the folder/panel preview content (themes session).
- #482: the upstream licence/release decision (rhY/Logan), the appearance-panel
  toggle, video/slideshow theming, and the pinned-artifact migration once
  crhy/spacedthemer has a release.
- #471: the spacedmonitor 0.1.12 release, the pin bump and the APT publish, and
  the real Intel idle/load check on rhY's machine.