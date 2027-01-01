# Compiz decorator fixes

See [Compiz architecture and upstream strategy](../../docs/dev/COMPIZ.md) for
the rendering/lifetime model, internal Marco fallback, diagnostic commands,
verification matrix and recommendation to submit these as independent
upstream fixes after rebasing and validation. All seven patches remain downstream;
this documentation does not claim an upstream submission.

Spaced 10.26.7 rebuilds Debian/Ceres `compiz 2:0.8.18-9` as
`2:0.8.18-9+spaced10.26.7`. It retains the title-bar button fix first
shipped in 10.26.2 (issue [#279](https://github.com/crhy/spaced/issues/279))
and protects decoration pixmaps during theme changes. It also gives Compiz
screenshots sortable date-and-time filenames (issue
[#362](https://github.com/crhy/spaced/issues/362)) and lets a screenshot
selection start while fire painting holds its screen grab.

With a Marco theme the decorator "compensated" for Marco's invisible resize
border by moving the click area of every right-hand title-bar button left by
that border (10 px) and **down** by it. The geometry libmarco returns already
includes the border, so the result was a click area displaced from the drawn
button: measured with `scripts/tests/titlebar-hit-test.sh`, only 15 px of the
28 px title bar responded (18 px once the theme boxes were enlarged), and the
area sat about 10 px left of the icon. The patch removes the compensation.

The second patch holds the X server grab from the decoration pixmap geometry
query through creation of its GLX and Damage references. Otherwise the
decorator can free the pixmap between those requests, making
`glXCreatePixmap` fail and Compiz launch Marco. A diagnostic build reproduced
that failure from `decorGetTexture` during a Windows 7 theme switch in
VirtualBox. Release testing exercises all 13 themes repeatedly. Remove this
patch when upstream provides equivalent protection for this lifetime race.

The third patch replaces Compiz's directory-dependent `screenshot1.png`
sequence with `screenshot-YYYY-MM-DD_HH-MM-SS.png`; captures made in the same
second receive `-2`, `-3`, and so on instead of replacing an existing file.

The fourth patch is about grabs, not filenames. `shotInitiate` in
`plugins/screenshot.c` refused to start whenever any plug-in other than
`screenshot` already held a screen grab, and fire painting holds one for the
whole stroke (`pushScreenGrab (s, None, "firepaint")`), so Ctrl + Shift +
left drag did nothing at all while fire was being drawn. The core already
nests a second screen grab onto a held one (`XChangeActivePointerGrab`) and
restores the outer grab when the selection ends, and firepaint only adds
points and paints particles, so the refusal now accepts a `firepaint` grab.
The capture is a `glReadPixels` taken after the whole paint chain, and Compiz
renders into the root window, so the fire is inside the saved image.

Source archives and Debian packaging come from
`https://pkgmaster.devuan.org/merged/pool/DEBIAN/main/c/compiz/`;
their SHA-256 hashes are pinned in `sources.sha256`. Build with
`scripts/iso/build-compiz.sh` inside the same disposable chroot as Marco
(`make marco` runs both). `--prepare-only` verifies, unpacks, applies the
patches and stops. Artifacts stay under `build/compiz`.

Because the Compiz binary packages depend on each other by exact version,
all of `compiz`, `compiz-core`, `compiz-gnome`, `compiz-mate`,
`compiz-plugins` and `libdecoration0t64` are shipped from this build.

Validation: `scripts/tests/titlebar-hit-test.sh` in a session using the
rebuilt decorator must report each button's click area as tall as the button
box and ending within a few pixels of the window's right edge.

The fifth patch puts a time limit on Compiz's wait for the monitor's refresh.
`waitForVideoSync` called `glXWaitVideoSyncSGI` from the main loop; that call
has no timeout, so one lost notification stopped Compiz for good (issue
[#459](https://github.com/crhy/spaced/issues/459)). A helper thread with its own
X connection makes the call now. A frame is held back for at most 100 ms, frames
are painted without the signal while one is overdue, and a new helper starts
after one second, at most eight times per session. It covers every driver and is
a candidate for upstream.

The sixth patch keeps Compiz away from windows that have left the root window
(issue [#601](https://github.com/crhy/spaced/issues/601)): the Menu, the window
list and Show Desktop could be blank after login. Compiz is busy loading its
plugins then and handles the CreateNotify of a panel applet after mate-panel has
already taken the applet's window into the panel. It managed the window as a
top-level one and answered an old size request with a synthetic ConfigureNotify.
GTK in the panel took that size for the real one, skipped the resize that was
due, and the applet stayed one pixel wide. `addWindow` now treats such a window
like a destroyed one, and `sendConfigureNotify` asks the X server first whether
the window is still a top-level one. 40 logins with the tools in
`scripts/tests/panel-race`: 2 to 5 broken before, none after. Drop it when
upstream compiz-core has an equivalent fix.

The seventh patch lets the window decorator run without a session bus: it used
the NULL connection and libdbus ended the program. It now logs the reason and
draws the default shadow. Drop it when upstream compiz-core has it.

The eighth patch makes Compiz start faster. While Compiz set up an option, it
looked up each of the option's settings (default, minimum, maximum, grab rules)
by searching the plugin's whole metadata file again, and the installed files
carry every translation of every description. With bigboy's 32 plugins that was
64% of Compiz's start-up work. Compiz now finds the option once and reads its
settings from there, in the same order as before, so the results are the same:
all 1069 options, values and metadata, compared byte for byte. Start-up work
went from 2,767 to 1,295 million instructions, and on a Ryzen 7 7800X3D Compiz
goes idle after 160 ms of CPU time instead of 260 ms (more saved on slower
machines). Because #601 depended on Compiz's start-up timing, the 12.26.5
packages went through 80 logins with `scripts/tests/panel-race`: none broken,
against 4 of 40 with the 12.26.1 Compiz beside them. The measurements are in
[Compiz performance](../../docs/dev/COMPIZ-PERFORMANCE.md). Drop it when
upstream compiz-core has it.

The ninth patch logs X errors instead of dropping them. Compiz counted them
for its own checks and printed them only when built with `DEBUG`, so nothing in
`~/.xsession-errors` showed a request failing. Most are harmless races (a window
destroyed while Compiz still works on it), so each kind of error is logged once
with the request and the resource, then again at 10, 100, 1000, ... errors of
that kind. 3000 windows created and destroyed as fast as possible cause about
33,000 errors, which make 10 log lines; a quiet start logs one. Reproduce with
`scripts/tests/compiz-errors/x-errors.sh`. Drop it when upstream compiz-core has
it.

The tenth patch stops Compiz from reloading its plugins while one of them holds
the keyboard and the mouse (issue [#696](https://github.com/crhy/spaced/issues/696)).
A theme change turns plugins on and off. Done while the cube turned, a window
was moved or the switcher was open, it unloaded the plugin that held the input,
which could then not release it: the keyboard and the mouse were lost until
Compiz was restarted. Only Expo and the wall release theirs when they are
unloaded. The new plugin list now waits until the input is free. Measure it with
`scripts/tests/compiz-grab-lock.sh`. Drop it when upstream compiz-core has it.
