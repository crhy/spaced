"""Issue #696: a theme change during a cube turn locked the keyboard and the mouse.

scripts/tests/compiz-grab-lock.sh shows the behaviour with a built Compiz; this keeps the patch in the build.
"""
import unittest

from test_compiz_embedded_windows import CORE, function, patched_file


class GrabLock(unittest.TestCase):
    def test_the_plugins_are_not_reloaded_while_the_input_is_held(self):
        code = patched_file(CORE, 'src/display.c')
        self.assertIn('if (d->dirtyPluginList && !displayGrabbed (d))', code)
        held = function(code, 'displayGrabbed')
        self.assertRegex(held, r'for \(s = d->screens; s; s = s->next\)\s+if \(s->maxGrab\)\s+return TRUE;')


if __name__ == '__main__':
    unittest.main()
