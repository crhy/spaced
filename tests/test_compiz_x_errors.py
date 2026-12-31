"""Compiz dropped every X error unless it was built with DEBUG, so nothing in the log showed a request failing.

The patches are applied to the pinned upstream sources in test_compiz_embedded_windows.py; here the patched code is read back.
"""
import unittest

from test_compiz_embedded_windows import CORE, function, patched_file


class XErrors(unittest.TestCase):
    def test_the_handler_records_every_error(self):
        # The patch's hunk in errorHandler () has no function header, so the lines are matched as they stand.
        self.assertIn('    errors++;\n\n    recordXError (dpy, e);', patched_file(CORE, 'src/display.c'))

    def test_the_main_loop_writes_the_log(self):
        code = patched_file(CORE, 'src/display.c')
        self.assertIn('if (xErrorsToLog)\n\t    logXErrors (core.displays->display);', code)

    def test_each_kind_is_logged_at_powers_of_ten(self):
        log = function(patched_file(CORE, 'src/display.c'), 'logXErrors')
        self.assertIn('k->next = 10;', log)
        self.assertIn('while (k->next <= k->count)\n\t    k->next *= 10;', log)

    def test_the_handler_makes_no_x_requests(self):
        code = patched_file(CORE, 'src/display.c')
        record = function(code, 'recordXError')
        for call in ('XGetErrorText', 'XListExtensions', 'XQueryExtension', 'XSync', 'compLogMessage'):
            self.assertNotIn(call, record)


if __name__ == '__main__':
    unittest.main()
