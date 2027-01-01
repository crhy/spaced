# Compiz in Spaced Linux

Source review: 23 October 2026, against the shipped 10.26.6 tree. This is a
maintenance guide; proposed work below is not a claim that it already ships.
See the [release evidence](../releases/10.26.6/10.26.6-RELEASE-REVIEW.md) and
[post-release issue audit](../releases/10.26.6/10.26.6-POST-RELEASE-AUDIT.md).

## Which Compiz, and who owns what?

Spaced ships the Reloaded C implementation, Debian/Ceres `2:0.8.18-9`
rebuilt as `2:0.8.18-9+spaced10.26.7`. That suffix follows the Compiz package
build, not the OS release. Ubuntu's C++ 0.9 implementation is a
different codebase; patches and plugin compatibility cannot be assumed to
transfer between them. Marco remains a packaged dependency and supplies
decoration-theme code through libmarco. A Marco theme setting does not mean
Marco is managing the desktop.

| Layer | Responsibility and source |
|---|---|
| MATE session | Starts the required `spaced-window-manager`, selected by `overlays/usr/share/glib-2.0/schemas/90_spaced-linux.gschema.override` |
| Spaced launcher | `overlays/usr/local/bin/spaced-window-manager`: startup probe, failure notice and bounded restart delay |
| Compiz core | Owns X window management, redirected window textures, composition and input dispatch |
| Plugins | Wrap core hooks and add decoration, movement, effects, workspace cube, zoom and other behavior |
| Configuration | `ccp`, libcompizconfig and the seeded INI profile select plugins and options |
| Decoration | `spaced-window-decorator` supervises `gtk-window-decorator --replace`; GTK/libmarco draw theme frames, Compiz's decoration plugin consumes their pixmaps |
| Wallpaper | MATE settings daemon; normal theme switching does not restart Compiz, Caja or the panel |

The decorator's autostart entry and Compiz's decoration command both use
`spaced-window-decorator`. Its per-display flock permits one supervisor;
children close descriptor 9 so they cannot strand the lock. It retries
nonzero exits with a delay capped at 30 seconds while X is alive. This is
separate from the window-manager supervisor.

## How a window reaches the display

```mermaid
flowchart LR
    A[Application draws into X window] --> B[X Composite redirects window]
    B --> C[Pixmap imported through GLX]
    D[X Damage reports changed content] --> E[Compiz schedules repaint]
    C --> E
    F[Plugin transforms and effects] --> E
    G[GTK decorator frame pixmaps] --> H[Decoration plugin]
    H --> E
    E --> I[OpenGL composed output]
```

In the pinned source, `src/display.c` and `src/window.c` manage Composite
redirection, `src/screen.c` sets up rendering, and `src/texture.c` imports
pixmaps. Damage events identify changed content; repaint scheduling and
plugin hooks determine the final composition. Plugins commonly use
`WRAP`/`UNWRAP` to interpose on core functions, so activation and ordering
matter. An individual application's redraw, the decorator's redraw, and
Compiz's repaint are distinct operations.

The decorator publishes frame data and pixmap identifiers using the
libdecoration protocol. The compositor imports those resources. A pixmap ID
is not ownership of the underlying resource: the other X client can destroy
it between requests. This distinction explains the 10.26.6 race below.

## Configuration that actually ships

The seed is `overlays/etc/skel/.config/compiz/compizconfig/Default.ini`,
installed as `~/.config/compiz/compizconfig/Default.ini`. The companion
`config` selects the INI backend, MATE integration and plugin autosorting.
This is not the `.config/compiz-1` layout. Existing users receive selected
default migrations through `overlays/usr/lib/spaced-linux/migrate-desktop.py`;
replacing their entire profile would discard customization.

The active plugin list is:

```text
core ccp commands decoration fade firepaint glib matecompat minimize
mousepoll move neg obs place png imgjpeg regex resize screenshot snap svg thumbnail
grid workarounds cube 3d focuspoll rotate scale ezoom switcher
```

Sections for `wobbly`, `animation` and `expo` exist, but those plugins are not
in the active list. A section alone does not enable an effect. The profile
uses four horizontal workspaces and one vertical workspace. Useful defaults:

