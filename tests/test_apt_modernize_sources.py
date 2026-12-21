"""a01 row 8 / a08-11: a shipped APT configuration file set an option no apt reads.

`overlays/etc/apt/apt.conf.d/99no-modernize-warning` set
`APT::Get::ModernizeSources "false"`. The apt that ships with Spaced has an
`apt modernize-sources` command and prints "Some sources can be modernized.
Run 'apt modernize-sources' to do so.", but it has no configuration key of that
name, so the file suppressed nothing: dead weight on every installed system,
and a hint to the next maintainer that a suppression exists which does nothing.

The fix deletes the file. The option tests keep that honest by checking the
detection against one apt really does read, and by failing with an explanation
if apt ever grows the key, so the file can only come back with a real purpose.
"""
from pathlib import Path
import glob
import os
import unittest

ROOT = Path(__file__).resolve().parents[1]
DEAD_FILE = ROOT / "overlays/etc/apt/apt.conf.d/99no-modernize-warning"
DEAD_OPTION = "APT::Get::ModernizeSources"
CONTROL_OPTION = "APT::Get::Assume-Yes"


def apt_libraries():
    """The installed apt libraries, where every configuration key it reads lives."""
    patterns = ("/usr/lib/*/libapt-pkg.so*", "/usr/lib/*/libapt-private.so*")
    seen = {}
    for pattern in patterns:
        for path in glob.glob(pattern):
            seen[os.path.realpath(path)] = Path(path)
    return sorted(seen.values(), key=str)


def apt_reads(option):
    return any(option.encode() in path.read_bytes() for path in apt_libraries())


LIBRARIES = apt_libraries()


class DeadFileTests(unittest.TestCase):
    def test_the_file_that_suppressed_nothing_is_not_shipped(self):
        self.assertFalse(DEAD_FILE.exists(),
                         "99no-modernize-warning sets an option no apt reads")


@unittest.skipUnless(LIBRARIES, "requires the installed apt libraries")
class DeadOptionTests(unittest.TestCase):
    def test_the_detection_sees_an_option_apt_really_reads(self):
        self.assertTrue(apt_reads(CONTROL_OPTION),
                        "the check is vacuous: it does not find a known option")

    def test_the_option_the_deleted_file_set_is_one_no_apt_reads(self):
        self.assertFalse(
            apt_reads(DEAD_OPTION),
            "apt now reads " + DEAD_OPTION + "; the deleted "
            "99no-modernize-warning could be restored with a real purpose")


if __name__ == "__main__":
    unittest.main()