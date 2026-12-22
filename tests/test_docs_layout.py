"""Documentation layout checks for roadmap row a11 row 28.

User documentation, developer guides and per-release records sat in one flat
docs/ folder beside the current guides, so the current release's status was
hard to find. The layout is now docs/user/ for user guides, docs/dev/ for
developer guides, and docs/releases/<line>/ for per-release records (the
existing docs/releases/10.26.6/ and friends extended with the dated files
that sat in docs/). docs/README.md stays the index. Every Markdown link
under docs/ must resolve from its new location.

sysvinit-only project: nothing systemd here.
"""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"

USER_GUIDES = (
    "HELP.md", "UPGRADE.md", "BOOTING.md", "NVIDIA-RECOVERY.md",
    "MIRRORS.md", "UPDATE-SHARING.md", "HIDPI.md", "MIGRATION.md",
)
DEV_GUIDES = (
    "ROADMAP.md", "DESIGN.md", "SUBSYSTEMS.md", "FIXES.md",
    "VM-BENCHMARKS.md", "MATE-theming.md", "THEME-POLISH.md", "THEME-COLORS.md",
    "matepanel.md", "COMPIZ.md", "XLIBRE-OPT-IN-TEST-IMAGE.md",
    "APPLICATION-DELIVERY.md", "P2P-REPOS.md", "VOXA-INTEGRATION.md",
    "VOXA-GREETER-CONTRACT.md", "PDF-VIEWER-CAPABILITY-TEST.md",
    "SESSION-REGRESSIONS.md", "DISPLAY-REGRESSIONS.md", "RELEASE-CHECKLIST.md",
    "VIDEO-INTRO-SCRIPT.md", "VIDEO-SPACED-VOXA-SCRIPT.md", "GPU-MANAGER.md",
    "NVIDIA-INSTALLER-README.txt", "old-mirror-fix.txt", "479-484-PANEL-TEST.md",
)
RELEASE_RECORDS = {
    "8.26": ("8.26-TRIAGE.md",),
    "9.26": ("9.26-ISSUE-STATUS.md", "9.26-TESTING.md", "9.26-DESKTOP-AUDIT.md"),
    "9.26.1": ("9.26.1-ISSUE-STATUS.md",),
    "9.26.2": ("9.26.2-ISSUE-STATUS.md",),
    "9.26.3": ("9.26.3-ISSUE-STATUS.md",),
    "10.26.1": ("10.26.1-IMAGE-SIZE.md", "10.26.1-ISSUE-STATUS.md"),
    "10.26.2": ("10.26.2-ISSUE-PLAN.md", "10.26.2-ISSUE-STATUS.md"),
    "10.26.3": ("10.26.3-ISSUE-STATUS.md", "10.26.3-TEST-PLAN.md"),
    "10.26.4": ("10.26.4-ISSUE-STATUS.md",),
    "10.26.5": ("10.26.5-ISSUE-STATUS.md",),
    "10.26.6": ("10.26.6-DISTROWATCH-EMAIL.md", "10.26.6-IMAGE-SIZE.md",
                "10.26.6-POST-RELEASE-AUDIT.md", "10.26.6-RELEASE-REVIEW.md"),
    "10.26.7": ("10.26.7-RELEASE-REVIEW.md",),
    "10.26.8": ("10.26.8-RELEASE-REVIEW.md",),
    "11.26": ("11.26-RELEASE-REVIEW.md",),
    "11.26.1": ("11.26.1-ISSUE-STATUS.md", "11.26.1-PAUSE-HANDOFF.md",
                "11.26.1-RELEASE-REVIEW.md"),
    "11.26.3": ("11.26.3-RELEASE-PLAN.md",),
    "12.26.2": ("BOOT-BENCHMARK.md", "FOOTPRINT.md"),
}

EXTERNAL = ("http://", "https://", "//", "mailto:", "bitcoin:", "tel:",
            "javascript:", "data:")


class DocsLayoutTests(unittest.TestCase):
    def test_user_guides_live_in_docs_user(self):
        for name in USER_GUIDES:
            with self.subTest(name=name):
                self.assertTrue((DOCS / "user" / name).is_file(),
                                f"docs/user/{name} is missing")

    def test_dev_guides_live_in_docs_dev(self):
        for name in DEV_GUIDES:
            with self.subTest(name=name):
                self.assertTrue((DOCS / "dev" / name).is_file(),
                                f"docs/dev/{name} is missing")

    def test_release_records_live_in_docs_releases_by_line(self):
        for line, names in RELEASE_RECORDS.items():
            for name in names:
                with self.subTest(name=name):
                    self.assertTrue((DOCS / "releases" / line / name).is_file(),
                                    f"docs/releases/{line}/{name} is missing")

    def test_no_dated_records_beside_the_guides(self):
        stray = sorted(p.name for p in DOCS.glob("*.md")
                       if p.name != "README.md")
        self.assertEqual(stray, [],
                         f"dated records still sit in flat docs/: {stray}")
        for leftover in DOCS.glob("*.txt"):
            self.fail(f"flat docs/ still holds {leftover.name}")

    def test_every_markdown_link_under_docs_resolves(self):
        problems = []
        for page in sorted(DOCS.rglob("*.md")):
            text = page.read_text(encoding="utf-8")
            for match in re.finditer(r"\]\(([^)]+)\)", text):
                target = match.group(1).strip()
                if not target or target.lower().startswith(EXTERNAL):
                    continue
                path = target.split("#")[0].strip()
                if not path:
                    continue
                resolved = (page.parent / path).resolve()
                if not resolved.exists():
                    problems.append(f"{page.relative_to(ROOT)}: {target}")
        self.assertEqual(problems, [],
                         "broken links after the docs move:\n" + "\n".join(problems))


if __name__ == "__main__":
    unittest.main()