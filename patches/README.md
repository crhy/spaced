# Spaced patches: what each one is for

Every directory under `patches/` rebuilds one Devuan source with tracked quilt
patches (`sources.sha256` pins the upstream archives). The table lists each
patch, the problem it solves, its issue, the upstream report and its state, and
the test that fails without it.

The floor for every patch is `tests/test_patch_guards.py`: it prepares each
source through its build script's `--prepare-only` (pinned archives downloaded
and hashed, the whole series applied) and reads each patch's own added lines
back from the prepared tree. A patch whose code is not in the prepared source,
or a series that no longer applies to the pinned upstream, fails there.
Patches with a dedicated behavioural test list it first; where a patch has no
automated runtime test, the table says so and relies on the source guard.

| Patch | Problem | Issue | Upstream report and state | Test that fails without it |
|---|---|---|---|---|
| brisk-menu/0001 | Desktop-file menus expose only the app's own actions; Spaced adds its four context actions and fixes the stored `GDesktopAppInfo` lifetime | #354 | in our fork https://github.com/crhy/brhysk-menu (Brisk Menu itself is archived) | guard test |
| brisk-menu/0002 | The menu editor picks Mozo (shipped by Spaced), keeping MenuLibre/Alacarte as fallbacks | #391 | in our fork https://github.com/crhy/brhysk-menu (Brisk Menu itself is archived) | guard test |
| brisk-menu/0003 | The panel menu button icon can be changed and restored per user | #379 | in our fork https://github.com/crhy/brhysk-menu (Brisk Menu itself is archived) | guard test |
| brisk-menu/0004 | Two Menu buttons on one panel left the first empty; each backend keeps its own state | #595 | in our fork https://github.com/crhy/brhysk-menu (Brisk Menu itself is archived) | guard test |
| caja/0001 | A move falling back to copy+delete lost the chosen conflict destination | mate-desktop/caja#1888, PR merged upstream | backport; remove when the distro package carries it | guard test |
| caja/0002 | View menu and Ctrl+H did not persist the hidden-files preference | #379 | https://github.com/mate-desktop/caja/pull/1957, open (2026-12-25); Spaced keeps it even if MATE prefers the old behaviour | guard test |
| caja/0003 | Newly mounted volumes were clamped behind the panel instead of wrapped | mate-desktop/caja#85, commit 333e272 merged upstream | backport; remove when the distro package carries it | guard test |
| caja/0004 | The desktop wallpaper was stretched, not rendered at device resolution, on scaled screens | #460 | upstream reworked this code; a new version for master is being prepared | guard test |
| compiz/0001 | Title-bar button click areas sat offset from the drawn buttons | #279 | https://gitlab.com/compiz/compiz-core/-/merge_requests/190, open (2026-12-24); drop when the distro package carries it | scripts/tests/titlebar-hit-test.sh; guard test |
| compiz/0002 | Decorator pixmaps could be freed between the grab and their GLX/Damage references | none filed | https://gitlab.com/compiz/compiz-core/-/merge_requests/191, open (2026-12-24); drop when the distro package carries it | guard test; release theme exercise |
| compiz/0003 | Screenshots replaced each other within the same second | #362 | https://gitlab.com/compiz/compiz-core/-/merge_requests/193, open (2026-12-24); drop when the distro package carries it | tests/test_compiz_screenshot.py; guard test |
| compiz/0004 | Screenshots refused to start while fire painting held its screen grab | none filed | https://gitlab.com/compiz/compiz-core/-/merge_requests/192, open (2026-12-24); drop when the distro package carries it | tests/test_compiz_screenshot.py; guard test |
| compiz/0005 | Compiz waited forever for a lost refresh signal | #459 | https://gitlab.com/compiz/compiz-core/-/merge_requests/183, open (2026-12-24); drop when the distro package carries it | tests/test_compiz_vblank_wait.py; guard test |
| compiz/0006 | Windows already inside another window were managed, blanking the Menu | #601 | https://gitlab.com/compiz/compiz-core/-/merge_requests/186, open (2026-12-24); drop when the distro package carries it | tests/test_compiz_embedded_windows.py; guard test |
| compiz/0007 | The decorator crashed on a null GDBusConnection | none filed (#601 crash family) | https://gitlab.com/compiz/compiz-core/-/merge_requests/187, open (2026-12-24); drop when the distro package carries it | guard test |
| compiz/0008 | Compiz searched a plugin's whole metadata file for every option setting | none filed | https://gitlab.com/compiz/compiz-core/-/merge_requests/188, open (2027-01-01); drop when the distro package carries it | guard test |
| compiz/0009 | X errors were dropped without a trace | none filed | https://gitlab.com/compiz/compiz-core/-/merge_requests/189, open (2027-01-01); drop when the distro package carries it | scripts/tests/compiz-errors/x-errors.sh; guard test |
| compiz/0010 | A theme change while the cube turned locked the keyboard and the mouse | #696 | https://gitlab.com/compiz/compiz-core/-/merge_requests/194, open (2027-01-02); drop when the distro package carries it | scripts/tests/compiz-grab-lock.sh; tests/test_compiz_grab_lock.py |
| compiz-plugins-main/0001 | Qt got smooth-scroll events before the zoom grab activated | #371 | https://gitlab.com/compiz/compiz-plugins-main/-/merge_requests/95, open (2026-12-24); drop when the distro package carries it | tests/manual/ezoom probe; guard test |
| compiz-plugins-main/0002 | The wheel grab stole Fire Writing on the same chord | none filed | https://gitlab.com/compiz/compiz-plugins-main/-/merge_requests/95, open (2026-12-24); drop when the distro package carries it | tests/test_firepaint_shift_super.py; guard test |
| compiz-plugins-main/0003 | focuspoll killed the window manager when the a11y bus was unreachable | #601 | https://gitlab.com/compiz/compiz-plugins-main/-/merge_requests/94, open (2026-12-24); drop when the distro package carries it | tests/test_compiz_embedded_windows.py; guard test |
| elogind/0001 | Immediate poweroff/reboot dereferenced a cleared delayed_action | elogind#341, upstream commit f5d1d84 (fixed in v257.14+) | upstream fix exists; remove when Ceres ships 257.14 | tests/test_elogind_backport.py; release KVM poweroff/reboot; guard test |
| elogind/0002 | Build-only: the docs index needs external-entity resolution with current lxml | part of upstream commit 5b65792 | upstream commit exists, build-only part carried | guard test |
| elogind/0003 | Package upgrades stopped the running login manager | none, packaging-level (Forwarded: not-needed) | none | guard test |
| glycin/0001 | Idle image-loader threads never exit and wake every GTK program twice a second | #610 | fixed upstream in smol-rs/blocking commit bbb3773a, unreleased; Debian #1153687 open (2026-12-27); drop when Debian rebuilds glycin with it | guard test; scripts/vm/bench/idle-investigate.sh |
| libmatekbd/0001 | The keyboard layout indicator was invisible or tiny after a layout was added | #605 | https://github.com/mate-desktop/libmatekbd/pull/100, open (2026-12-27); drop when the distro package carries it | guard test; add/remove check in a VM, see patches/libmatekbd/README.md |
| marco/0001 | XRes returns Success, not a Boolean; sandboxed apps looked like root processes | mate-desktop/marco#786, merged upstream | backport; an upstream version supersedes it | guard test; manual sandboxed-X11 check |
| marco/0002 | An extra mask check discarded valid PID results | mate-desktop/marco#786, merged upstream | backport | guard test; manual sandboxed-X11 check |
| mate-control-center/0001 | Shortcut targets stored a bare executable name, losing launch semantics | #351 | https://github.com/mate-desktop/mate-control-center/pull/837, merged; remove when the distro package carries it | guard test |
| mate-control-center/0002 | The automatic systemd probe broke without libsystemd | mate-desktop b5f6b8cf, merged upstream | backport | guard test |
| mate-control-center/0003 | The theme chooser showed a mockup, not what a theme delivers | #461, #476 | https://github.com/mate-desktop/mate-control-center/pull/855, open (2026-12-24); drop when the distro package carries it | guard test |
| mate-control-center/0004 | Wallpaper thumbnails came from the 128 px cache on HiDPI screens | none filed | https://github.com/mate-desktop/mate-control-center/pull/854, open (2026-12-24); drop when the distro package carries it | guard test |
| mate-control-center/0005 | The theme in use was not recognised: two "Custom" themes | #608 | https://github.com/mate-desktop/mate-control-center/pull/856, open (2026-12-27); drop when the distro package carries it | guard test; VM check, see patches/mate-control-center/README.md |
| mate-control-center/0006 | Changing the theme with Appearance open left a "Custom" card behind | none filed | not sent yet | guard test; checked on a private display, see patches/mate-control-center/README.md |
| mate-media/0001 | The volume slider jumped back while it was dragged or scrolled | #705 | https://github.com/mate-desktop/mate-media/pull/243, merged upstream (1.29.1) | backport; drop when the distro package carries it; guard test; drag test with a delayed sound server, see patches/mate-media/README.md |
| mate-panel/0001 | An applet whose factory goes away mid-session stays gone until restart | #594 | https://github.com/mate-desktop/mate-panel/pull/1633, open (2026-12-24); drop when the distro package carries it | tests/test_mate_panel_applet_retry.py; scripts/tests/panel-race; guard test |
| mate-user-admin/0001 | The Users app refused any password libpwquality disliked ("Try to avoid common words") with no way past it | #669 | not sent yet; MATE may want it as an option rather than the default | tests/test_user_admin_password_advice.py; guard test |
| wsdd2/soap-utf8 | Metadata requests with "charset=utf-8" in Content-Type got HTTP 400, so Windows showed the computer without its name and workgroup | #650 | upstream repository gone; Debian bug against wsdd2 prepared 2026-12-30 (send pending); drop when Debian/Devuan carry it | WSD probe in docs/benchmarks/1.27-wsd-trial.md; guard test |

`patches/xorg-server/` carries no local patch: the rebuild is based on Devuan's
ABI-fixed `2:21.1.26-1devuan1` rebase (xserver merge request 2355 restores the
DamageRec driver ABI), and `scripts/iso/build-xorg-server.sh` verifies the
rebase carries it (no `pListHead` in DamageRec). `tests/test_xorg_patch_set.py`
keeps that claim honest (issues #298, #401).

Keeping these fixes alive across releases: `scripts/check-patched-upstream.sh`
(notices when Devuan ships a newer version of a patched source, daily workflow
files an issue), the APT pin from `scripts/gen-patched-pins.sh` (issue #601)
keeps the rebuilt packages ahead of Devuan's, and `make release` refuses to
start on a divergence older than 14 days without a reason in
`config/patched-upstream-accepted.txt`.
## Before a patch goes upstream

Every project has its own rules; read its contribution guide first and follow it.

**MATE Desktop** (<https://github.com/mate-desktop/.github/blob/master/CONTRIBUTING.md>, read 2026-12-25):

- AI help is welcome and gets no special treatment. Whoever sends the patch is
  responsible for every line and must be able to explain and defend it, so the
  sender gets a plain explanation of the patch before it is sent.
- Build and test it against the current upstream source first.
- One small, focused problem per commit. No reformatting, no side changes.
- AI help is named with `Assisted-by: Claude Code`. `Co-Authored-By` with an AI
  account is not allowed there.
- Short commit messages: the problem and the fix, written for people.

A question from a maintainer to the sender ("did you review this?") is answered
by the sender in person. A patch upstream declines can still stay in Spaced.
