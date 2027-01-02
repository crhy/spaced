# Spaced Linux resolution record

This file records current resolutions of recurring issues across Spaced releases. Use the [subsystem map](SUBSYSTEMS.md) for ownership and delivery, and the [Compiz guide](COMPIZ.md) for rendering, recovery and upstream strategy. Published release evidence remains in its dated review; later issue decisions are recorded in the [10.26.6 post-release audit](../releases/10.26.6/10.26.6-POST-RELEASE-AUDIT.md).

Current theme architecture is documented in [MATE-theming.md](MATE-theming.md). Current palette and color ownership are documented in [THEME-COLORS.md](THEME-COLORS.md).

This record tracks the current tree; update it with the implementation.

### 11.26.3 working-tree follow-up (not published)

Encrypted root #420 now includes `cryptsetup-initramfs`. The post-fstab guard
checks the root mapping against `luksUuid`, never the inner filesystem UUID or
GPT PARTUUID. Missing mappings use `none` for a genuine passphrase prompt;
conflicting mappings and missing referenced keyfiles stop installation. Existing
supported keyfiles are restricted to mode 0400. This is not the unverified f049
fallback implementation: the shipped 11.26.2 Calamares fstab module was inspected
in a disposable live VM and uses `luksUuid` and `none` itself. Fresh encrypted
BIOS/UEFI boot tests, key enrollment and initramfs-content checks remain pending.

FreeCAD #425 now uses a per-user app override, not the proposed system-only
file: this covers both user and system Flatpak installations. The helper merges
only `QT_LOGGING_RULES=qt.accessibility.atspi=false`, preserves unrelated keys,
and leaves custom logging rules and symlink-managed overrides for manual review.
Read/write failures remain retryable; login and successful wrapper installs run
the migration. Tests include the real Flatpak override command in a temporary
profile. Sustained editing and installed-image validation remain release gates.

Calendar #428 has explicit selected-date rules, including focus/backdrop states,
using the semantic selection colors rather than inherited shaded backgrounds.
A real GTK probe reproduced insufficient contrast before the change and passes
for all 13 themes afterwards. Adjacent-month and disabled states are excluded;
actual panel-popup visual acceptance remains pending.

#427 demonstrates that installing the session guard in settings `postinst`
alone is too late for skipped-revision upgrades. The candidate elogind build
now uses `dh_installinit --no-stop-on-upgrade`, tested against generated
maintainer scripts, and Spaced Update establishes protection before pending
configuration. Keep the older delivery record below as historical evidence,
not proof that the ordering regression was solved. Real upgrade VM gates are
still pending.

Spaced Update now keeps a conditional elogind restart notice visible on both
update tabs, outside transient status messages and collapsed logs. It explains
session symptoms and terminal restart recovery, and warns users to wait until
package installation has stopped before restarting. This is guidance, not
transaction-specific detection of a pending reboot.

#422 also requires protection independent of the selected desktop theme.
The new `/usr/local/bin/xkill` wrapper scopes the red-X theme to xkill itself;
a private Xvfb test verifies actual cursor pixels under Adwaita. Server-font
fallback work remains open. OrcaSlicer's #423 helper is integrated with
success-only completion markers and scoped per-user overrides. See the
[release checkpoint](../releases/11.26.3/11.26.3-RELEASE-PLAN.md) for limitations and remaining gates.

