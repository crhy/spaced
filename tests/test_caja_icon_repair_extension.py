"""#651: the desktop icon watcher runs inside Caja, once per session."""
import importlib.util
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXTENSION = ROOT / "overlays/usr/share/caja-python/extensions/spaced-desktop-icon-repair.py"


def load_extension():
    gi = types.ModuleType("gi")
    repository = types.ModuleType("gi.repository")

    class GObject:  # stand-ins: the test never needs a real Caja
        def __init__(self):
            pass

    repository.GObject = types.SimpleNamespace(GObject=GObject)
    repository.Caja = types.SimpleNamespace(MenuProvider=type("MenuProvider", (), {}))
    repository.GLib = types.SimpleNamespace(SOURCE_REMOVE=False, idle_add=lambda fn: fn())
    gi.repository = repository
    saved = {name: sys.modules.get(name) for name in ("gi", "gi.repository")}
    sys.modules.update({"gi": gi, "gi.repository": repository})
    try:
        spec = importlib.util.spec_from_file_location("icon_repair_ext", EXTENSION)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    finally:
        for name, value in saved.items():
            if value is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = value
    return module


class CajaIconRepairExtensionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.calls = self.root / "calls"
        script = self.root / "spaced-desktop-icon-repair"
        script.write_text(f"def start_watching():\n"
                          f"    open({str(self.calls)!r}, 'a').write('watch\\n')\n"
                          f"    return ['monitor']\n")
        self.old_runtime = os.environ.get("XDG_RUNTIME_DIR")
        os.environ["XDG_RUNTIME_DIR"] = str(self.root)
        self.addCleanup(self.restore_runtime)
        self.script = script

    def restore_runtime(self):
        if self.old_runtime is None:
            os.environ.pop("XDG_RUNTIME_DIR", None)
        else:
            os.environ["XDG_RUNTIME_DIR"] = self.old_runtime

    def test_one_watcher_per_session_and_no_menu_items(self):
        first, second = load_extension(), load_extension()
        for module in (first, second):
            module.SCRIPT = str(self.script)
        first.SpacedDesktopIconRepair()
        second.SpacedDesktopIconRepair()  # another Caja of the same session
        self.assertEqual(self.calls.read_text(), "watch\n")
        self.assertEqual(len(first._kept), 3)
        self.assertEqual(second._kept, [])
        self.assertEqual(first.SpacedDesktopIconRepair().get_file_items(None, []), [])

    def test_a_broken_watcher_never_raises_into_caja(self):
        module = load_extension()
        self.script.write_text("raise RuntimeError('broken')\n")
        module.SCRIPT = str(self.script)
        module.SpacedDesktopIconRepair()  # must not raise
        self.assertEqual(module._kept, [])


if __name__ == "__main__":
    unittest.main()
