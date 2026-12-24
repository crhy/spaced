"""The 40-login release step must test the newest packages of the candidate repository (#601)."""
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/tests/panel-logins.sh"


class NewestPackageTests(unittest.TestCase):
    def test_older_versions_beside_it_are_not_chosen(self):
        function = re.search(r"^newest_file\(\) \{.*?^\}", SCRIPT.read_text(), re.S | re.M).group(0)
        versions = ["0.8.18-9+spaced12.26.9", "0.8.18-9+spaced12.26.10", "0.8.18-9+spaced12.26"]
        index = "\n".join(
            f"Package: compiz-core\nVersion: 2:{v}\nFilename: pool/{v}.deb\n" for v in versions
        ) + "\nPackage: compiz\nVersion: 9\nFilename: pool/other.deb\n"
        with tempfile.NamedTemporaryFile("w", suffix="-Packages") as fh:
            fh.write(index)
            fh.flush()
            out = subprocess.run(
                ["bash", "-c", f'{function}\nnewest_file "$1" compiz-core', "-", fh.name],
                capture_output=True, text=True, check=True,
            ).stdout.strip()
        self.assertEqual(out, "pool/0.8.18-9+spaced12.26.10.deb")


if __name__ == "__main__":
    unittest.main()
