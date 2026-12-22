"""Website Content-Security-Policy checks for roadmap row W07.

No Content-Security-Policy was set for any path, so an injected or third-party
script in a published page would run with the site's full origin rights. The
_headers file now sets a strict policy under /* (default-src 'self', img-src
'self' data:, style-src 'self', script-src 'self', frame-ancestors 'none',
base-uri 'self', form-action 'self'), and the published pages stay clean under
it: external scripts only, no inline styles, no inline event handlers, no
<style> blocks and no third-party asset hosts, so the strict policy costs
nothing. scripts/build-site.sh copies _headers into dist/ unchanged.

sysvinit-only project: nothing systemd here.
"""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "website"
PAGES = ("index.html", "themes.html", "help.html")

REQUIRED_DIRECTIVES = (
    "default-src 'self'",
    "img-src 'self' data:",
    "style-src 'self'",
    "script-src 'self'",
    "frame-ancestors 'none'",
    "base-uri 'self'",
    "form-action 'self'",
)


def header_block(path):
    """The headers of one /*-style block of a Cloudflare _headers file."""
    blocks = {}
    current = None
    for line in (SITE / "_headers").read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if not line.startswith(" "):
            current = line.strip()
            blocks[current] = []
        elif current is not None:
            blocks[current].append(line.strip())
    return blocks


class WebsiteCspTests(unittest.TestCase):
    def test_headers_set_a_strict_csp_under_root(self):
        root_headers = header_block("/*").get("/*", [])
        csp = [line for line in root_headers
               if line.startswith("Content-Security-Policy:")]
        self.assertEqual(len(csp), 1,
                         "website/_headers must set exactly one CSP under /*")
        policy = csp[0].split(":", 1)[1].strip()
        directives = [part.strip() for part in policy.split(";")]
        for required in REQUIRED_DIRECTIVES:
            self.assertIn(required, directives,
                          f"the CSP is missing {required}")

    def test_published_pages_stay_clean_under_the_policy(self):
        for name in PAGES:
            text = (SITE / name).read_text(encoding="utf-8")
            with self.subTest(page=name):
                self.assertEqual(
                    re.findall(r"<script(?![^>]*\bsrc=)[^>]*>", text), [],
                    f"{name} has an inline script the policy would block")
                self.assertEqual(
                    re.findall(r"<style[\s>]", text, re.I), [],
                    f"{name} has a <style> block the policy would block")
                self.assertEqual(
                    re.findall(r"\bstyle\s*=\s*\"", text, re.I), [],
                    f"{name} has a style attribute the policy would block")
                self.assertEqual(
                    re.findall(r"\bon[a-z]+\s*=\s*\"", text, re.I), [],
                    f"{name} has an inline event handler the policy would block")
                # Every fetched subresource (img/script src, stylesheet link)
                # must come from the site itself; canonical/icon links and
                # plain <a href> navigation are not governed by the policy.
                subresources = re.findall(r"<img[^>]*\bsrc=\"([^\"]+)\"", text)
                subresources += re.findall(r"<script[^>]*\bsrc=\"([^\"]+)\"", text)
                subresources += re.findall(
                    r"<link[^>]*rel=\"stylesheet\"[^>]*\bhref=\"([^\"]+)\"", text)
                subresources += re.findall(
                    r"<link[^>]*\bhref=\"([^\"]+)\"[^>]*rel=\"stylesheet\"", text)
                self.assertTrue(subresources, f"{name} loads no subresource")
                for src in subresources:
                    self.assertFalse(
                        src.startswith(("http://", "https://", "//")),
                        f"{name} loads {src} from a third party")

    def test_scripts_fetch_only_the_site(self):
        # connect-src falls back to default-src 'self', so the site scripts
        # must not fetch a third-party URL.
        for js in ("script.js", "benchmarks.js"):
            text = (SITE / js).read_text(encoding="utf-8")
            with self.subTest(script=js):
                fetched = re.findall(r"fetch\(\s*['\"]([^'\"]+)", text)
                for url in fetched:
                    self.assertFalse(url.startswith(("http://", "https://", "//")),
                                     f"{js} fetches {url} from a third party")
        css = (SITE / "styles.css").read_text(encoding="utf-8")
        self.assertEqual(re.findall(r"url\(\s*['\"]?(https?:)?//[^)'\" ]+", css), [],
                         "styles.css loads art from a third party")


if __name__ == "__main__":
    unittest.main()