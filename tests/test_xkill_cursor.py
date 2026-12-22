import unittest
import struct
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
OVERLAY = ROOT / "overlays"
ICONS = OVERLAY / "usr/share/icons"
CURSOR = ICONS / "Spaced-Cursors/cursors/pirate"
INDEX = ICONS / "Spaced-Cursors/index.theme"


class XkillCursorTests(unittest.TestCase):
    def test_wrapper_forces_red_x_without_changing_desktop_theme(self):
        wrapper = OVERLAY / 'usr/local/bin/xkill'
        text = wrapper.read_text()
        self.assertTrue(wrapper.stat().st_mode & 0o111)
        self.assertIn('export XCURSOR_THEME=Spaced-Cursors', text)
        self.assertIn('export XCURSOR_THEME_CORE=1', text)
        self.assertIn('exec /usr/bin/xkill "$@"', text)
        self.assertNotIn('gsettings set', text)

    def test_cursor_is_xcur_binary(self):
        self.assertTrue(CURSOR.is_file(), "the xkill cursor file is missing")
        self.assertEqual(b"Xcur", CURSOR.read_bytes()[:4],
                         "the xkill cursor is not an XCUR binary file")

    def test_index_inherits_adwaita(self):
        self.assertTrue(INDEX.is_file(), "the cursor theme index is missing")
        self.assertIn("Inherits=Adwaita", INDEX.read_text(encoding="utf-8"),
                      "the cursor theme does not inherit Adwaita")

    def test_every_spaced_metatheme_keeps_the_xkill_cursor(self):
        themes = sorted((OVERLAY / "usr/share/themes").glob("Spaced-*/index.theme"))
        self.assertTrue(themes)
        for theme in themes:
            with self.subTest(theme=theme.parent.name):
                self.assertIn("CursorTheme=Spaced-Cursors", theme.read_text(encoding="utf-8"))

    def test_cursor_has_all_sizes_with_centered_hotspots(self):
        data = CURSOR.read_bytes()
        self.assertEqual(b"Xcur", data[:4], "the xkill cursor is not an XCUR file")
        _header, _version, ntoc = struct.unpack_from("<III", data, 4)
        self.assertEqual(ntoc, 4)
        frames = {}
        for index in range(ntoc):
            chunk_type, nominal_size, position = struct.unpack_from(
                "<III", data, 16 + index * 12)
            self.assertEqual(chunk_type, 0xfffd0002)
            (header, image_type, subtype, version, width, height,
             xhot, yhot, delay) = struct.unpack_from("<IIIIIIIII", data, position)
            self.assertGreaterEqual(header, 36)
            self.assertEqual(image_type, chunk_type)
            self.assertEqual(subtype, nominal_size)
            self.assertEqual(version, 1)
            self.assertEqual(delay, 50)
            frames[nominal_size] = (width, height, xhot, yhot)
        self.assertEqual(frames, {
            24: (24, 24, 12, 12),
            32: (32, 32, 16, 16),
            48: (48, 48, 24, 24),
            64: (64, 64, 32, 32),
        })

    def test_build_reproduces_the_shipped_cursor(self):
        # Run the real build in a throwaway tree and check the produced binary
        # has the committed frame layout, instead of matching the script text.
        import shutil
        import subprocess
        import tempfile
        if not (shutil.which("rsvg-convert") and shutil.which("xcursorgen")):
            self.skipTest("needs rsvg-convert and xcursorgen")
        source = ROOT / "branding/cursors/xkillcursor.svg"
        self.assertTrue(source.is_file())
        with tempfile.TemporaryDirectory() as temp:
            tree = Path(temp)
            (tree / "branding/cursors").mkdir(parents=True)
            shutil.copy(source, tree / "branding/cursors/xkillcursor.svg")
            shutil.copy(ROOT / "branding/cursors/build-xkill-cursor.sh",
                        tree / "branding/cursors/build-xkill-cursor.sh")
            run = subprocess.run(["bash", str(tree / "branding/cursors/build-xkill-cursor.sh")],
                                 capture_output=True, text=True, timeout=120)
            self.assertEqual(run.returncode, 0, run.stderr)
            built = tree / "overlays/usr/share/icons/Spaced-Cursors/cursors/pirate"
            self.assertTrue(built.is_file(), "build did not produce the pirate cursor")
            data = built.read_bytes()
            self.assertEqual(data[:4], b"Xcur")
            _header, _version, ntoc = struct.unpack_from("<III", data, 4)
            self.assertEqual(ntoc, 4)
            frames = {}
            for index in range(ntoc):
                chunk_type, nominal_size, position = struct.unpack_from("<III", data, 16 + index * 12)
                (header, image_type, subtype, version, width, height,
                 xhot, yhot, delay) = struct.unpack_from("<IIIIIIIII", data, position)
                self.assertEqual(chunk_type, 0xfffd0002)
                self.assertEqual(image_type, chunk_type)
                self.assertEqual(subtype, nominal_size)
                self.assertEqual(version, 1)
                frames[nominal_size] = (width, height, xhot, yhot)
            self.assertEqual(frames, {
                24: (24, 24, 12, 12),
                32: (32, 32, 16, 16),
                48: (48, 48, 24, 24),
                64: (64, 64, 32, 32),
            })


if __name__ == "__main__":
    unittest.main()
