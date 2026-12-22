"""Row a07-20: the xorg-server patch set tells the truth about what it ships.

patches/xorg-server/0001-revert-damage-abi-break.patch was applied by
nothing: the rebuild is based on Devuan's ABI-fixed 21.1.26-1devuan1 source,
which carries the DamageRec ABI restoration upstream (merge request 2355),
and scripts/check.sh forbids the build script from looping over local patches.
The stale patch also made xorg-server the only patch set without a README, so
the next maintainer could not tell what the directory is for.
"""
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
PATCH_DIR = ROOT / 'patches/xorg-server'


class XorgPatchSetTests(unittest.TestCase):
    def test_the_stale_revert_patch_is_gone(self):
        self.assertFalse((PATCH_DIR / '0001-revert-damage-abi-break.patch').exists())

    def test_the_patch_set_documents_itself(self):
        readme = PATCH_DIR / 'README.md'
        self.assertTrue(readme.exists(), 'patches/xorg-server has no README')
        text = readme.read_text(encoding='utf-8')
        self.assertIn('21.1.26-1devuan1', text)
        self.assertIn('sources.sha256', text)
        self.assertIn('build-xorg-server.sh', text)

    def test_the_pinned_source_set_is_unchanged(self):
        hashes = (PATCH_DIR / 'sources.sha256').read_text(encoding='utf-8')
        self.assertIn('21.1.26-1devuan1', hashes)
        self.assertNotIn('21.1.25-1devuan1', hashes)
        self.assertEqual(len(hashes.split()), 6)


if __name__ == '__main__':
    unittest.main()