"""Offline guards for the never-tested pure helpers of
scripts/pdf-capability-matrix.py (issue #304).

``tests/test_pdf_capability_matrix.py`` drives the script through its CLI, so
none of the six helpers it never names (``parse_table``, ``load_config``,
``split_tokens``, ``token_matches``, ``format_rows``, ``row_text``) has a test
reference. These cases import the module by path (the file name has hyphens)
and pin the helpers directly: the hand-rolled table parser, the reviewed-table
problem list, the token splitters and matchers, and the fixed-width rendering.

Everything runs offline: the reviewed tables are written to a temporary
directory, so no package-manager state is touched.
"""

import importlib.util
import re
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
AXES = MODULE.AXES
PACKAGING_KEYS = MODULE.PACKAGING_KEYS
CLAIM_VALUES = MODULE.CLAIM_VALUES


def table(name="atril", default_app="atril", decision="pending",
          claims=None, drop=()):
    """The reviewed table with one complete record unless ``drop`` says so."""
    lines = []
    if default_app:
        lines.append(f"default_app: {default_app}")
    if decision:
        lines.append(f"decision: {decision}")
    lines.extend(["candidates:", f"  {name}:"])
    for key in PACKAGING_KEYS:
        if key in drop:
            continue
        # the same shape as config/pdf-viewers.yaml: desktop: <name>.desktop
        lines.append(
            f"    {key}: {name}.desktop" if key == "desktop" else f"    {key}: {name}"
        )
    for axis in AXES:
        if axis in drop:
            continue
        lines.append(f"    {axis}: {(claims or {}).get(axis, 'unknown')}")
    return "\n".join(lines) + "\n"


class ParseTableCases(unittest.TestCase):
    def test_nested_table_with_comments_and_blank_lines(self):
        text = "\n".join(
            [
                "# reviewed table",
                "default_app: atril",
                "",
                "decision: pending",
                "candidates:",
                "  atril:",
                "    # inner comment",
                "    binary: atril",
                "    printing: unknown",
                "",
                "  mupdf:",
                "    binary: mupdf",
            ]
        )
        self.assertEqual(
            MODULE.parse_table(text),
            {
                "default_app": "atril",
                "decision": "pending",
                "candidates": {
                    "atril": {"binary": "atril", "printing": "unknown"},
                    "mupdf": {"binary": "mupdf"},
                },
            },
        )

    def test_three_level_nesting_nests_by_indent_width(self):
        parsed = MODULE.parse_table("a:\n  b:\n    c: 1\n    d: 2\n  e: 3\nf: 4\n")
        self.assertEqual(parsed, {"a": {"b": {"c": "1", "d": "2"}, "e": "3"}, "f": "4"})

    def test_tab_indentation_is_rejected(self):
        with self.assertRaises(ValueError) as caught:
            MODULE.parse_table("candidates:\n\tatril:\n")
        self.assertIn("tab indentation", str(caught.exception))

    def test_line_without_colon_is_rejected(self):
        with self.assertRaises(ValueError) as caught:
            MODULE.parse_table("default_app atril\n")
        self.assertIn("table line is not 'key: value'", str(caught.exception))