| Action | Binding / implementation |
|---|---|
| Move window | Alt + left drag, `move` |
| Resize window | Super + right drag, `resize` |
| Zoom | Shift + Super + wheel, or Up/Down, `ezoom` |
| Fire Writing | Shift + Super + left drag, `firepaint` (clear: Shift + Super + right drag) |
| Compiz screenshot selection | Ctrl + Shift + left drag, `screenshot` |
| MATE screenshot selection | Shift + Print, `mate-screenshot --area` |
| Terminal | Ctrl + Alt + T, `matecompat` |
| Grid tiling | Ctrl + Alt + Numpad_1 … Numpad_9 to align a window to the matching screen edge/corner, centre `Numpad_5`, maximise `Numpad_0`, or drag a window's title bar to a screen edge/corner, `grid` |
| Hot corner | Top-left corner opens the window picker only on themes with a top panel (issue [#464](https://github.com/crhy/spaced/issues/464)); every other theme has no corner action. The binding is the `scale` plug-in's edge, so the option stays editable in ccsm and a corner the user set there survives every theme switch |

The `grid` plug-in ships with no `[grid]` section: the upstream
compiz-plugins-extra defaults are exactly the behaviour above, so the seed only
activates the plug-in and never writes these key bindings.

The two screenshot paths have different behavior. Issue
[#305](https://github.com/crhy/spaced/issues/305) requests feedback for the
Compiz path; documenting the MATE shortcut does not resolve it.

Watch the Compiz tutorial: [Compiz on Spaced Linux: a 5-minute tour](https://youtu.be/csKKNzKwrMg)
shows these bindings while their effect is on screen — moving and resizing, Alt+Tab and
the window spread, the workspace cube, zoom, transparency and inverted colours, the
built-in shortcuts, fire painting and CompizConfig Settings Manager.

### Behaviour and keys per theme

`MOTION` in `spaced-theme-opacity` holds what each theme changes; the user's
list is [THEME-KEYS.md](../user/THEME-KEYS.md). A value is only written over
Compiz's default or over the last theme's value, never over the user's own, and
`~/.config/spaced/compiz-motion.json` records which ones are ours.

Limits of Compiz 0.8 that decided how it is done:

- `rotate_to_N_window_key` does nothing, and no command or shortcut can use
  Escape: Compiz keeps that key.
- A command starts while Compiz still holds the keyboard. `spaced-hotkey-action
  menu` therefore waits until the keys are up before it taps Super.
- A running Compiz reads a changed profile after about five seconds and holds
  the last theme's keys until then. `spaced-tiling` asks again for refused keys.

### Tiling in the Hyprland theme

`spaced-tiling` arranges windows for Compiz; it is not a window manager. It runs
only with the theme `hyprland`, remembers where each window was and puts it back
when it ends.

| Part of #680 | State |
|---|---|
| Workspaces 1–4, close, minimize, maximize, move, resize | Compiz itself |
| Dwindle layout, gaps, focus, swap, size, float, pop, scratchpad, take and send | `spaced-tiling` |
| Groups, scrolling layout, workspaces 5–10 and per output, drop-down console | not supported |

## Three shipped fixes

All three patches are in [the patch queue](../../patches/compiz/README.md),
currently marked `Forwarded: no`.

1. **Title-bar hit geometry (10.26.2 onward).** The GTK decorator applied an
   extra invisible-border offset to coordinates already adjusted by
   libmarco. Right-hand button hit areas moved roughly ten pixels left and
   down. Removing that compensation fixes the coordinate error. Enlarging
   CSS button boxes only masked part of it. Use
   `scripts/tests/titlebar-hit-test.sh` to compare painted and clickable
   bounds, including maximized windows and different themes/scales.
2. **Decoration pixmap lifetime (10.26.6).** `decorGetTexture` queried geometry,
   imported the pixmap through GLX and created a Damage reference in separate
   requests. A theme change could free the pixmap between them.
   `0002-protect-decoration-pixmap.patch` holds `XGrabServer` across that
   interval and releases it on the normal and checked error paths. A
   diagnostic stack identified this path during a VirtualBox Windows 7 theme
   switch. The diagnostic run completed 39 theme changes after the fix;
   final release checks covered 13 themes in each of four VM configurations.
3. **Screenshot filenames (10.26.7).** `0003-screenshot-timestamp-filenames.patch`
   replaces Compiz's directory-dependent `screenshot1.png` sequence with
   `screenshot-YYYY-MM-DD_HH-MM-SS.png`; captures made in the same second get
   `-2`, `-3`, and so on instead of replacing an existing file (issue
   [#362](https://github.com/crhy/spaced/issues/362)).

## How a mouse shortcut reaches a plug-in

Compiz 0.8 never calls `XGrabButton` for a configured shortcut, so no X client
sees a `GrabButton` request when CCSM changes one. The path is:

1. Core selects **XI** button/key events on the root window
   (`src/display.c:2732` selects the core mask, and `xi2CoreMask()` returns 0
   when the XI extension is present; `xi2SelectInput()` then selects
   `XI_ButtonPress`/`XI_ButtonRelease`). Core also selects core button masks
   on its screen-edge windows and takes an `AnyButton`/`AnyModifier` passive
   grab on every managed client window and decoration frame
   (`src/window.c:2269`, `src/window.c:1286`).
2. The X server activates the topmost matching passive grab, or falls back to
   the XI mask on the root window, and delivers one event to Compiz.
3. `handleActionEvent()` in `src/event.c` matches the event against every
   plug-in's bindings. Button matching is exact on the non-ignored modifier
   bits: `(bindMods & modMask) == (event->state & modMask)` (`src/event.c:333`),
   where `ignoredModMask` is CapsLock plus NumLock/ScrollLock
   (`src/display.c:1274`). A binding that names Shift+Super therefore still
   matches a `Shift+NumLock+Super` press.
4. The plug-in's initiate runs. Effects that need the pointer usually call
   `pushScreenGrab()` (`src/screen.c:2890`, a pointer grab retargeted to the
   invisible grab window plus a keyboard grab) and refuse to start when another
   plug-in already holds one, through `otherScreenGrabExist()`
   (`src/screen.c:3011`). Passing only `NULL` means "any grab blocks me".

A grab is held for the whole press-and-release cycle, so a plug-in that grabs
for a *modifier chord* alone hides every other button on that chord. That is
the cause of the Fire Writing regression: the ezoom wheel fix
(`patches/compiz-plugins-main/0001-ezoom-consume-smooth-scroll.patch`) takes a
screen grab named `ezoom-wheel` as soon as Shift+Super is held, and
`firepaint.c:477` refuses to initiate while any grab exists. `0002-ezoom-wheel
-grab-yields-to-other-buttons.patch` releases that grab while a non-wheel button
is pressed and re-acquires it when the button comes back up. Symptom to
recognise: the shortcut works when a different chord is configured, the press
reaches Compiz in `xrecord`, and no `GrabPointer`/`GrabKeyboard` request is
made for the effect. Check `strings /usr/lib/compiz/libezoom.so | grep ezoom-wheel`
to confirm which ezoom build is installed.

An X server grab defers other clients' requests and close-down processing;
it is neither a thread mutex nor a GPU completion fence. See the primary
[Xlib specification, Grabbing the Server](https://xorg.freedesktop.org/archive/current/doc/libX11/libX11/libX11.html).
Keep the interval short. Before upstream submission, examine GLX stalls,
already-invalid pixmaps, every failure path and the fatal fallback inside
`bindPixmapToTexture`. Successful theme cycling is regression evidence,
not proof that every driver/lifetime failure is covered.

## Startup checks and the internal fallback distinction

The launcher requires `DISPLAY`, a successful 15-second `glxinfo -B` probe,
`direct rendering: Yes`, and a renderer string. These checks do **not**
explicitly establish `GLX_EXT_texture_from_pixmap` support or hardware
acceleration: software renderers can also report direct rendering. Failed
startup displays one notice per session with logout/terminal choices.

After launch, a nonzero Compiz exit while X remains alive triggers backoff
from one to 30 seconds; surviving 60 seconds resets the delay. Clean exit or
X shutdown stops supervision.

However, the Compiz binary has its own `launchFallbackWM()` in `src/main.c`.
It can use `execlp` to replace itself with Marco in a MATE session. Both the
fatal `glXCreatePixmap` path in `src/texture.c` and the segmentation-fault
handler can reach fallback. An exec preserves the PID: an unchanged child
PID and a waiting launcher do not establish that Compiz is still running.
The launcher chooses no fallback itself, but it does not currently prevent
or detect this internal replacement. The 10.26.6 patch fixes one trigger;
it does not remove fallback from the binary.

The launcher's failure-dialog VM advice also differs from the tested
release configurations. The final matrix used KVM standard VGA and
VirtualBox VBoxVGA, BIOS and UEFI. Do not infer validated virtio-GL or
VBoxSVGA support from that dialog text. Reconcile the advice in a future
tested package revision.

## Diagnosing a report

Run read-only checks in the affected graphical session as its user:

```sh
cat /etc/os-release
dpkg-query -W compiz-core compiz-plugins compiz-plugins-extra libdecoration0t64
glxinfo -B
glxinfo | grep -F GLX_EXT_texture_from_pixmap
xprop -root _NET_SUPPORTING_WM_CHECK
pgrep -a -x compiz
pgrep -a -x marco
pgrep -af 'gtk-window-decorator|spaced-window-decorator'
```

Use the window ID returned by `_NET_SUPPORTING_WM_CHECK` with
`xprop -id WINDOW_ID _NET_WM_NAME _NET_WM_PID`. If a PID is advertised,
check `readlink /proc/PID/exe` and its command line. Correlate those results
with `~/.xsession-errors` and the system logger's `spaced-window-manager`
messages. Record actual renderer, driver, resolution, display count, theme,
profile and a minimal reproducer. Avoid collecting unrelated private window
titles or a full home directory. Check process identity after every stress
cycle, alongside visual correctness and input response.

For a whole-machine crash, collect kernel/OOM evidence and process memory
before blaming the compositor. The OptiPlex report
[#360](https://github.com/crhy/spaced/issues/360) has no established root
cause; local AI memory pressure is a hypothesis, not a Compiz diagnosis.

## Build and verification boundary

`scripts/iso/build-compiz.sh` verifies source archive SHA-256 values from
`patches/compiz/sources.sha256` before unpacking and applying the quilt queue.
`make marco` builds Marco and Compiz in the disposable chroot. Ship all six
matching binary packages: `compiz`, `compiz-core`, `compiz-gnome`,
`compiz-mate`, `compiz-plugins`, `libdecoration0t64`.
`compiz-plugins-extra` is separately packaged; a core change also needs an
ABI and plugin compatibility check against the installed extra plugins.

For each change, start from a fresh seeded profile and also test a migrated,
customized profile. Record package versions and immutable source revision.

| Test | Acceptance evidence |
|---|---|
| Decoration geometry | Clickable bounds match painted controls across themes, scale, maximize/unmaximize |
| Pixmap lifetime | Rapid repeated theme changes and window create/destroy; no GLX errors, fallback or stuck server |
| Session recovery | Controlled abnormal exit, clean logout, X shutdown; one decorator, bounded restarts, no lock leak |
| Effects and input | Cube, zoom, switcher, screenshot, move/resize, panel/menu shortcuts still usable |
| Renderer matrix | Software rendering and affected Intel/AMD/NVIDIA hardware reported separately; include multi-monitor and suspend/resume |
| Upgrade | All matching packages installed, old profile customization retained, session restart tested |

The released VM matrix does not cover physical GPU drivers, all display
configurations or suspend/resume. Unit/static checks cannot replace those
tests.

## Improvements and upstream strategy

Priority work is to make actual WM identity visible and define an explicit
internal-fallback policy; improve startup capability diagnostics; then
reconcile VM guidance. These need behavior tests and a new package revision.
Keep distro launch policy, profile defaults and user-facing failure UI here.

Measure performance before changing effects. Compare a fixed workload and
renderer with one plugin change at a time. Record idle and interaction CPU,
RSS, frame-time p50/p95/p99, missed frames and input latency at fixed
resolution, refresh, power policy and synchronization settings. Separate
software from hardware results. The seeded mouse polling interval is 100 ms
and firepaint allows 4,000 particles; these are candidates to measure, not
evidence of an idle leak or a reason for blanket removal. Optimize only when
the measured improvement preserves the intended interaction.

The canonical upstream is [Compiz Reloaded on GitLab](https://gitlab.com/compiz/compiz-core);
the [GitHub repository](https://github.com/compiz-reloaded/compiz) identifies
itself as a mirror. On 23 October 2026 both master branches pointed to
[`aeab754a34fa45820385a059e78978feaf81b6de`](https://gitlab.com/compiz/compiz-core/-/commit/aeab754a34fa45820385a059e78978feaf81b6de),
dated 7 August 2025. This proves development after the 0.8.18 release; it
does not establish current response time or guaranteed review.

At that revision the relevant
[decorator offset](https://gitlab.com/compiz/compiz-core/-/blob/aeab754a34fa45820385a059e78978feaf81b6de/gtk-window-decorator/gtk-window-decorator.c)
and [unprotected pixmap import](https://gitlab.com/compiz/compiz-core/-/blob/aeab754a34fa45820385a059e78978feaf81b6de/plugins/decoration.c)
remain. Prepare **two independent upstream merge requests** after rebasing
and reproducing against upstream: include the libmarco version and geometry
measurements for the first; the trace, lifetime explanation, failure-path
review and renderer matrix for the second. Offer a small reproducer and
before/after results. Follow each file's license: the tree contains mixed
GPL, LGPL and permissive licensing, not a single blanket license.

**Recommendation: retain the small downstream patch queue and contribute
general fixes upstream; do not create a full Compiz fork now.** No upstream
submission is claimed by this document. A fork becomes justified only if
critical reproducible fixes cannot be maintained collaboratively and Spaced
can commit named maintainers, release/security ownership, driver CI and
plugin ABI support. A cosmetic rename or an old version number is not that
case. Assess MATE independently: our use of its schemas and libmarco does
not establish a need to fork the whole desktop.

## Keeping the Compiz fixes alive

The rebuilt Compiz packages are pinned at 990 from the Spaced origin, so Devuan's
newer compiz cannot silently replace the repairs in `patches/compiz/` and
`patches/compiz-plugins-main/`. The daily upstream check files an issue when Devuan
moves ahead, and a release older than 14 days behind is refused unless a reason is
recorded; `tests/test_patch_guards.py` and the `panel-logins` gate step keep the
patches and the desktop verified on every candidate. See
`docs/dev/601-PANEL-APPLETS.md` for the full mechanism.
