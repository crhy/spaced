"""Row a07-21: the monthly ISO workflow pins its actions to full commit SHAs.

The monthly build verifies its live-build toolchain by SHA-256, but ran
actions/checkout and actions/upload-artifact from moving major-version tags,
so a republished tag would silently change what the release build runs. Both
actions are now pinned to the full commit SHA of the version they used, with
the version in a comment, and scripts/check.sh enforces the pins.
"""
from pathlib import Path
import re
import unittest


ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / '.github/workflows/monthly-iso.yml'
CHECKOUT_SHA = '11d5960a326750d5838078e36cf38b85af677262'
UPLOAD_SHA = 'ea165f8d65b6e75b540449e92b4886f43607fa02'


class MonthlyWorkflowPinTests(unittest.TestCase):
    def setUp(self):
        self.text = WORKFLOW.read_text(encoding='utf-8')

    def test_both_actions_are_pinned_to_full_commit_shas(self):
        self.assertIn(f'actions/checkout@{CHECKOUT_SHA}', self.text)
        self.assertIn(f'actions/upload-artifact@{UPLOAD_SHA}', self.text)

    def test_no_action_runs_from_a_moving_tag(self):
        self.assertIsNone(re.search(r'uses: actions/\S+@v\d', self.text),
                          'the monthly workflow still runs a floating action tag')

    def test_the_pins_keep_their_version_comments(self):
        self.assertRegex(self.text, rf'actions/checkout@{CHECKOUT_SHA}[^\n]*v4\.4\.0')
        self.assertRegex(self.text, rf'actions/upload-artifact@{UPLOAD_SHA}[^\n]*v4\.6\.2')

    def test_the_checkout_brings_the_release_tags(self):
        # Issue #691: `make check` derives the previous release from the tags.
        self.assertRegex(self.text, rf'actions/checkout@{CHECKOUT_SHA}[^\n]*\n\s+with:\n\s+fetch-depth: 0\b')

    def test_the_gate_enforces_the_pins(self):
        gate = (ROOT / 'scripts/check.sh').read_text(encoding='utf-8')
        self.assertIn(CHECKOUT_SHA, gate)
        self.assertIn(UPLOAD_SHA, gate)


if __name__ == '__main__':
    unittest.main()