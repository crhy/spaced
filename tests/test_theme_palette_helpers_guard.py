import importlib.machinery
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
HELPER = ROOT / "overlays" / "usr/local/bin" / "spaced-theme-palette"

# The script has no .py suffix, so spec_from_file_location gives a None loader;
# SourceFileLoader loads it directly. dont_write_bytecode keeps the overlay
# directory free of __pycache__ pollution.
sys.dont_write_bytecode = True
stp = importlib.machinery.SourceFileLoader("stp", str(HELPER)).load_module()

DEFS_CSS = (
    "@define-color theme_bg_color #334455;\n"
    "@define-color theme_fg_color white;\n"
    "@define-color link @theme_bg_color;\n"
    "@define-color dead @nothing;\n"
)


def write_defs(test):
    directory = tempfile.TemporaryDirectory()
    test.addCleanup(directory.cleanup)
    css = Path(directory.name) / "gtk.css"
    css.write_text(DEFS_CSS, encoding="utf-8")
    return css


def make_defs(test):
    return stp.read_definitions(write_defs(test))


class NormalizeColorTests(unittest.TestCase):
    def test_canonical_forms(self):
        self.assertEqual("#abcdef", stp.normalize_color(" #AbCdEf "))
        self.assertEqual("#ffffff", stp.normalize_color("#FFF"))
        self.assertEqual("#123456", stp.normalize_color("#12345678"))

    def test_non_hex_tokens_are_none(self):
        self.assertIsNone(stp.normalize_color("red"))
        self.assertIsNone(stp.normalize_color("@theme_bg_color"))
        self.assertIsNone(stp.normalize_color(""))


class ReadDefinitionsTests(unittest.TestCase):
    def test_raw_values_are_stored_unnormalized(self):
        self.assertEqual(
            {"theme_bg_color": "#334455", "theme_fg_color": "white",
             "link": "@theme_bg_color", "dead": "@nothing"},
            stp.read_definitions(write_defs(self)))

    def test_missing_file_is_none(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.assertIsNone(
            stp.read_definitions(Path(directory.name) / "absent.css"))

    def test_a_str_path_raises_instead_of_reading(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        css = Path(directory.name) / "gtk.css"
        css.write_text(DEFS_CSS, encoding="utf-8")
        with self.assertRaises(AttributeError):
            stp.read_definitions(str(css))


class ResolveColorTests(unittest.TestCase):
    def test_resolves_direct_hex(self):
        self.assertEqual("#334455", stp.resolve_color(make_defs(self), "theme_bg_color"))

    def test_missing_name_is_none(self):
        self.assertIsNone(stp.resolve_color(make_defs(self), "missing"))

    def test_non_hex_values_normalize_to_none(self):
        # 'white' is stored raw by read_definitions, so it resolves to None.
        self.assertIsNone(stp.resolve_color(make_defs(self), "theme_fg_color"))

    def test_one_level_of_at_reference_is_followed(self):
        self.assertEqual("#334455", stp.resolve_color(make_defs(self), "link"))

    def test_dangling_at_reference_is_none(self):
        self.assertIsNone(stp.resolve_color(make_defs(self), "dead"))


class MixTests(unittest.TestCase):
    def test_blend_ratios(self):
        self.assertEqual("#808080", stp.mix("#000000", "#FFFFFF", 0.5))
        self.assertEqual("#404040", stp.mix("#000000", "#FFFFFF", 0.25))
        self.assertEqual("#000000", stp.mix("#000000", "#FFFFFF", 0))
        self.assertEqual("#ffffff", stp.mix("#000000", "#FFFFFF", 1))

    def test_out_of_range_ratios_clamp(self):
        self.assertEqual("#000000", stp.mix("#000000", "#FFFFFF", -0.5))
        self.assertEqual("#ffffff", stp.mix("#000000", "#FFFFFF", 1.5))


class CatalogueEntryTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.themes_json = Path(directory.name) / "themes.json"
        self.themes_json.write_text(
            '{"themes": [{"id": "a", "gtk_theme": "ThemeA", "dark": true},'
            ' {"id": "b", "gtk_theme": "ThemeB", "dark": false}]}',
            encoding="utf-8")

    def test_matching_gtk_theme_returns_the_whole_entry(self):
        self.assertEqual({"id": "a", "gtk_theme": "ThemeA", "dark": True},
                         stp.catalogue_entry("ThemeA", self.themes_json))

    def test_no_matching_gtk_theme_is_none(self):
        self.assertIsNone(stp.catalogue_entry("ThemeC", self.themes_json))

    def test_missing_file_bad_json_and_missing_key_are_none(self):
        self.assertIsNone(stp.catalogue_entry(
            "ThemeA", self.themes_json.parent / "absent.json"))
        bad = self.themes_json.parent / "bad.json"
        bad.write_text("not json", encoding="utf-8")
        self.assertIsNone(stp.catalogue_entry("ThemeA", bad))
        nokey = self.themes_json.parent / "nokey.json"
        nokey.write_text('{"palette": []}', encoding="utf-8")
        self.assertIsNone(stp.catalogue_entry("ThemeA", nokey))


class RenderCssTests(unittest.TestCase):
    def test_header_colors_in_dict_order_with_one_trailing_newline(self):
        self.assertEqual(
            "/* spaced-theme: Probe dark=1 */\n"
            "@define-color a #111111;\n"
            "@define-color b #222222;\n",
            stp.render_css("Probe", {"a": "#111111", "b": "#222222"}, True))

    def test_light_flag_renders_dark_zero(self):
        self.assertEqual(
            "/* spaced-theme: Probe dark=0 */\n@define-color a #111111;\n",
            stp.render_css("Probe", {"a": "#111111"}, False))


class SyncRustdeskThemeTests(unittest.TestCase):
    """sync_rustdesk_theme writes only under temp config_home/home roots."""

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.config_home = Path(directory.name) / "config"
        self.home = Path(directory.name) / "home"
        self.native = self.config_home / "RustDesk" / "RustDesk_local.toml"
        self.native.parent.mkdir(parents=True)
        self.native.write_text(
            'remote_id = "123"\n\n[options]\nfoo = "bar"\n'
            'theme = "light"\n\n[ui_flutter]\n', encoding="utf-8")
        self.flatpak = (self.home / ".var/app/com.rustdesk.RustDesk/config/RustDesk"
                        "/RustDesk_local.toml")
        self.flatpak.parent.mkdir(parents=True)

    def test_dark_writes_both_profiles_and_keeps_unrelated_keys(self):
        stp.sync_rustdesk_theme(self.config_home, self.home, True)
        self.assertEqual(
            'remote_id = "123"\n\n[options]\nfoo = "bar"\n'
            'theme = "dark"\n\n[ui_flutter]\n',
            self.native.read_text(encoding="utf-8"))
        self.assertEqual('[options]\ntheme = "dark"\n',
                         self.flatpak.read_text(encoding="utf-8"))

    def test_second_call_is_idempotent(self):
        stp.sync_rustdesk_theme(self.config_home, self.home, True)
        native_once = self.native.read_text(encoding="utf-8")
        flatpak_once = self.flatpak.read_text(encoding="utf-8")
        stp.sync_rustdesk_theme(self.config_home, self.home, True)
        self.assertEqual(native_once, self.native.read_text(encoding="utf-8"))
        self.assertEqual(flatpak_once, self.flatpak.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()