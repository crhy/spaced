---
name: panel-applets-1px-compiz
description: "Root cause of blank MATE panel applets after login (crhy/spaced#601): Compiz manages already-embedded plugs; fixes, evidence, upstream state"
metadata:
  node_type: memory
  type: project
  originSessionId: 0361d798-4afb-50a5-9a36-938cc3d10ae8
  modified: 2026-12-24T00:08:05.040Z
---

Blank Menu / window list / Show Desktop after login = applet window 1 px wide inside its slot (no crash). Cause, proven 2026-12-23
(12/80 logins broke on a private Xorg with bigboy's Compiz profile; traced): Compiz, busy at login, handles a plug's CreateNotify after
mate-panel embedded it -> addWindow() manages it -> stale ConfigureRequest -> moveResizeWindow() sends a synthetic ConfigureNotify with
StructureNotifyMask -> GDK in mate-panel caches that geometry -> GtkSocket's gdk_window_move_resize() is skipped as a no-op, never retried.

Fixes: Spaced branch fix/compiz-embedded-windows (patches/compiz/0006 core, 0007 gwd NULL D-Bus, compiz-plugins-main/0003 focuspoll
abort) - 0/40 broken vs stock 2-5/40. GTK fix (GDK ignores synthetic ConfigureNotify for embedded windows; GtkSocket always sends the
size, logs X errors) also 0/40. Upstream branches ready in ~/merge-work/panel-root/upstream (compiz-core, compiz-plugins-main, gtk3
gtk-3-24, at-spi2-core, mate-panel, mate-settings-daemon); GitLab ones need rhY's login; none submitted yet (2026-12-23).
Harness: scripts/tests/panel-race/ on that branch (rootless dummy Xorg via bwrap, login-trial.sh with FREEZE, applet-widths.py, xrec.c).
Fleet tasks s601a (packaging) and s601b (panel matrix gate) queued.

**Why:** rhY: "No more panel crashes. This is our top priority" and "I don't want a bandaid" - the other session's mate-panel resize
poller (branch fix/panel-width-and-gates, patch 0002) is a band-aid and must not ship.
**How to apply:** if blank applets come back, check the Compiz patch is installed (`strings /usr/bin/compiz | grep "not a top-level
window any more"`) before suspecting anything else; reproduce with the harness, never on :0. Related: [[spaced-1226-release]].
