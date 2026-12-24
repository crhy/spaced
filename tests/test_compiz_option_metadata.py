"""Compiz searched a plugin's whole translated metadata file for every setting of every option at start-up.

The patches are applied to the pinned upstream sources in test_compiz_embedded_windows.py; here the patched code is read back.
"""
import unittest
from pathlib import Path

from test_compiz_embedded_windows import CORE, function, patched_file


class OptionMetadata(unittest.TestCase):
    def test_an_option_is_found_once_in_every_document(self):
        code = patched_file(CORE, 'src/metadata.c')
        init = function(code, 'initCurrentOption')
        self.assertIn('for (i = 0; i < metadata->nDoc; i++)', init)
        self.assertIn('currentOptionObj[i] = obj;', init)

    def test_settings_are_read_below_the_option(self):
        code = patched_file(CORE, 'src/metadata.c')
        self.assertIn('ctx->node = nodes->nodeTab[j];', function(code, 'initXPathFromCurrentOption'))
        self.assertIn('return initXPathFromCurrentOption (xPath, element);', function(code, 'initXPathFromMetadataPathElement'))

    def test_options_are_searched_with_the_descendant_axis(self):
        code = patched_file(CORE, 'src/metadata.c')
        self.assertNotIn('//option[@name=', code)
        self.assertEqual(code.count('/descendant::option[@name='), 6)


if __name__ == '__main__':
    unittest.main()
