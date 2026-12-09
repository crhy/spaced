"""Offline guards for the never-tested machine-state readers of
scripts/pdf-capability-matrix.py (issue #304).

The two existing tests (test_pdf_capability_matrix.py,
test_pdf_capability_matrix_parser_guard.py) cover the table parser, the
reviewed-table loader, the token helpers and the CLI. A word-boundary grep
over tests/ shows zero references for the eight helpers that read machine
and repository state: ``read_policy``, ``read_status``, ``read_desktop``,
``find_desktop``, ``read_repo``, ``shipped_line``, ``artifact_line`` and
``axis_sources``. These cases import the module by path (the file name has
hyphens) and pin each reader against tempdir fixtures.

Everything runs offline: no apt-cache or dpkg subprocess is ever reached,
because ``read_policy`` is only driven in fixture mode (a ``policy_dir``
containing ``<package>.policy`` files bypasses subprocess entirely), and
``read_repo`` points at a miniature repository root written to a tempdir.
"""

import importlib.util
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/pdf-capability-matrix.py"


def load_module():
    """Import the hyphen-named script as a module without running main()."""
    spec = importlib.util.spec_from_file_location("pdf_capability_matrix", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


MODULE = load_module()


INSTALLED_POLICY = (
    "atril:\n"
    "  Installed: 1:3.0.0-1\n"
    "  Candidate: 1:3.0.0-1\n"
    "  Version table:\n"
    " *** 1:3.0.0-1 500\n"
    "      500 https://example.org/debian stable/main amd64 Packages\n"
)

CANDIDATE_POLICY = (
    "atril:\n"
    "  Installed: (none)\n"
    "  Candidate: 1:3.0.0-1\n"
    "  Version table:\n"
    "     1:3.0.0-1 500\n"
    "      500 https://example.org/debian stable/main amd64 Packages\n"
)


class ReadPolicyCases(unittest.TestCase):
    """read_policy in FIXTURE mode only: the policy_dir branch never calls apt-cache."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.policy_dir = Path(tmp.name)

    def fixture(self, package, text=None):
        path = self.policy_dir / f"{package}.policy"
        if text is not None:
            path.write_text(text, encoding="utf-8")
        return path

    def read(self, package):
        return MODULE.read_policy(package, self.policy_dir)

    def test_installed_fixture_state_version_origin_and_label(self):
        fixture = self.fixture("atril", INSTALLED_POLICY)
        label = f"apt-cache policy atril ({fixture})"
        self.assertEqual(
            self.read("atril"),
            {
                "state": "INSTALLED",
                "version": "1:3.0.0-1",
                "origin": "https://example.org/debian",
                "label": label,
                "source": f"{label}: Installed: 1:3.0.0-1",
            },
        )

    def test_candidate_when_nothing_is_installed(self):
        fixture = self.fixture("atril", CANDIDATE_POLICY)
        label = f"apt-cache policy atril ({fixture})"
        self.assertEqual(
            self.read("atril"),
            {
                "state": "CANDIDATE",
                "version": "1:3.0.0-1",
                "origin": "https://example.org/debian",
                "label": label,
                "source": f"{label}: Candidate: 1:3.0.0-1",
            },
        )

    def test_not_packaged_when_candidate_is_none(self):
        fixture = self.fixture("atril", "atril:\n  Installed: (none)\n  Candidate: (none)\n")
        label = f"apt-cache policy atril ({fixture})"
        self.assertEqual(
            self.read("atril"),
            {
                "state": "NOT-PACKAGED",
                "version": "",
                "origin": "",
                "label": label,
                "source": f"{label}: Candidate: (none)",
            },
        )

    def test_not_packaged_without_a_candidate_line(self):
        fixture = self.fixture("atril", "atril:\n  Installed: (none)\n  Version table:\n")
        label = f"apt-cache policy atril ({fixture})"
        got = self.read("atril")
        self.assertEqual(got["state"], "NOT-PACKAGED")
        self.assertEqual(got["source"], f"{label}: no Candidate: line")

    def test_unknown_without_a_policy_fixture(self):
        fixture = self.policy_dir / "atril.policy"
        got = self.read("atril")
        self.assertEqual(got["state"], "UNKNOWN")
        self.assertEqual((got["version"], got["origin"]), ("", ""))
        self.assertEqual(got["label"], f"apt-cache policy atril ({fixture})")
        self.assertIn("no policy fixture", got["source"])
        self.assertEqual(got["source"], f"{fixture}: no policy fixture")


class ReadStatusCases(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def read(self, text=None):
        path = self.dir / "status"
        if text is not None:
            path.write_text(text, encoding="utf-8")
        return MODULE.read_status(path)

    def test_stanzas_become_field_dicts(self):
        stanzas = self.read(
            "Package: atril\n"
            "Version: 1:3.0.0-1\n"
            "Depends: libc6 (>= 2.34), libgtk-3-0\n"
            "\n"
            "Package: caja\n"
            "Version: 1.26.0-2\n"
        )
        self.assertEqual(set(stanzas), {"atril", "caja"})
        self.assertEqual(stanzas["atril"]["Version"], "1:3.0.0-1")
        self.assertEqual(stanzas["atril"]["Depends"], "libc6 (>= 2.34), libgtk-3-0")
        self.assertEqual(stanzas["caja"], {"Version": "1.26.0-2"})

    def test_continuation_lines_are_skipped_not_appended(self):
        stanzas = self.read(
            "Package: atril\n"
            "Description: document viewer\n"
            "  continuation line of the description\n"
            "Version: 1:3.0.0-1\n"
        )
        self.assertEqual(
            stanzas["atril"],
            {"Description": "document viewer", "Version": "1:3.0.0-1"},
        )

    def test_lines_without_a_colon_never_open_a_field(self):
        stanzas = self.read("Package: atril\nVersion: 1:3.0.0-1\nsome prose\n")
        self.assertEqual(stanzas["atril"], {"Version": "1:3.0.0-1"})

    def test_missing_status_file_is_empty(self):
        self.assertEqual(self.read(None), {})


class ReadDesktopCases(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def read(self, text=None):
        path = self.dir / "atril.desktop"
        if text is not None:
            path.write_text(text, encoding="utf-8")
        return MODULE.read_desktop(path)

    def test_section_and_localised_keys_are_skipped(self):
        entries = self.read(
            "[Desktop Entry]\n"
            "Name=Document Viewer\n"
            "Name[es]=Visor de documentos\n"
            "# a comment\n"
        )
        self.assertEqual(entries, {"Name": ["Document Viewer"]})

    def test_splits_on_the_first_equals_only(self):
        entries = self.read("Exec=atril %U\nX-Spacing=width=30\n")
        self.assertEqual(entries, {"Exec": ["atril %U"], "X-Spacing": ["width=30"]})

    def test_repeated_keys_append_their_values_in_order(self):
        entries = self.read("Keywords=Text;Viewer;\nKeywords=PDF;\n")
        self.assertEqual(entries, {"Keywords": ["Text;Viewer;", "PDF;"]})

    def test_missing_desktop_file_is_empty(self):
        self.assertEqual(self.read(None), {})


class FindDesktopCases(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def desktop(self, name, text):
        (self.dir / name).write_text(text, encoding="utf-8")

    def test_exact_reviewed_file_wins_over_a_launching_fallback(self):
        self.desktop("atril.desktop", "Exec=atril %U\n")
        self.desktop("org.gnome.Evince.desktop", "Exec=evince %U\n")
        record = {"binary": "atril", "desktop": "atril.desktop"}
        self.assertEqual(MODULE.find_desktop(self.dir, record, True), self.dir / "atril.desktop")

    def test_installed_falls_back_to_the_exec_launching_file(self):
        self.desktop("org.gnome.Evince.desktop", "Exec=evince %U\n")
        record = {"binary": "evince", "desktop": "org.mate.Evince.desktop"}
        self.assertEqual(
            MODULE.find_desktop(self.dir, record, True),
            self.dir / "org.gnome.Evince.desktop",
        )

    def test_installed_falls_back_to_the_tryexec_launching_file(self):
        self.desktop("org.gnome.Evince.desktop", "TryExec=/usr/bin/evince\n")
        record = {"binary": "evince", "desktop": "org.mate.Evince.desktop"}
        self.assertEqual(
            MODULE.find_desktop(self.dir, record, True),
            self.dir / "org.gnome.Evince.desktop",
        )

    def test_installed_without_any_launching_file_keeps_the_reviewed_path(self):
        self.desktop("org.gnome.Evince.desktop", "Exec=evince %U\n")
        record = {"binary": "mupdf", "desktop": "mupdf.desktop"}
        path = MODULE.find_desktop(self.dir, record, True)
        self.assertEqual(path, self.dir / "mupdf.desktop")
        self.assertFalse(path.is_file())

    def test_not_installed_returns_the_missing_reviewed_path_unchanged(self):
        self.desktop("org.gnome.Evince.desktop", "Exec=evince %U\n")
        record = {"binary": "evince", "desktop": "org.mate.Evince.desktop"}
        path = MODULE.find_desktop(self.dir, record, False)
        self.assertEqual(path, self.dir / "org.mate.Evince.desktop")
        self.assertFalse(path.is_file())


class ReadRepoCases(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def make_repo(self):
        (self.root / "config").mkdir()
        (self.root / "overlays/usr/share/applications").mkdir(parents=True)
        (self.root / "config/packages.yaml").write_text(
            "desktop:\n  - caja\n  - caja-admin\n# comment\nnot-a-list: text\n",
            encoding="utf-8",
        )
        (self.root / "overlays/usr/share/applications/mimeapps.list").write_text(
            "[Default Applications]\n"
            "application/pdf=atril.desktop\n"
            "x-scheme-handler/ftp=x.desktop\n",
            encoding="utf-8",
        )
        (self.root / "config/external-artifacts.conf").write_text(
            "# pinned\n"
            ': "${SPACED_WELCOME_REPOSITORY:=crhy/spacedwelcome}"\n',
            encoding="utf-8",
        )

    def test_packages_yaml_list_lines(self):
        self.make_repo()
        facts = MODULE.read_repo(self.root)
        self.assertEqual(facts["packages"], [("caja", "- caja"), ("caja-admin", "- caja-admin")])
        self.assertEqual(facts["packages_path"], Path("config/packages.yaml"))

    def test_mimeapps_pdf_lines_are_1_based(self):
        self.make_repo()
        facts = MODULE.read_repo(self.root)
        self.assertEqual(
            facts["pdf_lines"],
            [(Path("overlays/usr/share/applications/mimeapps.list"), 2, "application/pdf=atril.desktop")],
        )
        self.assertEqual(facts["mimeapps"], Path("overlays/usr/share/applications/mimeapps.list"))

    def test_artifact_text_and_display_paths(self):
        self.make_repo()
        facts = MODULE.read_repo(self.root)
        self.assertEqual(
            set(facts),
            {"artifact_text", "artifacts", "mimeapps", "packages", "packages_path", "pdf_lines"},
        )
        self.assertEqual(facts["artifacts"], Path("config/external-artifacts.conf"))
        self.assertEqual(
            facts["artifact_text"],
            ["# pinned", ': "${SPACED_WELCOME_REPOSITORY:=crhy/spacedwelcome}"'],
        )

    def test_a_repo_without_any_of_the_files_yields_empty_lists(self):
        facts = MODULE.read_repo(self.root)
        self.assertEqual(
            (facts["packages"], facts["pdf_lines"], facts["artifact_text"]), ([], [], [])
        )

    def test_shipped_line_names_the_matching_entry_and_none_otherwise(self):
        self.make_repo()
        facts = MODULE.read_repo(self.root)
        self.assertEqual(MODULE.shipped_line(facts, "caja"), "- caja")
        self.assertIsNone(MODULE.shipped_line(facts, "no-such-package"))

    def test_artifact_line_labels_the_file_number_and_line(self):
        self.make_repo()
        facts = MODULE.read_repo(self.root)
        self.assertEqual(
            MODULE.artifact_line(facts, "spacedwelcome"),
            'config/external-artifacts.conf:2: : "${SPACED_WELCOME_REPOSITORY:=crhy/spacedwelcome}"',
        )

    def test_artifact_line_none_for_an_unknown_name(self):
        self.make_repo()
        self.assertIsNone(MODULE.artifact_line(MODULE.read_repo(self.root), "no-such-artifact"))


class AxisSourcesPrintingCases(unittest.TestCase):
    """The printing axis needs a desktop action AND a pipeline, else no sources."""

    def setUp(self):
        self.record = {"binary": "atril", "desktop": "atril.desktop", "package": "atril"}
        self.desktop_path = Path("/fixtures/applications/atril.desktop")

    def facts(self, packages):
        return {
            "packages": packages,
            "packages_path": Path("config/packages.yaml"),
            "mimeapps": Path("overlays/usr/share/applications/mimeapps.list"),
            "pdf_lines": [],
            "artifacts": Path("config/external-artifacts.conf"),
            "artifact_text": [],
        }

    def sources(self, desktop, stanza, packages):
        return MODULE.axis_sources(
            self.record, "printing", self.desktop_path, desktop, stanza, self.facts(packages), {}
        )

    def test_both_action_and_pipeline_yield_both_sources(self):
        desktop = {"Exec": ["atril --display-print"]}
        stanza = {"Pre-Depends": "libc6", "Depends": "cups (>= 2.4)"}
        self.assertEqual(
            self.sources(desktop, stanza, []),
            [
                f"{self.desktop_path}:Exec=atril --display-print",
                "dpkg status atril: Depends contains cups",
            ],
        )

    def test_pipeline_falls_back_to_the_reviewed_packages_list(self):
        desktop = {"Exec": ["atril --display-print"]}
        stanza = {"Depends": "libc6 (>= 2.34)"}
        self.assertEqual(
            self.sources(desktop, stanza, [("ghostscript", "- ghostscript")]),
            [
                f"{self.desktop_path}:Exec=atril --display-print",
                "config/packages.yaml: - ghostscript",
            ],
        )

    def test_no_action_means_no_sources_even_with_a_pipeline(self):
        desktop = {"Name": ["printer"], "Exec": ["atril %U"]}
        stanza = {"Depends": "cups"}
        self.assertEqual(self.sources(desktop, stanza, []), [])

    def test_no_pipeline_means_no_sources_even_with_an_action(self):
        desktop = {"Exec": ["atril --display-print"]}
        stanza = {"Depends": "libc6 (>= 2.34)"}
        self.assertEqual(self.sources(desktop, stanza, [("atril", "- atril")]), [])


if __name__ == "__main__":
    unittest.main()
