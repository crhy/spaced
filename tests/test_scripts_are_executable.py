"""Issue #705: stage-mate-media.sh was not executable, which stopped the release build."""
import os
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# A script at the place of a command: at the start of a line, after "if", "!", "&&", "||" or "$(".
DIRECT = re.compile(r'(?:^|\bif|!|&&|\|\||\$\()\s*"\$ROOT/(scripts/[\w./-]+)"', re.M)
MAKE = re.compile(r'\$\((?:HOST_RUN|ROOT_RUN)\)\s+(scripts/[\w./-]+)')


class ScriptsAreExecutable(unittest.TestCase):
    def test_every_script_that_is_run_directly(self):
        found = set(MAKE.findall((ROOT / 'Makefile').read_text(encoding='utf-8')))
        for script in (ROOT / 'scripts').rglob('*.sh'):
            found.update(DIRECT.findall(script.read_text(encoding='utf-8', errors='replace')))
        self.assertIn('scripts/iso/stage-mate-media.sh', found)
        self.assertGreater(len(found), 20)
        self.assertEqual([], sorted(name for name in found if not os.access(ROOT / name, os.X_OK)))


if __name__ == '__main__':
    unittest.main()