| Area | Current resolution | Main implementation |
|---|---|---|
| The background chooser lists the same wallpaper twice and the Spaced wallpapers have no slideshow stack (#463, 12.26.1-2) | The MATE picker builds its list purely from the shipped background XML catalogs and keys it by the literal `<filename>` string, so two different paths to the same image show twice. The `.png` alias symlinks `scripts/iso/optimize-wallpapers.sh` created to preserve old selections (#443) were exactly that duplicate path. Rule: **the catalog stays the single source of images; no alias symlinks ship, and stale alias selections are rewritten at login by `migrate-desktop.py`, which never touches wallpapers outside `/usr/share/backgrounds/spaced`.** Each wallpaper group now also has a slideshow-stack entry like the Cosmos one: GNOME-style `<background>` XML with two or more slides, 1795 s per image, 5 s transitions, looping back to the first slide; the GRUB wallpaper stays a single picture. Delivered as an APT package revision of the wallpapers (spaced-wallpapers 2026.12-2). | `scripts/iso/optimize-wallpapers.sh`, `overlays/usr/share/mate-background-properties/spaced-linux.xml`, `overlays/usr/share/backgrounds/spaced/slideshows/`, `tests/test_wallpaper_slideshows.py` |
| Windows Network discovery disappears again after a network connection (#432, 11.26.4) | The dispatcher repaired only `smbd`, and its healthy-Samba fast path skipped `spaced-wsdd`; starting a daemon without closing the dispatcher lock also let the daemon retain that lock. Worse, the two-machine gate disabled NetworkManager on its LAN and manually restarted both services, so it could not exercise the failed path. Rule: **the gate must trigger production recovery, never reproduce recovery as test setup.** The dispatcher now recovers Samba first and WSDD second, advertises only a healthy Samba service, respects disabled services, and closes the lock descriptor in children. The gate stops both services and activates a real NetworkManager profile, then waits for the dispatcher alone to recover them before testing Caja/GVfs discovery and copies. | `90-spaced-samba-ready`, `scripts/vm/qemu/network-services-gate.sh`, `tests/test_samba_network_dispatcher.py`, `tests/test_samba_network_gate.py` |
| Duplicate `wsdd` and a duplicate D-Bus session bus on every boot (#424, 12.26.2) | Two first-party defects, both reproduced in a live 12.26.1 VM and fixed. (1) The rc runlevel link and the NetworkManager dispatcher both call `spaced-wsdd start` from the same DHCP event, and `status` trusts only `/run/spaced-wsdd.pid`, so a race or a stale pidfile spawns a second ~42 MiB daemon in 2 of 3 boots. Rule: **the start path itself must hold an exclusive lock and skip when a daemon is already running, and the backgrounded daemon must close the lock descriptor.** `spaced-wsdd start` now `flock`s a lock file, checks `wsdd_running()` (pidfile `kill -0`, else `pgrep -f "^python3 /usr/bin/wsdd"`), and starts the daemon with `8>&-`. (2) `27spaced-portal-guard` ran at Xsession position 27, before `75dbus_dbus-launch` set `DBUS_SESSION_BUS_ADDRESS`, so the portal guard's GLib call autolaunched a second session bus (and its `xdg-permission-store`) on every boot. Rule: **a session fragment that uses D-Bus must run after the fragment that sets the session bus.** The guard moved to `80spaced-portal-guard`. Proven over 3 live-VM boots of the fixed ISO: one wsdd, one session bus, one permission-store, no autolaunch, idle at 11.26.3-level memory (mean 1100.4 MiB vs 12.26.1's 1112.5). | `overlays/etc/init.d/spaced-wsdd`, `overlays/etc/X11/Xsession.d/80spaced-portal-guard`, `scripts/iso/build-local-packages.sh`, `tests/test_spaced_wsdd_init.py`, `tests/test_portal_guard.py`, `docs/benchmarks/12.26.2-idle-regain.md` |
 | LAN printers are absent on Spaced clients (#435, 11.26.4) | `cups-browsed` is a separate Ceres package and was not in the image contract; current defaults create queues only for local IPP-over-USB devices. Rule: **rolling-distribution defaults that define a core feature must be pinned as Spaced policy and exercised across two machines.** The meta package now requires `cups-browsed`; Spaced explicitly selects `CreateIPPPrinterQueues All` unless an administrator already chose a value; image and upgrade hooks enable the SysV services. The two-machine gate advertises a driverless IPP printer, requires DNS-SD discovery and an automatic queue on the other VM, submits a real CUPS job, and verifies a nonempty document arrived. | `config/packages.yaml`, `spaced-configure-printing`, settings-package `postinst`, `scripts/tests/printing-network-test.sh`, `scripts/vm/qemu/network-services-gate.sh`, `tests/test_printing_network.py` |
| The CUPS test page prints a text block over the Spaced design (#495, 12.26.2-3) | cups-filters' `/usr/share/cups/data/testprint` banner carries a `Show` line, and bannertopdf stamps the printer and job fields as a monospace block over the Spaced page: it covered the end of section 02 and all of section 03, and the make-and-model line ran off the right edge (reproduced on rhY's Brother HL-L2480DW, driverless, Letter, 2026-12-16, through a scratch CUPS queue and `cupsfilter`). Rule: **the test page carries its own information; the CUPS banner overlay stays off.** The settings package diverts the Debian banner to `testprint.distrib` and ships one with only `#PDF-BANNER` and `Template default-testpage.pdf` (no `Show` line); the page, the selector and the divert from #441 are unchanged, and the rendered Letter and A4 pages are tested to contain exactly the template's text at the template's page size. | `overlays/usr/share/cups/data/testprint`, settings-package `DEBIAN/preinst`/`DEBIAN/postrm`, `scripts/iso/build-local-packages.sh`, `branding/print-test/README.md`, `tests/test_print_test_page.py`, `tests/test_printer_state_reasons_diversion.py` |
| cups-browsed balloons to GBs of RAM on machines with shared LAN printers (#495, 12.26.2-6) | The daemon runs four threads and glibc grows a separate mmap'd heap (thread arena) per thread under the discovery/event churn: reproduced with ten instances against a scratch CUPS with a real Brother HL-L2480DW on the LAN, RSS hit 2.8 GB in three minutes (15-19 MB/s), the churn driven by a rename storm over the discovered queue names (~43,000 renames each way across the ten instances in the repro). The system daemon on the reference machine reached 3191 MiB and was earlyoom-killed. The growth is arena retention of the churn, not a code leak - every path frees, and smaps showed 18 anon regions over 60 MB, 14 of them contiguous, fully resident, 128 MB-aligned (glibc's `HEAP_MAX_SIZE`). Rule: **a long-running multithreaded daemon whose churn is inherent gets its thread arenas capped; glibc's per-thread heaps must not grow without bound.** The settings package diverts Debian's init script and ships a wrapper that exports `MALLOC_ARENA_MAX=1` before starting the daemon: 14x less growth under the same reproduced load and flat RSS in the single-daemon case, with LAN discovery unchanged (the gate's driverless cases plus the new case j, which fails if the daemon passes 100 MB or grows over 5 MB/min in three minutes). Upstream is OpenPrinting/cups-browsed 2.1.1; it fixed a related busy-loop race (the global local-CUPS HTTP connection) but the 1.x line Debian ships (1.28.17-7) has no leak fix, and backporting 2.x is out of scope for a minimal fix. | `overlays/etc/init.d/cups-browsed`, settings-package `DEBIAN/preinst`/`DEBIAN/postrm`, `scripts/iso/build-local-packages.sh`, `scripts/printing-gate.sh`, `scripts/check.sh`, `tests/test_printer_state_reasons_diversion.py` |
| A Flatpak app cannot start: the document portal FUSE mount is gone (#436, 11.26.4) | Measured twice on rhY's machine on 2026-11-26: `/run/user/1001/doc` stopped being a `fuse.portal` mount while `/usr/libexec/xdg-document-portal` kept running, and **every** Flatpak app then failed to start (`bwrap: "Can't find source path .../doc/by-app/<id>"`; VSCodium and FreeCAD both failed). The drop is upstream: `xdg-document-portal` creates the mount through its own FUSE session, and that session can be torn down (a lost FUSE transport, or an out-of-band `fusermount -u`) while the process stays on the bus and never remounts; the process surviving while the mount is gone is the signature, not a cause a Spaced script introduces. A grep of this repository found **no** Spaced script that kills the portal, restarts the session bus, or unmounts `/run/user/<uid>/doc` — the theme monitor only `pkill -P`s its own children, and first-login-repair / desktop-icon-repair / flatpak-desktop-entries touch only GSettings and Flatpak overrides — so no Spaced script was changed for the drop itself. Rule: **a core application path the desktop does not own must have a lightweight, bounded user-session guard.** The guard checks the mount table every 30 s (near-zero CPU, first check 5 s after login); when the mount is gone it `pkill -u` kills only this user's `xdg-document-portal` and re-activates it over the session bus (`org.freedesktop.portal.Documents.GetMountPoint`), which remounts; it logs one line to `~/.local/state/spaced/portal-guard.log`, allows at most 3 restarts per 10 minutes then backs off, and is single-instance per session (`flock`). It runs from an XDG autostart entry and ships in the update package, so upgraded systems get it. The exact upstream trigger for the drop is still unconfirmed; the guard makes startup robust whatever the trigger. As a side effect of this work, `26spaced-portal-db-repair` (#408) was found to be in no update package, so upgraded systems never received it; it is packaged now. | `overlays/usr/lib/spaced-linux/spaced-portal-guard`, `overlays/etc/xdg/autostart/spaced-portal-guard.desktop`, `scripts/iso/build-local-packages.sh`, `tests/test_portal_guard.py`, `tests/test_overlay_packaging.py` |
| Source tests pass but a released client still regresses after an APT revision (11.26.4) | Unit tests and a clean candidate ISO do not exercise the updater and state carried by public systems. Rule: **APT publication requires a checksummed public ISO to upgrade through its shipped updater, then two upgraded clients must pass the production SMB/GVfs and IPP paths.** The pass record names the target and public base versions and hashes the exact candidate `Packages` index; publication rejects absent, stale or mismatched evidence. | `scripts/vm/qemu/published-upgrade-network-gate.sh`, `scripts/tests/verify-published-upgrade-evidence.sh`, `Makefile`, `tests/test_published_upgrade_network_gate.py` |
| A rolling dependency silently changes a core runtime default (11.26.4) | Package presence alone cannot protect desktop behavior when Ceres changes a split package or default. Every relied-on rolling default now has a small policy contract naming the risk, upstream reference, enforcement file and executable test. Keep the inventory focused on behavior Spaced deliberately owns. | `config/runtime-defaults.yaml`, `tests/test_runtime_defaults.py` |
| One monolithic image hook hides ordering and adds a rolling-network failure point (11.26.4) | The hook mixed unrelated configuration without strict mode and downloaded `mate-session-manager` even though `spaced-meta` already required it. It is now a strict ordered runner over independently testable phases; dependencies are asserted from the built image and helpers are removed before shipping. | `scripts/iso/01-configure.chroot`, `scripts/iso/configure.d/`, `Makefile`, `scripts/check.sh` |
| Full Voxa integration (#238) and a Voxa greeter in Welcome (#283) | Neither is started: the 11.26.1 review required the supported v1 boundary first, and that boundary is now written. It says Voxa acts only on the account of the user who started it, on that machine; credentials and transcripts stay in that user's own files on that machine and are never in an image, a package, a catalog entry, a log, a screenshot or a transcript; an external write requires confirmation and a sensitive action always does, with no setting that turns it off; Voxa is an application the user starts, with no sysvinit service script and no lifecycle dependency on the desktop session or on Welcome; and anything needing a microphone or a network says when it is missing instead of pretending. The conditions under which #283 or a desktop-session dependency may be attempted are listed there, and they are not met in v1. Ownership is unchanged: Voxa ships as an independently released application artifact, and a full-machine crash is not attributed to Voxa or Compiz without kernel and memory evidence. | `docs/dev/VOXA-INTEGRATION.md`, the Voxa row of `docs/dev/SUBSYSTEMS.md`, `docs/releases/11.26.1/11.26.1-RELEASE-REVIEW.md` open items, `docs/releases/11.26.1/11.26.1-PAUSE-HANDOFF.md`, `docs/releases/10.26.6/10.26.6-POST-RELEASE-AUDIT.md` |
| An elogind package upgrade drops the running desktop session (11.26.1-2) | The distribution's elogind `prerm`/`postinst` call `invoke-rc.d elogind stop` and `restart` on every upgrade, which ends the live session, empties `/run/user/<uid>` and leaves Flatpak applications without name resolution or sound until the PC restarts. Rule: **a package update must never stop or restart the login service under a running desktop.** `spaced-mate-default-settings` now installs a `policy-rc.d` session guard that answers 101 (forbidden) for `stop`, `restart`, `try-restart`, `force-reload` and `reload` while `Xorg` runs or a `/run/user/<uid>` directory exists, and always allows `start` and every other service; the upgraded daemon is simply used after the next restart. An update that replaces elogind still requires a PC restart and the release notes say so. Measured in a live VM: without the guard the session count and `/run/user/1000` fall to 0; with it the session count, the elogind PID and the runtime directory entries are unchanged, including through a real `apt-get install --reinstall elogind`. | `overlays/usr/lib/spaced-linux/spaced-policy-rc.d`, settings-package `postinst`/`prerm`, `tests/test_policy_rc_d.py`, `scripts/vm/qemu/session-guard-test.sh` |
| An update that replaces the login service must say a restart is coming before it starts (11.26.1) | Symptom: after updating a running 11.26 desktop to 11.26.1 on a real PC (measured 2026-11-13 15:36), Flatpak applications such as Brave had no name resolution, PulseAudio reported `Daemon startup failed`, and the menu’s **Restart** asked for a password or did nothing; Wi-Fi and Ethernet themselves kept working, and a restart fixed everything. Cause: the update replaces `elogind`; the old package’s `prerm` runs `invoke-rc.d elogind stop` and the new `postinst` starts it again, and the restarted daemon no longer knows the running desktop session — `loginctl list-sessions` prints “No sessions” and `/run/user/<uid>` is emptied, which also removes the Flatpak `resolv.conf` under `/run/user/<uid>/.flatpak-helper` and makes `org.freedesktop.login1.Manager.CanReboot` answer `challenge`. Rule: **a package update must never stop or restart elogind under a running desktop; an update that replaces elogind needs a restart and must say so before it starts.** The warning now leads the release notes, the CHANGELOG, the upgrade and help guides, the README and the website help cards, and it is never softened to “reboot afterwards”. The technical half of the rule is the session guard in the row above. | `docs/releases/11.26.1/RELEASE-NOTES.md`, `docs/releases/11.26.1/ANNOUNCEMENT.md`, `CHANGELOG.md`, `docs/user/UPGRADE.md`, `docs/user/HELP.md`, `README.md`, `website/help.html`, `docs/releases/11.26.1/11.26.1-RELEASE-REVIEW.md`, `docs/dev/ROADMAP.md` |
| One elogind row in Spaced Update cannot be installed (#419, 11.26.2) | The patched runtime is a coordinated four-package set with exact-version dependencies. A selected-update action that named only the clicked row asked APT to solve an invalid partial upgrade even though the complete upgrade was valid. Selecting any installed member now adds all installed members of `elogind`, `libelogind0`, `libelogind-compat` and `libpam-elogind` to that transaction, without changing unrelated selections. The build derives the `+spaced<V>` suffix from `VERSION`, and the image gate requires all four packages at exactly that version. | `spaced-update-helper`, `scripts/iso/build-elogind.sh`, `scripts/iso/stage-elogind.sh`, `scripts/vm/qemu/live-checks.sh`, `tests/test_update_elogind_set.py`, `tests/test_elogind_backport.py` |
| A completed live-session upgrade fails while refreshing GRUB (#419, 11.26.2) | A live USB root is a live-boot overlay and has no installed boot filesystem for `grub-probe` to canonicalize. The updater still refreshes installed initramfs files, but skips only `update-grub` when `findmnt` reports the root filesystem type as `overlay`; installed systems continue through the ordinary GRUB refresh. The historical-ISO upgrade gate permits a retry with the newly installed helper only for the exact old-helper step-65 overlay failure signature and rejects every other error. | `spaced-update-helper`, `scripts/vm/qemu/upgrade-test.sh`, `tests/test_update_recovery.py`, `tests/test_upgrade_test_script.py` |
| Caja forgets hidden files after closing a window | The window toggle now persists to Caja’s global preference. Removing login resets alone did not persist the window-local value. Candidate 10.26.8; GUI tested across close/reopen and process restart. | `patches/caja/0002-persist-show-hidden-files.patch` |
| Brisk cannot open installed editor | Brisk’s own editor lookup prefers Mozo, the editor shipped in 11.26. Changing a desktop launcher alone does not change the applet’s hardcoded lookup. | `patches/brisk-menu/0002-support-alacarte-menu-editor.patch` |
| Zoom also scrolls Qt content | A passive wheel-button grab occurs after XI2 fractional scroll events. Enhanced Zoom grabs on the configured modifier chord, releasing on modifier, binding and plugin changes. Candidate 10.26.8. | `patches/compiz-plugins-main/` |
| Welcome suggested apps fail on fresh profiles | Welcome 0.1.21 removes unsupported `flatpak remote-add --noninteractive`. Live images expose `/etc/machine-id` through the sysvinit D-Bus ID; Calamares regenerates installed-machine IDs. | Welcome v0.1.21; `overlays/etc/machine-id` |
| Calamares launcher | The desktop launcher is executable, says **Install Spaced Linux**, and uses Spaced branding. Debian module defaults remain available, while unwanted launcher/branding conflicts are removed during image construction. | `overlays/etc/skel/Desktop/install-spaced-linux.desktop`, Calamares overlay, image hook |
| Installer slideshow | The slideshow uses valid Calamares `Presentation`/`Slide` QML and the installer enforces a 5 GB storage minimum. | `overlays/etc/calamares/` |
| Reused home missing from installed `fstab` (#413) | Immediately after Calamares writes `fstab`, require every planned non-ZFS `/home` to appear in the installed file. Repair only that exact missing entry from the final plan; stop without touching the old home if reuse was selected but the plan lost it, or if the plan is ambiguous or unidentifiable. This defends the output invariant even though the original report lacks the Calamares log and partition layout needed to prove its upstream trigger. | `overlays/etc/calamares/modules/spacedfstabguard/`, `tests/test_calamares_home_reuse.py` |
| Theme warning or question-mark state | The image has **sixteen selectable MATE metathemes** plus the internal `Spaced-Dark` engine. Every selectable theme has GTK2, GTK3, top-level metatheme metadata, Metacity metadata, a valid icon overlay, wallpaper metadata, and a static preview. | `overlays/usr/share/themes/`, `themes.json`, `scripts/check.sh` |
| Invisible check boxes and radio buttons | Controls are CSS-rendered. The shared asset file resets fallback `background-image` and icon state, then supplies explicit shape, state, and symbolic glyph rules. Per-theme tail rules provide checked colors. | `Spaced-Dark/gtk-3.0/gtk-widgets-assets.css`, per-theme `gtk.css` |
| GTK fallback blue covering control colors | `background-image: none`, `-gtk-icon-source: none`, and `-gtk-icon-shadow: none` are applied to the shared indicator nodes before checked-state glyphs are added. | `gtk-widgets-assets.css` |
| CCSM and other special surfaces | Shared and application-specific GTK rules give special windows the active theme background and foreground instead of relying on incomplete fallback styling. | `Spaced-Dark/gtk-3.0/`, especially `spaced-overrides.css` and app CSS |
| Theme clutter | `scripts/check.sh` allows exactly the registered/selectable theme directories and excludes the internal `Spaced-Dark` directory from the top-level selectable set. | `scripts/check.sh` |
| Indistinct folder previews | Every selectable metatheme names a separate lightweight `Spaced-Icons-*` overlay. Overlays own scalable folder/home artwork and inherit the remaining set from shared menu overlays, the surface-appropriate Papirus variant, and hicolor. | `overlays/usr/share/icons/Spaced-Icons-*` |
| Invisible light-theme fallback icons | Papirus-Dark has light application and panel glyphs; Papirus has dark application glyphs but light panel glyphs; Papirus-Light has dark glyphs on both. Select using both `dark` and `panel_dark`, keeping mixed Win7/Ubuntu panels readable. Astra verified actual GTK icon resolution at 16, 22 and 24 pixels. | icon `index.theme` inheritance; `test_theme_quality.py` |
| Disabled labels and slider outlines | Blend disabled foreground toward the background rather than darkening it, and retain the contrasting slider border instead of overriding it with the light shadow. GTK computed-style tests cover disabled/backdrop label states and normal/backdrop slider edges across all palettes. | shared `gtk-widgets.css`; `tests/gtk_desktop.py` |
| Root-owned Papirus mutation | Removed. Theme switching never rewrites Papirus folder symlinks. Folder color is fixed by the selected icon overlay. | metatheme `IconTheme=...`; no runtime folder-rewrite function |
| Wallpaper flicker or solid background | MATE's settings daemon is the sole wallpaper painter. Polling, Caja restarts, root-pixmap helpers, background toggles, conversion steps, and Compiz background restarts are not part of normal switching. | GSettings override, `spaced-switch-theme`, `spaced-theme-monitor` |
| Lost user wallpaper after login | The monitor restores GTK/icon/window choices, applies registered theme extras, then restores the saved wallpaper. | `overlays/usr/local/bin/spaced-theme-monitor` |
| Theme switching leaves zombie settings watchers (#419, 11.26.2) | Killing a watcher does not reap it. The monitor's shutdown path now waits for each child it terminates, including its settings and registry watchers; the live-image gate switches themes and rejects zombie `gsettings` or theme-monitor processes. | `overlays/usr/local/bin/spaced-theme-monitor`, `scripts/vm/qemu/live-checks.sh`, `tests/test_desktop_reliability.py` |
| Theme installed mid-session changes GTK but not its panel or wallpaper | The monitor reloads `themes.json` when an unknown GTK theme appears. Metathemes omit `BackgroundImage`, avoiding MATE's confirmation prompt; the registered switch helper owns the automatic wallpaper change. | `spaced-theme-monitor`, `themes.json`, metatheme `index.theme` files |
| A background helper outlives its login and serves the next one (#684, #703, 1.27) | A logout ends neither `setsid` helpers nor their lock. The old login's dock supervisor ran the new login's dock with the old `DBUS_SESSION_BUS_ADDRESS`, whose bus was gone, so no Flatpak app opened from the dock. Rule: **a helper of a login session must end with that session, and anything it starts must never reach the next login.** | `overlays/usr/lib/spaced-linux/spaced-dock-supervise`, `spaced-theme-monitor`, `tests/test_dock_ends_with_session.py`, `tests/test_session_end.py` |
| Theme watcher overhead | The retired two-second poller was replaced by one system-wide `gsettings monitor` integration process with a runtime lock. | `spaced-theme-monitor`, `/etc/xdg/autostart/spaced-theme-monitor.desktop` |
| Theme-name case ambiguity | The current registry lookup is exact and case-sensitive. Theme names in MATE, `themes.json`, and directory names must match exactly. | `spaced-theme-monitor` |
| External themes retaining Spaced extras | This remains a known behavior: an unregistered GTK theme does not trigger `spaced-switch-theme`, so a previous explicit panel color, panel edge, terminal color, or dock state may remain. | current monitor registry lookup |
| Compiz silently falling back | MATE requires `spaced-window-manager`, which checks X/GLX and starts `compiz ccp --replace` without selecting a fallback itself. Compiz's internal fatal-error handler can still exec Marco, preserving the PID; verify the actual WM identity. The 10.26.6 pixmap patch removes one trigger, not the internal fallback mechanism. | `overlays/usr/local/bin/spaced-window-manager`, [Compiz guide](COMPIZ.md) |
| Clean Compiz exit strands the desktop without a window manager (12.26.2) | The launcher treated Compiz status 0 as a logout and exited; MATE does not respawn a required component that exits 0, so a clean exit mid-session left every window unmanaged until `spaced-window-manager` ran by hand. A status-0 exit now ends the session only when X is gone or `_NET_SUPPORTING_WM_CHECK` names another manager (its `_NET_WM_NAME`, falling back to `WM_CLASS`); a non-Compiz name is a real handover, and any other clean exit restarts Compiz through the existing crash backoff loop. | `overlays/usr/local/bin/spaced-window-manager`, `tests/test_desktop_reliability.py` |
| Compiz profile location | The active seeded INI profile is `~/.config/compiz/compizconfig/Default.ini`, copied from `/etc/skel`. It is not stored under `.config/compiz-1`. | `overlays/etc/skel/.config/compiz/compizconfig/` |
| Compiz Fire Writing disappears after an upgrade (#419, 11.26.2) | Existing profiles predate the corrected Compiz seed, so fixing `/etc/skel` alone cannot enable `firepaint` for them. A versioned, idempotent profile migration adds only the missing plug-in and fills only missing Fire Writing settings; it does not replace the user's plug-in list or overwrite existing values. | `overlays/usr/lib/spaced-linux/migrate-desktop.py`, `tests/test_desktop_reliability.py` |
| Window decorator ownership | Compiz's decoration plugin and XDG autostart use `spaced-window-decorator`, whose per-display lock permits one supervisor of `gtk-window-decorator --replace`. Children close lock descriptor 9; nonzero exits retry with bounded backoff while X is alive. | Compiz `Default.ini`, `overlays/usr/local/bin/spaced-window-decorator` |
| Compiz falls back to Marco during theme changes | A decorator pixmap could disappear between the geometry query and GLX import. The 10.26.6 Compiz rebuild holds an X server grab through creation of the GLX and Damage references. A diagnostic stack traced the VirtualBox failure to `decorGetTexture`. | `patches/compiz/0002-protect-decoration-pixmap.patch` |
| Package scripts lose stdout during Spaced Update | APT's status protocol must never share fd 1 with `dpkg` maintainer scripts: APT closes its status fd before starting `dpkg`, which made DKMS and other scripts fail with `Bad file descriptor`. Spaced Update reserves fd 3 for status records and leaves stdout intact. | `spaced-update-helper`, `tests/test_update_issue_277.py` |
| APT solver failure followed by a damaged command-line upgrade (#415) | Never continue from a failed `apt-get --simulate` and never hide its diagnostic output. Spaced Update verifies APT and dpkg health before and after the transaction, while an APT `DPkg::Pre-Install-Pkgs` guard independently refuses unpacking when dependencies or dpkg state are unhealthy. Release publication requires a nonempty historical upgrade fixture that exercises the exact candidate archive; a source-only unit test is not sufficient evidence. | `spaced-update-helper`, `spaced-update-apt-guard`, `60spaced-transaction-guard`, `scripts/test-upgrade-packages.sh`, `tests/test_update_recovery.py` |
| Desktop migration resets a user preference | Login migrations may repair invalid or obsolete values, but must not write an ordinary preference on every login. Caja's **Show Hidden Files** remains false for a new profile through the schema default; existing users keep their choice. | `spaced-first-login-repair`, schema default, `scripts/check.sh` |
| Driver manager replaces a working NVIDIA stack | A loaded NVIDIA module plus a successful `nvidia-smi -L` is treated as a working installation, including legacy, Tesla and `.run` installations. Replacement is opt-in through a separate, strongly confirmed action. | `spaced-nvidia-helper`, `spaced-nvidia-installer.py` |
| NVIDIA recovery after an interrupted install (power loss, killed helper) | A rollback run in a new process required the completed `"after"` record, so an install killed before writing it left `blacklist nouveau` and `modprobe.blacklist=nouveau` in place and refused to restore the graphics configuration. Recovery now treats a backup with no `"after"` record as an interrupted transaction, records its partial result and restores it exactly as an in-process failure does. Rule: a recovery command must not depend on state that only exists inside the process that failed. | `overlays/usr/lib/spaced-linux/spaced-nvidia-helper`, `overlays/usr/lib/spaced-linux/spaced-nvidia-config.py`, `tests/test_driver_recovery.py` |
| Notification-area crash during theme switching | The switch helper moves and resizes the existing panel. It never runs `mate-panel --replace`, preserving the notification-area X selection. | `spaced-switch-theme` |
| Panel color mismatch | Panel widget CSS and optional MATE toplevel background colors are documented and tested as separate channels. | theme CSS, `themes.json` `panel_color` |
| Static preview mismatch | The chooser's cards are generated tiles: `scripts/render-theme-previews.py` composes `preview.png`/`preview@2x.png` from `themes.json` and the MATE Control Center patch shows them. A test byte-locks the committed tiles to the generator, so they cannot drift. They are still not live render tests: visual changes must be tested live and the tiles regenerated. | `scripts/render-theme-previews.py`, `patches/mate-control-center/0003-show-shipped-theme-previews.patch`, `tests/test_theme_previews.py` |
| Theme chooser warns "GTK+ theme not installed" (#461) | MATE validates a metatheme by looking for `gtk-2.0/gtkrc` and `gtk-3.0/gtk.css` inside the theme directory. The frame-scale variant directories carried only `metacity-1`, so every variant triggered the InfoBar warning. `spaced-window-frame-scale` now symlinks the installed GTK directories into each variant (never replacing a user-owned directory), satisfying the validator without copying theme bytes. | `overlays/usr/lib/spaced-linux/spaced-window-frame-scale`, `tests/test_hyprland_theme.py` |
| Light-theme icons look missing (#461) | An icon theme's `Comment` names the Papirus variant it draws over. When `Inherits` changed but `Comment` did not, auditing by Comment picked the wrong variant and the fixed-color action icons became invisible on light surfaces. The comments now match `Inherits`, a test enforces the pairing, and Spaced-Icons-Linux-Light gained the CD mimetype icon its dark sibling already had. | `overlays/usr/share/icons/Spaced-Icons-*/index.theme`, `tests/test_theme_quality.py` |
| Flatpak theme files missing | `spaced-themes` ships links in Flatpak's extension directory (`org.gtk.Gtk3theme.<Name>`) to the installed themes, so nothing is copied. Theme switches remove the obsolete global `GTK_THEME` override and use XSettings plus the GTK4 color-scheme convention. | `build-local-packages.sh`, `spaced-flatpak-theme-migration` |
| A theme fix has no effect at the first login after an update | Until 1.27 a copy of every theme in `~/.local/share/themes` served Flatpak. GTK and Marco read it before `/usr/share/themes`, and it was refreshed only after the panel had started. The copies are removed before the session starts. | `spaced-drop-theme-copies`, `tests/test_theme_export.py` |
| Qt/GTK mismatch | Qt Widgets use GTK platform integration with complete Fusion controls. Qt Quick Controls use Universal `Theme=System`, so light and dark presets follow the session convention without pretending to reproduce GTK CSS exactly. | profile script and `qtquickcontrols2.conf` |
| FreeCAD 1.1.4 flatpak turns gray and stops answering `_NET_WM_PING` | Not a Spaced fault: FreeCAD's notification area takes `NotificationAreaP::mutexNotification` in `showInNotificationArea()` (`src/Gui/NotificationArea.cpp:1143`) and, while holding it, `QLabel::sizeHint()` makes Qt 6.11's AT-SPI adaptor emit `qWarning("qt.accessibility.atspi") << "Received text event for invalid interface."`; FreeCAD's Qt message handler (`src/Gui/Application.cpp:2221`) routes that warning into `Base::Console()`, whose `NotificationAreaObserver::sendLog` calls `pushNotification()`, which locks the same non-recursive `std::mutex` on the same thread - a self-deadlock, so the GUI never answers again. Flatpak always injects `AT_SPI_BUS_ADDRESS=unix:path=/run/flatpak/at-spi-bus`, so the adaptor is always live inside the sandbox, and the official AppImage (its own Qt build) never reaches that path. Measured on bigboy 2026-11-16: the plain launch freezes within 30 s, while `flatpak run --env=QT_LOGGING_RULES=qt.accessibility.atspi=false org.freecad.FreeCAD` stays responsive for 5 minutes and still answers the window close request. The fix belongs upstream in FreeCAD (never call `Base::Console()` while holding `mutexNotification`); Bazaar defaults FreeCAD to the AppImage (spacedbazaar#35, task f081). | `docs/dev/FIXES.md`, `tests/test_freecad_flatpak_freeze.py` |
| Dark theme opens a light terminal | MATE Terminal's shared factory can retain the profile rendering state from the previous theme even after dconf changes. The system launcher disables that factory so each newly opened terminal reads the current profile; existing terminal sessions remain untouched. | `overlays/usr/local/bin/mate-terminal`, `spaced-switch-theme` |
| GTK4/libadwaita mismatch | The palette bridge exports coordinated GTK4 colors and the light/dark preference. Bazaar 0.1.15 consumes the host palette through a read-only grant and reloads it after atomic updates. This aligns colors, not GTK3 widget geometry or application-owned artwork. | `spaced-theme-palette`; standalone Bazaar theme adapter |
| Theme monitor crashes leave watchers behind | The supervisor starts its worker in a private process group and terminates the whole group before restarting, including after SIGKILL. The dock has a separate session and closes inherited lock descriptors. | `spaced-theme-monitor`, `spaced-switch-theme`, `tests/test_desktop_reliability.py` |
| Spaced xkill falls back to the black pirate cursor (#419, 11.26.2) | Installing the custom `pirate` glyph is insufficient when a metatheme switches the cursor theme back to Adwaita. Every Spaced metatheme names `Spaced-Cursors`; existing profiles are repaired only for the exact combination of a Spaced GTK theme and the old Adwaita cursor, preserving deliberately selected third-party cursors. | Spaced metatheme `index.theme` files, `spaced-first-login-repair`, `tests/test_xkill_cursor.py` |
| RustDesk theme update damages a profile | Validate TOML before and after editing and require that only `options.theme` changes. Handle missing terminal newlines, comments and quoted keys; preserve malformed or unfamiliar profiles. | `spaced-theme-palette`, `tests/test_libadwaita_palette.py` |
| Installed greeter retains low-resolution avatar | Migrate only the exact former default image path during the settings-package upgrade, preserving administrator-selected images. | settings-package postinst, `tests/test_greeter_upgrade.py` |
| Excess RAM and package bloat | Duplicate wallpaper/theme daemons and a stranded decorator process were removed. Tracker autostart remains disabled. Cairo Dock is reduced to its core package, and unused helpers are omitted. | package list, autostart overlays, session scripts |
| KVM input/display drift | Interactive launchers use one standard VGA device, GTK display, USB keyboard/tablet, KVM acceleration, and SSH forwarding. Unattended smoke testing uses VNC/framebuffer capture and verifies the MATE session, panel, Caja, and Compiz. | VM scripts and Makefile |
| Dual-GPU test-VM black screen | Test paths use one `-vga std` device and reject layered virtio VGA devices. | VM scripts and `scripts/check.sh` |
| A release ships with unusable Windows networking (#419, 11.26.2) | A one-machine check can prove that Samba is running without proving another desktop can discover or use it. `make iso-smoke` now boots two candidate live systems on an isolated LAN, creates a usershare on one, requires the other to discover it through Caja/GVfs, and copies verified file contents in both directions through SMB. A candidate cannot pass the release gate on a localhost-only or warning-only result. | `scripts/vm/qemu/samba-network-gate.sh`, `scripts/tests/samba-network-test.sh`, `tests/test_samba_network_gate.py`, `Makefile` |
| Rebuild time | The live-build package/bootstrap cache lives under `build/cache/live-build` and survives normal clean builds; `make cache-clean` removes it explicitly. | Makefile |
| Mirror-sync build failures | Build-time repositories use the configured Devuan merged mirror consistently across phases. | live-build configuration |
| Flatpak source drift | Flathub and `spaced-github` use packaged signed descriptors. The first-party descriptor is checksum- and fingerprint-pinned, then registered at system and user scope without disabling GPG verification. | artifact stager, image hook, Flatpak helper scripts |
| Welcome/Bazaar bootstrap failure | Welcome is a standalone Debian dependency. The image seeds signed Flatpak remotes without bundling application runtimes; Welcome installs Bazaar for the installed user after Calamares. Bazaar must retain the central signed update origin. | `spaced-meta`, external-artifact config, image hook, standalone Welcome |
| systemd-free Devuan policy | Full systemd and `systemd-sysv` remain forbidden. The build permits only the standalone sysusers/tmpfiles tools required by Debian packages; they do not install systemd as the init system. | `dependency.json`, package manifest, live-build exclusions, `scripts/check.sh` |
| Installed-system theme updates | `spaced-themes` owns theme/icon/GRUB artwork, `spaced-wallpapers` owns wallpapers, and `spaced-mate-default-settings` owns helpers, schemas, layouts and desktop integration. Install matching dependencies for local testing; changed published bytes require a new package revision. | `scripts/iso/build-local-packages.sh`, package control/postinst |
| 57 MB settings package on every APT fix | Artwork is ~90% of `spaced-mate-default-settings` (~53 MB wallpapers, ~6 MB themes/icons) yet rarely changes, so every desktop fix re-shipped ~57 MB into the GitHub Pages-hosted APT repository, which has a 1 GB site limit. The package is split into `spaced-wallpapers` (independently versioned), `spaced-themes` (themes, icons, GRUB artwork, icon-cache refresh), and a leaner `spaced-mate-default-settings` depending on both, with Breaks/Replaces takeovers for upgrades. | `packages/spaced-wallpapers/`, `packages/spaced-themes/`, `scripts/iso/build-local-packages.sh` |
| Same-version package rebuilt with new bytes (9.26.4) | `dpkg-deb` clamps only timestamps newer than `SOURCE_DATE_EPOCH`; older checkout times stayed in the archive, so `spaced-wallpapers 2026.09-1` rebuilt from a new worktree differed from the published bytes and `build-apt-repo.sh` refused it. `build()` now sets every staged timestamp to `SOURCE_DATE_EPOCH`, and the package was republished as `2026.09-2`. The Marco chroot build is also not reproducible across Ceres snapshots: before `make iso-build` or `make apt-repo`, copy the published `libmarco-private2`, `marco` and `marco-common` debs of the pinned version into `build/marco/artifacts/` instead of rebuilding them. | `scripts/iso/build-local-packages.sh`, `packages/spaced-wallpapers/DEBIAN/control` |
| Theme switch stuck after using Cairo-dock (#213, 9.26.2-2) | `spaced-switch-theme` serializes switches with `flock` on fd 7. A `flock` is released only when *every* copy of that descriptor closes, so any long-lived child started from the script (here `cairo-dock &`) must close it with `7>&- 8>&-`. Otherwise the child holds the lock for its lifetime and every later switch silently blocks before moving the panel. Apply the same rule to any new background process launched from a locked helper. | `overlays/usr/local/bin/spaced-switch-theme` |
| Upgrade offered again after it succeeded (#209, 9.26.2-2) | Primary cause: Spaced Update offers an OS release when the newest GitHub release tag is newer than `VERSION_ID`, but installs it from `crhy/spaced-apt`. The v9.26.2 tag and ISO were published without running `make apt-repo-publish`, so APT had nothing to install. **A release is not published until the APT repository carries its `spaced-meta` revision**; publish APT before or with the GitHub release. Secondary safeguard: `/etc/os-release` is written by `spaced-meta`'s postinst, which also runs as a `noawait` trigger on `/etc/os-release` and `/usr/lib/os-release`. `apt` can return success with triggers still pending, leaving `VERSION_ID` at the old release. `spaced-update-helper` now runs `dpkg --configure --pending` and `dpkg --triggers-only --pending` after the APT transaction, and the GUI rereads the installed version on every release check. Anything that compares against `VERSION_ID` must do the same. | `spaced-update-helper`, `spaced-update.py`, `packages/spaced-meta/DEBIAN/triggers` |
| Duplicate Spaced APT source after upgrade (#316, 10.26.4) | Early installers wrote a deb822 `.sources` entry while current packages own a one-line `.list` entry. The settings-package postinst removes the old file only when both definitions are exact semantic duplicates. Any alternate URI, suite, component, key, architecture restriction, disabled state or other administrator customization is preserved. | `spaced-clean-duplicate-apt-source`, settings-package postinst |
| Frozen APT repository accepted forever (a08-05) | The generated `Release` carried no expiry, so a stale, replayed or unsynced copy of the archive was accepted by every system indefinitely. Both generators now publish `Valid-Until` 180 days after `Date` (`SPACED_APT_VALID_DAYS` overrides it and must be a positive integer). The rule: **republish the repository at least every 180 days, even with no package change** (`make apt-repo-publish`, or `scripts/publish-apt-package.sh` to re-sign), otherwise `apt update` reports an expired Release file on every system. | `scripts/build-apt-repo.sh`, `scripts/publish-apt-package.sh`, `scripts/tests/test-apt-trust.sh`, `tests/test_apt_release_validity.py` |
| Spaced and Compiz flagged as misspelled (#333, 10.26.5) | New profiles seed Enchant's `en_US.dic` with both project names. The independent login migration creates or appends to that personal dictionary for existing profiles and never replaces the user's words. | skel Enchant dictionary, `migrate-desktop.py` |
| USB DAC hardware profile resets after reboot (#336, 10.26.5) | Volume and mute persistence is not enough: PulseAudio card profiles select analog/digital hardware paths separately. The audio restore helper now records profiles by card name, restores them at login and when cards appear, validates every saved profile against the card's current advertised profiles, and retains state for a temporarily disconnected device. | `spaced-audio-restore` |
| Update succeeds only on a second attempt (#337, 10.26.5) | A failed package transaction may leave unpacked packages waiting for dependency configuration. Spaced Update now runs `dpkg --configure --pending`, checks APT dependency health, then retries the exact transaction once. The retry is bounded and persistent failures still propagate. The issue screenshots show a recoverable configuration-chain failure, but do not establish that the 10.26.4 duplicate-source cleanup caused it. | `spaced-update-helper`, `tests/test_update_recovery.py` |
| Seeded Brave bookmarks ignored | The skel `Bookmarks` file carries a Chromium checksum that `scripts/check.sh` recomputes. Any edit to names, URLs or ids must recompute it, and the bookmark order is asserted exactly. Skel changes reach only newly created profiles. | `overlays/etc/skel/.var/app/com.brave.Browser/...`, `scripts/check.sh` |
| Fixes that live outside this repository | `spacedwelcome` and `spacedbazaar` are separate Git repositories (`crhy/spacedwelcome`, `crhy/spacedbazaar`); this repository keeps no copy of their source. Their fixes need their own PR and release: Welcome reaches systems as a Debian dependency of `spaced-meta`, and Bazaar through the `spaced-github` Flatpak origin, not through Spaced Update/APT. A commit in this repository cannot fix them. | `config/external-artifacts.conf`, `scripts/iso/stage-external-artifacts.sh`, `spaced-meta` control |
| Themed icon overrides must use the exact icon name the application requests and live in a Spaced-Menu-On-* or Spaced-Icons-* theme, because hicolor is searched after Papirus. | Caja requests `network-workgroup` for the Network Servers desktop item, so the 9.26.2 gray hicolor `network-server` fallback never rendered. The gray artwork now ships as `network-workgroup.svg` (plus `network-server.svg`) in both Spaced-Menu-On-* themes. | `overlays/usr/share/icons/Spaced-Menu-On-*/scalable/places/`, `scripts/check.sh` |
| Fix passes check.sh but fails on hardware (#192, #234, #235 in 9.26.4) | Each 9.26.4 fix was guarded only by a string match on the changed file, so a reboot helper calling GTK methods that do not exist, a Compiz plug-in that does not exist, and an icon GTK renders as a dot all passed. Test the behaviour itself: run GTK code under Xvfb (`tests/test_reboot_after_install.py`), check option names against `/usr/share/compiz/*.xml`, and render icons with `Gtk.IconInfo.load_symbolic`. | `tests/`, `scripts/check.sh` |
| GPU Manager clicks that painted nothing (#439, 11.26.4) | `Gtk.Box.set_margin()` exists only in GTK 4, so `role_picker` raised `AttributeError` inside the `clicked` handler and Configure / "Change role" did nothing on every machine. A missing icon asset also painted the no-entry image. Every button and tab of the shipped app now gets a real click under Xvfb (`tests/gpu_manager_click_probe.py`, both the Intel-only and the multi-card fake machines) asserting a page change, a dialog or a plain-words explanation, and missing assets fall back to a themed symbolic icon. | `spaced-gpu-manager.py`, `tests/gpu_manager_click_probe.py`, `docs/design/gpu-manager/fake-intel-only.json` |
| Symbolic icon renders as a solid blob (#235, 10.26) | GTK recolours a `*-symbolic.svg` by filling every shape, so `fill="none"` plus a stroke becomes a filled disc. Draw symbolic icons as filled outlines only; `check.sh` rejects strokes in Spaced-Menu-On-* symbolic action icons. | `overlays/usr/share/icons/Spaced-Menu-On-*/scalable/actions/` |
| Wi-Fi password field not focused (#234, 10.26) | libnma 1.10 compiles out its own "focus the password field" code, so no window-manager setting can fix it. `spaced-nm-focus` is a GTK 3 module loaded only into nm-applet by a `/usr/local/bin/nm-applet` wrapper. It is compiled in the Marco chroot and, like Marco, is not byte-reproducible across Ceres snapshots: to rebuild an already-published revision, extract `libspaced-nm-focus.so` from the published deb into `build/nm-focus/` instead of recompiling. | `src/spaced-nm-focus/`, `packages/spaced-nm-focus/`, `scripts/iso/build-nm-focus.sh` |
| New Flatpak release not offered (#237, #250, 10.26) | The `spaced-github` repository carried rhYciv 0.2.3 within minutes of its release, but installed systems kept appstream data from before it and showed 0.2.2. Refresh appstream (`flatpak update --appstream`) at both scopes before computing updates. | `overlays/usr/lib/spaced-linux/spaced-update.py` |
| First user gets UID 1001 (#227, 10.26) | The live account (UID 1000) was still in the unpacked image when Calamares created the user, and Calamares creates missing groups (always the autologin group) with ordinary GIDs. Remove the live account before the users module and pre-create those groups as system groups. | `shellprocess@spaced-remove-live-user.conf`, `users.conf`, `scripts/iso/configure.d/30-live-user.sh` |

## Validation

Before building or committing:

```bash
make check
```

For a live image:

```bash
make iso-build
make iso-test
```

For an installed-system update test:

```bash
scripts/iso/build-local-packages.sh
sudo dpkg -i build/local-packages/spaced-themes_*_all.deb \
    build/local-packages/spaced-wallpapers_*_all.deb \
    build/local-packages/spaced-mate-default-settings_*_all.deb
```

A resolution in this file should be updated when the implementation changes. Do not preserve obsolete paths or helper names merely as historical context; use Git history for superseded implementations.

## 10.26.7

The 10.26.7 work follows three preservation rules: updater progress gets its
own descriptor rather than borrowing a maintainer-script stream; migrations
fill only vacant Compiz command slots and do not reset user choices; and a
working NVIDIA stack is retained unless replacement is explicitly requested.
The new Compiz screenshot patch is recorded under `patches/compiz/` and must
be validated in the source build environment before the ISO is published.

### Application launchers and shortcuts

- Brhysk Menu's four Spaced context actions run inside the menu itself
  (crhy/brhysk-menu); the desktop-file path is passed as an argv element,
  never interpolated into a shell command. Flatpak and Debian package
  operations remain separate, and icon changes create a per-user desktop
  override rather than modifying a package-owned file (issue #354).
- MATE's application chooser must retain desktop-entry launch semantics with
  `gtk-launch <desktop-id>`. The separate file chooser uses
  `spaced-open-target` so executable scripts, shebang scripts and documents
  all follow the same tested dispatch path (issue #351).
- The custom MATE menu layout must name `alacarte.desktop`, because Alacarte is
  the editor installed by both the ISO package list and the desktop-settings
  package. The desktop migration replaces the old `menulibre.desktop` slot;
  do not add a second menu editor just to satisfy that stale launcher (#372).
  Superseded in 11.26 (#391): the layout now names `mozo.desktop`, because Mozo
  is the editor 11.26 ships; Alacarte remains only a fallback in the Brisk Menu
  patch.

## 10.26.6

### Installation-medium removal

The KVM installation review reproduced a stalled restart after ejecting the
ISO at the final prompt. Importing GTK/libc before removal does not make a
process resident: Xorg and the helper can still fault on pages backed by the
removed squashfs. The restart helper now forks before importing GTK, opens
Linux input devices and the emergency restart handle, resolves libc reboot,
and locks the small guard's mappings with `mlockall`. It accepts input only
after the prompt is ready, and also handles the graphical parent's exit.
Failure to prepare the guard restarts before asking for medium removal.
Test by actually ejecting the ISO at the prompt, then pressing a key or
clicking; a reboot with the ISO still attached does not cover this failure.
Delivered in the 10.26.6 ISO and `10.26.6-1` settings package.

### Caja cross-filesystem moves

- Caja's move-to-copy fallback must carry the destination chosen in the
  conflict dialog. Reconstructing it from the source basename loses a rename
  when crossing filesystems and asks the user about the original conflict
  again. `patches/caja/` backports merged upstream PR #1888 to 1.26.4-3;
  stage its four matching binary packages and corresponding source together.
  This fix is independent of SMB throughput and copy-cancellation hangs.

## 10.26.1

- A global Flatpak `GTK_THEME` override forces GTK3 CSS into GTK4 applications.
  Remove it once per profile, retain theme filesystem access, and let GTK3
  XSettings / GTK4 color-scheme select supported styling. Do not recreate the
  override when switching desktop themes.
- Compiz screenshots use `xdg-user-dir DESKTOP`; a visible Caja desktop alone
  does not establish that this command exists or returns a valid directory.
  Ship `xdg-user-dirs` and test an actual captured image.
- APT autoclean removes only obsolete downloads. A user-requested full cache
  cleanup needs `apt clean`; report cached file bytes, excluding lock files,
  rather than directory inode sizes.
- Samba usershare permission resolution needs smbd running, and a share
  needs smbd running after every boot. Updating only Spaced's configuration
  does not rerun Samba's service startup or restore missing or disabled boot
  links; a one-time upgrade migration enables smbd with update-rc.d and starts
  it through invoke-rc.d, respecting service policy (issue #297).
- A sysvinit `$network` dependency only waits for NetworkManager's daemon, not
  for asynchronous Wi-Fi to acquire an address. Samba can consequently exit
  at boot with "Could not determine network interfaces" while WSDD continues
  advertising a computer that refuses connections. A NetworkManager
  dispatcher retries smbd after interface-up and DHCP-change events, but only
  when its runlevel links show that the service is enabled (issue #344).
- Samba guests run as `nobody`, which needs search (`x`) permission on every
  parent of a shared folder. Debian's `HOME_MODE 0700` blocks every guest
  share inside a home, which looks like a working share whose every open is
  denied. `spaced-home-traverse` makes desktop homes 0711 at install and once
  on upgrade (issue #297).
- Windows 10/11 refuse guest shares and require signing, so a guest-only
  share is useless to them. They sign in with a Samba password, set by
  Windows Sharing Password (`spaced-samba-password-helper` via pkexec). Test
  sign-in with `--client-protection=sign`: `map to guest = Bad User` turns a
  wrong password into a guest session that otherwise looks successful.
- Debian's `wsdd` package has no sysvinit script; `spaced-wsdd` runs it in
  host mode as `nobody` so Windows lists Spaced computers under Network.
- A driver-ABI break in a rolling base package (xorg-server 21.1.25,
  issue #298) is fixed by rebuilding that source with the upstream revert
  under `patches/<source>/`, versioned to sort below the distribution's own
  fix, plus an APT pin and a Spaced Update guard for the broken version.
- Package bytes depend on `SOURCE_DATE_EPOCH`, which comes from the commit
  that last touched a control file. A squash merge rewrites that commit's
  time, so rebuilding an unchanged package from `main` can differ from what
  was published from the PR branch, and `build-apt-repo.sh` refuses it. Pin
  the published timestamp (for example `WALLPAPERS_SOURCE_DATE_EPOCH`, read
  from the published `.deb`) instead of bumping an unchanged package.
- `inode/directory` must name `caja-folder-handler.desktop` in the shipped
  `mimeapps.list`. Otherwise any Flatpak that claims folders (VSCodium does)
  becomes the default, and Gigolo's "Open" launches it (issue #297).
- A reused-home install deleted the previous system's files. The unpacked live
  image always carries the live account `user`, and Calamares removed it with
  `userdel -r` after `mount`, so the recursive delete ran against a separate,
  unformatted `/home` partition. Never run `userdel -r` in the target while a
  separate `/home` is mounted: compare the device numbers of `/` and `/home`
  and drop only the account when they differ (#413).
  `tests/test_calamares_live_user.py` runs the real script line against fake
  `id`, `userdel` and `stat` commands.
- Several panel applets (Brisk, the notification area, the volume applet, the
  clock and the Wncklet behind window-list and Show Desktop) are out-of-process
  and D-Bus activated, so when one fails to activate on a boot, mate-panel never
  respawns it: its panel space stays missing until `object-id-list` changes,
  which is why switching to a theme that reloads applets appeared to "restore"
  it. `spaced-panel-applet-repair` runs at login and, only when the panel still
  lists an applet but its process is not running, reloads just that applet. It
  writes `object-id-list` only when an applet is actually missing, and restores
  the id in a `finally` block so a failed reload cannot drop it for good; a
  healthy login leaves the panel and any user-added launchers untouched (#479,
  #484). `spaced-panel-arrange`'s applet reload is crash-safe the same way.
   The 12.26.2 test-machine fixes (#479, the Timeshift restore-point progress
   #470 and the Sound Manager controls, test sound and icon #480) reach
   installed systems as the `12.26.2-2` package revision of
   `spaced-mate-default-settings` and `spaced-themes` — an APT package
   revision, not a new ISO; see the CHANGELOG's 12.26.2-2 section.
- A changed package needs a new revision before installed systems are
   repaired: changing a patch file or an overlay alone does not repair them
   (#476 and the 12.26.2 polish fixes). The 12.26.2 theme polish (#472,
   #473, #474, #476, #477, #478), the test-machine fixes (#481 eject, #492
   volume slider, #493 live frame rescale, #494 update-window fit, #495
   test page) and the panel image fix (#387) reach installed systems as the
   `12.26.2-3` package revision of `spaced-meta`,
   `spaced-mate-default-settings`, `spaced-themes` and `spaced-nm-focus`,
   plus the rebuilt `mate-control-center` package
   (`1.28.1-2+spaced12.26.2`, whose theme-preview patch changed) — APT
   package revisions, not a new ISO; see the CHANGELOG's 12.26.2-3 section.
   The Spaced Update window fix also ships from crhy/spacedupdate as the
   0.2.3 Flatpak, and the optional Spaced Workspaces component arrives as
   the new `spaced-themer` package (#482).
- The 12.26.2 printing coverage (#495), the panel recovery follow-up
   (#479, #484) and the early HiDPI scaling hook (#485) reach installed
   systems as the `12.26.2-4` package revision of `spaced-meta`,
   `spaced-mate-default-settings`, `spaced-themes` and `spaced-nm-focus`
   — an APT package revision, not a new ISO; see the CHANGELOG's
   12.26.2-4 section. The cold-boot benchmark (#490) ships with the
   repository, not through APT.
- The reopened half of the Sound Manager report (#492) — the slider and
   meter not tracking volume changed outside the app, and the dead
   per-app sliders — reaches installed systems as the `12.26.2-5` package
   revision of `spaced-meta`, `spaced-mate-default-settings`,
   `spaced-themes` and `spaced-nm-focus` — an APT package revision, not a
   new ISO; see the CHANGELOG's 12.26.2-5 section. The Sound Manager now
   follows `pactl subscribe` events (coalesced, deferred during a drag) and
   each per-app slider writes its own stream's volume. Five end-to-end
   tests run the real app against a private PulseAudio server with null
   sinks. #492 stays open until the reporter confirms.

### Panel recovery follow-up (#479, #484)

The earlier ID-only recovery was insufficient: MATE deletes an applet's dconf
subtree after its ID is removed. Re-adding that ID without restoring its keys
cannot recreate the applet. Both helpers now use a shared, durable full-subtree
journal, restore keys before IDs, retain failed transactions for retry, and
preserve nested preferences. Lock acquisition and saving must succeed before
removal. Ordinary termination restores in `finally`; an uncatchable kill leaves
the journal for the next login or theme arrangement.

Hyprland now retains Window List and Show Desktop. Old stashes are migrated
once at login/theme change, without overwriting a present customized applet.
This addresses one possible #484 path; the original reporter's theme and
hardware reproduction remain unconfirmed. See [the test plan](479-484-PANEL-TEST.md).
This follow-up ships in the `12.26.2-4` settings package revision (an APT
package revision, not a new ISO). #479 stays closed; #484 stays open pending
reproduction/acceptance on the reporter's affected machine, so neither is
closed by this implementation alone.

### Compiz stops following its settings file (#685, 1.27)

libcompizconfig watches `~/.config/compiz/compizconfig/Default.ini` itself, not
its folder. Replacing the file (temporary file plus rename) ends that watch:
the running Compiz then ignores every later change until the next login and
logs nothing. Write into the existing file instead. `spaced-switch-theme` (the
hot corner of top-panel themes) and `migrate-desktop.py` did it wrong; tests
compare the inode before and after. To diagnose it, compare the `ino:` values in
`/proc/<compiz pid>/fdinfo/*` with `stat -c %i` of the file (hexadecimal there).

### Tray icon sizes (#681, 1.27)

Status icons round the tray's height to an icon size in two different ways. A
tray 24 to 28 px high makes both choose 24. Each theme's `gtk.css` sets that
with `na-tray-applet grid { padding }` according to its panel size.

### A Compiz shortcut does nothing (#680, 1.27)

Two options that hold the same key shut each other out, and Compiz says nothing:
Linux Mint's Alt+F10 was also the default of `core.maximize_window_key`. Look for
a second owner of the key first. `spaced-theme-opacity` skips a key that is taken;
`tests/test_compiz_theme_motion.py` checks every theme for it.

### Super opens the menu as well as the shortcut (#680, 1.27)

The Brhysk menu grabbed Super until it was released and learned of mouse clicks
through a second grab that failed with Num Lock on. It now releases the keyboard
at once and listens to XInput2 raw events. Do not call `XIQueryVersion` there: GTK
already did, and a second call with a lower version is a fatal `BadValue`.

### The keyboard and the mouse stop working in the whole session (#696, 1.27)

Something holds a grab of the X server. Compiz did when its plugins were reloaded
during a cube turn, a window move or the window switcher (`patches/compiz/0010`).
Unmapping its grab window frees the mouse only. From another login or a text
console, `pkill -HUP -x compiz` restarts Compiz in place: the windows stay open
and the input is free again. `scripts/tests/compiz-grab-lock.sh` reproduces it.

### Dock icons look dim after login (#698, 1.27)

The glass panel lay over the dock. Cairo-Dock asks the window manager to keep it
above the panel, and a request made before Compiz runs is lost. `xprop -root
_NET_CLIENT_LIST_STACKING` shows the order. `spaced-dock-supervise` therefore
waits for `_NET_SUPPORTING_WM_CHECK` before it starts the dock.
