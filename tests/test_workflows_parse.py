"""Every GitHub workflow is readable YAML with a trigger and jobs: a broken one just never runs."""
import unittest
from pathlib import Path

import yaml

WORKFLOWS = Path(__file__).resolve().parents[1] / ".github/workflows"


class WorkflowTests(unittest.TestCase):
    def test_each_workflow_parses(self):
        files = sorted(WORKFLOWS.glob("*.y*ml"))
        self.assertTrue(files)
        for path in files:
            with self.subTest(path.name):
                data = yaml.safe_load(path.read_text())
                self.assertTrue(data.get("jobs"))
                self.assertTrue(data.get("on") or data.get(True))


if __name__ == "__main__":
    unittest.main()