class LoadConfigCases(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "pdf-viewers.yaml"

    def load(self, text):
        self.path.write_text(text, encoding="utf-8")
        return MODULE.load_config(self.path)

    def problem(self, problems, fragment):
        """Return the single problem naming this file and fragment."""
        matches = [p for p in problems if str(self.path) in p and fragment in p]
        self.assertEqual(len(matches), 1, f"{fragment!r} in {problems}")
        return matches[0]

    def test_valid_table_has_no_problems_and_defaulted_records(self):
        default_app, decision, records, problems = self.load(table())
        self.assertEqual((default_app, decision), ("atril", "pending"))
        self.assertEqual(problems, [])
        self.assertEqual(list(records), ["atril"])
        record = records["atril"]
        self.assertEqual(
            {key: record[key] for key in ("binary", "desktop", "package")},
            {"binary": "atril", "desktop": "atril.desktop", "package": "atril"},
        )
        self.assertEqual(record["axes"], {axis: "unknown" for axis in AXES})

    def test_record_values_are_kept_and_axes_all_present(self):
        text = table().replace("    binary: atril", "    binary: atril-bin")
        _, _, records, problems = self.load(text)
        self.assertEqual(problems, [])
        self.assertEqual(records["atril"]["binary"], "atril-bin")
        self.assertEqual(
            records["atril"]["desktop"],
            "atril.desktop",
            msg="the reviewed desktop entry is named, else <name>.desktop",
        )

    def test_defaults_fill_binary_desktop_and_package_from_the_name(self):
        default_app, _, records, problems = self.load(table(name="atril", drop=PACKAGING_KEYS))
        self.assertEqual(records["atril"]["binary"], "atril")
        self.assertEqual(records["atril"]["desktop"], "atril.desktop")
        self.assertEqual(records["atril"]["package"], "atril")
        self.problem(problems, "atril is missing binary, desktop, package")

    def test_missing_default_app(self):
        _, _, _, problems = self.load(table(default_app=""))
        self.problem(problems, "default_app is missing")
        self.assertEqual(len(problems), 1)

    def test_missing_decision(self):
        _, _, _, problems = self.load(table(decision=""))
        self.problem(problems, "decision is missing")
        self.assertEqual(len(problems), 1)

    def test_missing_candidates_block(self):
        _, _, records, problems = self.load("default_app: atril\ndecision: pending\n")
        self.problem(problems, "candidates block is missing or empty")
        self.assertEqual(records, {})

    def test_empty_candidates_block(self):
        _, _, records, problems = self.load("default_app: atril\ndecision: pending\ncandidates:\n")
        self.problem(problems, "candidates block is missing or empty")
        self.assertEqual(records, {})

    def test_candidate_that_is_not_a_record(self):
        text = "default_app: atril\ndecision: pending\ncandidates:\n  atril: atril\n"
        _, _, records, problems = self.load(text)
        self.problem(problems, "atril is not a record")
        self.assertEqual(records, {})

    def test_record_missing_a_packaging_key(self):
        _, _, records, problems = self.load(table(drop=("binary",)))
        self.problem(problems, "atril is missing binary")
        self.assertEqual(records["atril"]["binary"], "atril")

    def test_record_missing_an_axis(self):
        _, _, records, problems = self.load(table(drop=("forms",)))
        self.problem(problems, "atril is missing forms")
        self.problem(problems, "atril forms value None is not one of")
        self.assertIsNone(records["atril"]["axes"]["forms"])

    def test_axis_value_outside_claim_values(self):
        _, _, records, problems = self.load(table(claims={"printing": "maybe"}))
        problem = self.problem(problems, "atril printing value 'maybe' is not one of")
        self.assertIn(", ".join(CLAIM_VALUES), problem)
        self.assertEqual(records["atril"]["axes"]["printing"], "maybe")


class TokenCases(unittest.TestCase):
    def test_split_tokens_splits_on_separators_and_whitespace(self):
        self.assertEqual(
            MODULE.split_tokens("cups, lp0; foomatic-db|pdftotext  text-extract"),
            ["cups", "lp0", "foomatic-db", "pdftotext", "text-extract"],
        )

    def test_split_tokens_of_empty_value(self):
        self.assertEqual(MODULE.split_tokens(""), [])

    def test_token_matches_returns_the_matching_token(self):
        pattern = MODULE.TOKEN_PATTERNS["printing"]
        tokens = ["gstreamer", "Foo(bar)", "cups"]
        self.assertEqual(MODULE.token_matches(pattern, tokens), "cups")

    def test_token_matches_strips_the_parenthesised_part_and_lowers(self):
        pattern = re.compile(r"^(cups|lp[0-9]*)$")
        self.assertEqual(MODULE.token_matches(pattern, ["CUPS(i915)"]), "CUPS(i915)")

    def test_token_matches_without_a_match(self):
        pattern = MODULE.TOKEN_PATTERNS["encrypted-files"]
        self.assertIsNone(MODULE.token_matches(pattern, ["atril", "libgtk-3-0"]))
        self.assertIsNone(MODULE.token_matches(pattern, []))
        self.assertIsNone(MODULE.token_matches(pattern, ["(none)"]))


class RenderingCases(unittest.TestCase):
    def matrix(self):
        return {
            "packaging": [
                {
                    "candidate": "atril",
                    "state": "INSTALLED",
                    "version": "1.2.0",
                    "source": "apt-cache policy atril: Installed: 1.2.0",
                }
            ],
            "capability": [
                {
                    "candidate": "atril",
                    "axis": "printing",
                    "state": "EVIDENCE",
                    "sources": [
                        "dpkg status atril: Depends contains cups",
                        "atril.desktop:Exec=atril",
                    ],
                },
                {
                    "candidate": "atril",
                    "axis": "forms",
                    "state": "NO-EVIDENCE",
                    "sources": [],
                },
            ],
        }

    def test_format_rows_fixed_width_columns(self):
        self.assertEqual(
            MODULE.format_rows(self.matrix()),
            [
                "PACKAGING",
                "atril  INSTALLED       1.2.0               "
                "apt-cache policy atril: Installed: 1.2.0",
                "",
                "CAPABILITY",
                "atril  printing                    EVIDENCE      "
                "dpkg status atril: Depends contains cups; atril.desktop:Exec=atril",
                "atril  forms                       NO-EVIDENCE   -",
            ],
        )

    def test_row_text_joins_sources_with_semicolon(self):
        self.assertEqual(
            MODULE.row_text(self.matrix()["capability"][0]),
            "atril printing EVIDENCE dpkg status atril: Depends contains cups; "
            "atril.desktop:Exec=atril",
        )

    def test_row_text_prints_dash_without_sources(self):
        self.assertEqual(
            MODULE.row_text(self.matrix()["capability"][1]),
            "atril forms NO-EVIDENCE -",
        )


if __name__ == "__main__":
    unittest.main()
