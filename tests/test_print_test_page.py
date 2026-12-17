"""rhY's Letter and A4 printer test pages and how one is chosen (issue #441),
the live USB session's boot-time hook (issue #455), and the CUPS banner that
prints them without stamping a text block over the design (issue #495)."""
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OVERLAY = ROOT / "overlays"
PAGES = OVERLAY / "usr/share/spaced-linux/print-test"
SELECT = OVERLAY / "usr/lib/spaced-linux/spaced-testpage-select"


class PagesTests(unittest.TestCase):
    def test_both_paper_sizes_ship(self):
        for name, size in (("letter", "612 x 792"), ("a4", "595.276 x 841.89")):
            page = PAGES / f"spaced-testpage-{name}.pdf"
            with self.subTest(page=name):
                self.assertTrue(page.read_bytes().startswith(b"%PDF"))
                if shutil.which("pdfinfo"):
                    info = subprocess.run(["pdfinfo", str(page)], capture_output=True,
                                          text=True, check=True).stdout
                    self.assertIn("Pages:           1", info)
                    self.assertIn(size, info)

    def test_cups_page_is_a_link_the_selector_sets(self):
        link = OVERLAY / "usr/share/cups/data/default-testpage.pdf"
        self.assertTrue(link.is_symlink())
        self.assertEqual("/var/lib/spaced-linux/default-testpage.pdf", os.readlink(link))

    def test_sources_are_kept_for_editing(self):
        for name in ("Spaced_Print_Test_Weathered_Letter.svg", "Spaced_Print_Test_Weathered_A4.svg",
                     "Spaced_Medallion_Weathered.png"):
            self.assertTrue((ROOT / "branding/print-test" / name).is_file(), name)

    def test_postinst_installer_and_package_run_or_ship_it(self):
        postinst = (ROOT / "packages/spaced-mate-default-settings/DEBIAN/postinst").read_text()
        self.assertIn("/usr/lib/spaced-linux/spaced-testpage-select", postinst)
        installer = (OVERLAY / "etc/calamares/modules/shellprocess@spaced-postinstall.conf").read_text()
        self.assertIn("spaced-testpage-select", installer)
        packaging = (ROOT / "scripts/iso/build-local-packages.sh").read_text()
        self.assertIn("usr/share/spaced-linux/print-test", packaging)


class SelectTests(unittest.TestCase):
    def select(self, papersize=None, locale_file=None):
        root = Path(tempfile.mkdtemp())
        (root / "etc/default").mkdir(parents=True)
        if papersize is not None:
            (root / "etc/papersize").write_text(papersize)
        if locale_file is not None:
            (root / "etc/default/locale").write_text(locale_file)
        out = subprocess.run([str(SELECT), "--root", str(root)], capture_output=True,
                             text=True, check=True).stdout
        target = os.readlink(root / "var/lib/spaced-linux/default-testpage.pdf")
        return re.sub(r".*spaced-testpage-(\w+)\.pdf", r"\1", target), out

    def locale_height(self, locale):
        return subprocess.run(["locale", "height"], env=dict(os.environ, LC_ALL=locale),
                              capture_output=True, text=True).stdout.strip()

    def locale_is_generated(self, locale):
        names = subprocess.run(["locale", "-a"], capture_output=True, text=True).stdout.split()
        wanted = locale.lower().replace(".utf-8", ".utf8")
        return any(name.lower().replace(".utf-8", ".utf8") == wanted for name in names)

    def test_papersize_file_wins(self):
        self.assertEqual("letter", self.select("letter\n", 'LANG="de_DE.UTF-8"\n')[0])
        self.assertEqual("a4", self.select("a4\n", 'LANG="en_US.UTF-8"\n')[0])

    def test_default_is_a4(self):
        self.assertEqual("a4", self.select()[0])
        self.assertEqual("a4", self.select(locale_file='LANG="C.UTF-8"\n')[0])

    def test_us_locale_gives_letter_when_the_locale_exists(self):
        height = subprocess.run(["locale", "height"], env=dict(os.environ, LC_ALL="en_US.UTF-8"),
                                capture_output=True, text=True).stdout.strip()
        if height != "279":
            self.skipTest("en_US.UTF-8 is not generated on this machine")
        page, out = self.select(locale_file='LANG="en_GB.UTF-8"\nLC_PAPER="en_US.UTF-8"\n')
        self.assertEqual("letter", page)
        self.assertIn("spaced-testpage-letter.pdf", out)

    def test_ca_locale_gives_letter_when_the_locale_exists(self):
        if not self.locale_is_generated("en_CA.UTF-8"):
            self.skipTest("en_CA.UTF-8 is not generated on this machine")
        if self.locale_height("en_CA.UTF-8") != "279":
            self.skipTest("en_CA.UTF-8 does not report the Letter paper height")
        page, out = self.select(locale_file='LANG="en_CA.UTF-8"\n')
        self.assertEqual("letter", page)
        self.assertIn("spaced-testpage-letter.pdf", out)

    def test_de_locale_gives_a4_when_the_locale_exists(self):
        if not self.locale_is_generated("de_DE.UTF-8"):
            self.skipTest("de_DE.UTF-8 is not generated on this machine")
        page, out = self.select(locale_file='LANG="de_DE.UTF-8"\n')
        self.assertEqual("a4", page)
        self.assertIn("spaced-testpage-a4.pdf", out)

    def test_running_twice_keeps_one_link(self):
        root = Path(tempfile.mkdtemp())
        for _ in range(2):
            subprocess.run([str(SELECT), "--root", str(root)], check=True, capture_output=True)
        self.assertEqual(["default-testpage.pdf"], os.listdir(root / "var/lib/spaced-linux"))


