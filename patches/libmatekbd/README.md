# libmatekbd fix

`0001-redraw-indicator-after-allocation.patch` makes the keyboard layout
indicator show up when a second layout is added (Spaced issue #605).

The tray icon learns its size through `size-changed`, which GTK emits while it
allocates the tray window. The library drew its label right there, and GTK
drops a resize that is asked for during an allocation. The first indicator of a
session stayed 1 pixel wide, so nothing was visible until the layout was
switched; adding the layout again gave a label shrunk to 16 pixels. The size is
now remembered and the label drawn from an idle callback.

Checked in a VM on 12.26.4: add, remove and add a layout in two fresh
settings-daemon sessions. Without the patch the indicator is missing, then
tiny; with it the label has its full size each time. The code is in
`libmatekbdui.so.4`, not `libmatekbd.so.4`: a hand test has to replace the
former.

Upstream: https://github.com/mate-desktop/libmatekbd/pull/100
