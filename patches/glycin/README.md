# glycin: the image loader behind gdk-pixbuf

Since gdk-pixbuf 2.44 every GTK program loads its icons and pictures through
glycin. Debian builds glycin with librust-blocking 1.7.0, whose idle worker
threads never exit: one or two in the panel, each applet, Caja, the settings
daemon and the network applet, each waking twice a second for as long as the
session lasts. On an idle 12.26.4 desktop that was the largest source of
wake-ups (issue #610).

`0001-let-idle-image-threads-exit.patch` builds glycin against a copy of that
crate with the upstream correction
[bbb3773a](https://github.com/smol-rs/blocking/commit/bbb3773a). It is merged
upstream but in no release yet; Debian tracks it as
[#1153687](https://bugs.debian.org/1153687).

The image carries `libglycin-2-0` and `glycin-loaders`; the other binaries go to
the APT archive. Remove this rebuild when Debian's glycin is built with a
corrected crate. The build stops by itself when Debian's `blocking` is no longer
the version this patch was written for.
