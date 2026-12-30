# Spaced Linux: desktop icon repair inside Caja (issue #651).
#
# The watcher that returns desktop icons stored outside every monitor used to
# be a Python process of its own (about 19 MB PSS). Caja already runs Python
# for its extensions, so the same watcher now runs in Caja's main loop. One
# Caja per session takes it (a lock in XDG_RUNTIME_DIR), and nothing here can
# take Caja down: every failure is caught and only logged.
import fcntl
import importlib.machinery
import importlib.util
import os
import sys

from gi.repository import Caja, GLib, GObject

SCRIPT = "/usr/local/bin/spaced-desktop-icon-repair"
_kept = []  # the lock and the monitors live as long as Caja


def _start_watcher():
    try:
        runtime = os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
        lock = open(os.path.join(runtime, "spaced-desktop-icon-repair.lock"), "w")
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            lock.close()
            return GLib.SOURCE_REMOVE  # another Caja of this session has it
        loader = importlib.machinery.SourceFileLoader("spaced_desktop_icon_repair", SCRIPT)
        spec = importlib.util.spec_from_loader(loader.name, loader)
        module = importlib.util.module_from_spec(spec)
        loader.exec_module(module)
        monitors = module.start_watching()
        _kept.extend([lock, module, monitors])
    except Exception as error:  # never let the watcher break the file manager
        print(f"spaced-desktop-icon-repair: not watching: {error}", file=sys.stderr)
    return GLib.SOURCE_REMOVE


class SpacedDesktopIconRepair(GObject.GObject, Caja.MenuProvider):
    def __init__(self):
        GObject.GObject.__init__(self)
        # After Caja's own start-up, so the desktop window is drawn first.
        GLib.idle_add(_start_watcher)

    def get_file_items(self, window, files):
        return []
