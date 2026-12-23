"""Issue #594: a panel applet whose D-Bus factory goes away mid-session must
come back. mate-panel asks the factory for its applet as soon as the factory
owns its bus name, but the factory unregisters its object before releasing the
name, so GetApplet can answer UnknownMethod and the applet stays gone until the
panel is restarted. The rebuilt mate-panel retries that call a bounded number of
times; this checks the patch, its pinned sources, the packaging wiring and the
CHANGELOG line that ship it."""
import pathlib
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PATCH = ROOT / "patches/mate-panel/0001-retry-applet-load-when-factory-goes-away.patch"
BUILD = ROOT / "scripts/iso/build-mate-panel.sh"
STAGE = ROOT / "scripts/iso/stage-mate-panel.sh"


ROOT_PATCH = pathlib.Path(__file__).resolve().parents[1] / "patches/mate-panel"


class MatePanelAppletRetryTests(unittest.TestCase):
    def test_retry_checks_the_error_domain(self):
        # G_IO_ERROR_CANCELLED and G_DBUS_ERROR_UNKNOWN_METHOD are both 19: comparing the number alone retried a
        # cancelled load and never finished it.
        added = [line for line in next(ROOT_PATCH.glob('0001-*.patch')).read_text().splitlines() if line.startswith('+')]
        self.assertFalse([line for line in added if 'error->code' in line])
        self.assertEqual(sum('g_error_matches (error, G_DBUS_ERROR,' in line for line in added), 4)

    def test_patch_hunk_line_counts_are_valid(self):
        """Catch a malformed patch before the privileged package build does."""
        hunk_header = re.compile(r"^@@ -(?:\d+)(?:,(\d+))? \+(?:\d+)(?:,(\d+))? @@")
        lines = PATCH.read_text(encoding="utf-8").splitlines()
        hunks = 0
        index = 0
        while index < len(lines):
            match = hunk_header.match(lines[index])
            if not match:
                index += 1
                continue
            hunks += 1
            expected_old = int(match.group(1) or 1)
            expected_new = int(match.group(2) or 1)
            actual_old = actual_new = 0
            index += 1
            while index < len(lines):
                line = lines[index]
                if line.startswith("@@ ") or line.startswith("--- "):
                    break
                if (actual_old, actual_new) == (expected_old, expected_new):
                    break
                self.assertTrue(
                    line.startswith((" ", "+", "-", "\\")),
                    f"malformed hunk line {index + 1}: {line!r}")
                if line.startswith((" ", "-")):
                    actual_old += 1
                if line.startswith((" ", "+")):
                    actual_new += 1
                index += 1
            self.assertEqual(
                (actual_old, actual_new), (expected_old, expected_new),
                f"incorrect line counts in the hunk ending near line {index + 1}")
        self.assertGreater(hunks, 0, "the patch contains no hunks")

    def test_sources_have_pinned_sha256_hashes(self):
        entries = (ROOT / "patches/mate-panel/sources.sha256").read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(entries), 3)
        for entry in entries:
            digest, filename = entry.split(maxsplit=1)
            self.assertRegex(digest, r"^[0-9a-f]{64}$")
            self.assertRegex(filename, r"^mate-panel_1\.27\.1(?:-6)?\.(?:dsc|orig\.tar\.xz|debian\.tar\.xz)$")

    def test_the_retry_is_bounded_and_growing(self):
        patch = PATCH.read_text(encoding="utf-8")
        self.assertIn("+static const guint applet_load_retry_delays_ms [] = { 200, 400, 800, 1600, 2000 };", patch)
        self.assertIn("#define APPLET_LOAD_MAX_RETRIES G_N_ELEMENTS (applet_load_retry_delays_ms)", patch)
        self.assertIn("container->priv->retry_count < APPLET_LOAD_MAX_RETRIES", patch)
        self.assertIn("g_timeout_add (delay, retry_get_applet_cb, container->priv->retry)", patch)

    def test_every_factory_gone_error_is_retried(self):
        patch = PATCH.read_text(encoding="utf-8")
        for code in ("G_DBUS_ERROR_UNKNOWN_METHOD", "G_DBUS_ERROR_UNKNOWN_OBJECT",
                     "G_DBUS_ERROR_NO_REPLY", "G_DBUS_ERROR_SERVICE_UNKNOWN"):
            self.assertIn(code, patch)
        # Only those four are retried; anything else keeps today's behaviour.
        self.assertIn("applet_load_error_is_retryable (error)", patch)

    def test_a_retry_holds_its_own_references_and_cleans_up(self):
        patch = PATCH.read_text(encoding="utf-8")
        self.assertIn("retry->task = g_object_ref (task);", patch)
        self.assertIn("retry->container = g_object_ref (container);", patch)
        self.assertIn("retry->connection = g_object_ref (connection);", patch)
        self.assertIn("applet_load_retry_free (container);", patch)
        # The container is acquired on every path, so every path must release it.
        self.assertEqual(patch.count("g_object_unref (container);"),
                         patch.count("g_async_result_get_source_object"))

    def test_a_cancelled_load_stays_cancelled(self):
        patch = PATCH.read_text(encoding="utf-8")
        self.assertIn("g_cancellable_is_cancelled (data->cancellable)", patch)
        self.assertIn("data->cancellable,", patch)

    def test_the_name_watcher_does_not_start_a_second_load(self):
        patch = PATCH.read_text(encoding="utf-8")
        self.assertIn("if (container->priv->retry_in_flight)\n+\t\treturn;", patch)

    def test_the_shared_parameters_variant_is_owned_once(self):
        """The retry re-sends data->parameters, so it must not be a floating variant."""
        patch = PATCH.read_text(encoding="utf-8")
        self.assertIn("+\tdata->parameters = g_variant_ref_sink (g_variant_new (\"(si*)\", applet_id, screen_number, props));", patch)
        self.assertIn("+\tg_variant_unref (data->parameters);", patch)

    def test_build_and_stage_carry_the_same_version(self):
        build = BUILD.read_text(encoding="utf-8")
        stage = STAGE.read_text(encoding="utf-8")
        self.assertIn("VERSION=1.27.1-6+spaced12.26.4.1", build)
        self.assertIn("VERSION=1.27.1-6+spaced12.26.4.1", stage)
        for package in ("mate-panel", "mate-panel-common",
                        "libmate-panel-applet-4-1", "gir1.2-matepanelapplet-4.0"):
            self.assertIn(package, stage)

    def test_the_rebuild_is_wired_into_every_shipping_list(self):
        for script, needle in (("scripts/iso/build-marco-chroot.sh", "build-mate-panel.sh"),
                               ("scripts/iso/build-local-packages.sh", "stage-mate-panel.sh"),
                               ("scripts/build-apt-repo.sh", "mate_panel_artifacts"),
                               ("Makefile", "stage-mate-panel.sh --check")):
            self.assertIn(needle, (ROOT / script).read_text(encoding="utf-8"),
                          f"{script} does not build, stage or publish rebuilt mate-panel")

    def test_every_pinned_source_line_ends_with_a_newline(self):
        # "while read" drops an unterminated last line: the build then missed one of the three source files.
        for pinned in (ROOT / "patches").glob("*/sources.sha256"):
            self.assertTrue(pinned.read_text(encoding="utf-8").endswith("\n"), str(pinned))

    def test_an_applet_that_lost_its_width_is_resized_again(self):
        # 2026-12-23: Menu, window list and Show Desktop were one pixel wide in the X server, 73 and 28 for the panel.
        patch = next(ROOT_PATCH.glob("0002-*.patch")).read_text(encoding="utf-8")
        check = patch.split("+panel_applet_container_check_plug_size (MatePanelAppletContainer *container)\n", 1)[1].split("\n+}\n", 1)[0]
        # The real size comes from the X server, and the window that GTK may have destroyed is looked up each time.
        self.assertIn("gdk_window_get_geometry (plug_window, NULL, NULL, &width, &height);", check)
        self.assertIn("gtk_bin_get_child (GTK_BIN (container))", check)
        self.assertIn("gdk_window_move_resize (plug_window, 0, 0, allocation.width, allocation.height);", check)
        self.assertNotIn("+\tsocket = GTK_SOCKET (container->priv->socket)", patch)
        for timer in ("size_check_soon", "size_check_regular"):
            self.assertIn(f"+\t\tg_source_remove (container->priv->{timer});", patch)

    def test_changelog_names_the_user_visible_fix(self):
        changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
        unreleased = changelog.split("## 12.26.4 - ", 1)[1].split("\n## ", 1)[0]
        self.assertIn("#594", unreleased)
        self.assertIn("applet", unreleased.lower())


if __name__ == "__main__":
    unittest.main()