class LiveHookTests(unittest.TestCase):
    HOOK = OVERLAY / "etc/init.d/spaced-testpage-live"

    def hook_text(self):
        self.assertTrue(self.HOOK.is_file(), "spaced-testpage-live is not shipped in overlays")
        return self.HOOK.read_text()

    def test_hook_runs_the_selector_on_the_live_system(self):
        code = "\n".join(line for line in self.hook_text().splitlines()
                         if not line.lstrip().startswith("#"))
        self.assertIn("/usr/lib/spaced-linux/spaced-testpage-select", code)
        self.assertNotIn("--root", code)
        self.assertIn("|| true", code)

    def test_hook_is_listed_for_shipping(self):
        packaging = (ROOT / "scripts/iso/build-local-packages.sh").read_text()
        self.assertIn("etc/init.d/spaced-testpage-live", packaging)

    def test_hook_is_enabled_at_image_build(self):
        services = (ROOT / "scripts/iso/configure.d/50-services-boot.sh").read_text()
        self.assertIn("update-rc.d spaced-testpage-live defaults", services)

    def test_hook_is_ordered_before_cups(self):
        self.assertRegex(self.hook_text(), r"X-Start-Before:\s+cups\b")


class BannerTests(unittest.TestCase):
    """Issue #495: the CUPS banner must print the Spaced page without
    stamping a printer/job text block over the design."""

    BANNER = OVERLAY / "usr/share/cups/data/testprint"

    def banner_text(self):
        self.assertTrue(self.BANNER.is_file(),
                        "the Spaced testprint banner is not shipped in overlays")
        return self.BANNER.read_text()

    def test_banner_is_template_only_without_a_show_line(self):
        lines = [line.strip() for line in self.banner_text().splitlines() if line.strip()]
        self.assertEqual("#PDF-BANNER", lines[0])
        self.assertIn("Template default-testpage.pdf", lines)
        for line in lines:
            self.assertFalse(line.lower().startswith("show"),
                             "a Show line stamps the printer/job text over the design (issue #495)")

    def test_banner_is_listed_for_shipping(self):
        packaging = (ROOT / "scripts/iso/build-local-packages.sh").read_text()
        self.assertIn("usr/share/cups/data/testprint", packaging)

    def test_package_diverts_and_undiverts_the_banner(self):
        preinst = (ROOT / "packages/spaced-mate-default-settings/DEBIAN/preinst").read_text()
        postrm = (ROOT / "packages/spaced-mate-default-settings/DEBIAN/postrm").read_text()
        for script, action in ((preinst, "--add"), (postrm, "--remove")):
            self.assertIn("--divert /usr/share/cups/data/testprint.distrib", script)
            self.assertIn("--rename", script)
            self.assertIn(action, script)


class BannerRenderTests(unittest.TestCase):
    """Issue #495: rendered through the real filter chain with a hermetic
    CUPS_DATADIR, the banner adds no text of its own - the Letter and A4
    pages contain exactly the template's text at the template's page size."""

    def render(self, template_name, media):
        cupsfilter = shutil.which("cupsfilter")
        if cupsfilter is None and os.access("/usr/sbin/cupsfilter", os.X_OK):
            cupsfilter = "/usr/sbin/cupsfilter"
        if cupsfilter is None or shutil.which("pdftotext") is None or shutil.which("pdfinfo") is None:
            self.skipTest("cupsfilter, pdftotext or pdfinfo is not installed")
        if not Path("/usr/share/cups").is_dir():
            self.skipTest("/usr/share/cups is not installed")
        template = PAGES / f"spaced-testpage-{template_name}.pdf"
        with tempfile.TemporaryDirectory(prefix="testprint-") as tmp:
            tmp = Path(tmp)
            data = tmp / "data"
            data.mkdir()
            shutil.copy2(BannerTests.BANNER, data / "testprint")
            shutil.copy2(template, data / "default-testpage.pdf")
            mirror = tmp / "cupsdatadir"
            mirror.mkdir()
            for entry in Path("/usr/share/cups").iterdir():
                if entry.name != "data":
                    os.symlink(entry, mirror / entry.name)
            os.symlink(data, mirror / "data")
            env = dict(os.environ, CUPS_DATADIR=str(mirror))
            run = subprocess.run([cupsfilter, "-m", "application/pdf",
                                  "-o", f"media={media}", str(data / "testprint")],
                                 capture_output=True, env=env)
            self.assertEqual(run.returncode, 0, run.stderr.decode(errors="replace"))
            out = tmp / "rendered.pdf"
            out.write_bytes(run.stdout)
            info = subprocess.run(["pdfinfo", str(out)], capture_output=True,
                                  text=True, check=True).stdout
            expected = subprocess.run(["pdftotext", str(template), "-"],
                                      capture_output=True, text=True, check=True).stdout
            rendered = subprocess.run(["pdftotext", str(out), "-"],
                                      capture_output=True, text=True, check=True).stdout
            size = "612 x 792" if template_name == "letter" else "595.276 x 841.89"
            self.assertIn(size, info)
            self.assertEqual(rendered, expected,
                             "the banner stamped text of its own over the Spaced page (issue #495)")

    def test_letter_render_contains_only_the_template(self):
        self.render("letter", "Letter")

    def test_a4_render_contains_only_the_template(self):
        self.render("a4", "A4")


if __name__ == "__main__":
    unittest.main()
