"""Issue #495: the real "Print Test Page" button path.  tests/test_print_stall.py
proves the stall watcher's parsing, reporting and re-point; this drives Spaced's
override of system-config-printer's PrinterPropertiesDialog under Xvfb and clicks
the real button, proving the job is submitted, the result is reported, and the
watcher is started.  See tests/print_stall_button_probe.py for what is fake (the
CUPS connection) and what is real (the dialog, the button, the override)."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
PROBE = ROOT / 'tests' / 'print_stall_button_probe.py'
_PRINTERPROPERTIES_PATH = Path('/usr/share/system-config-printer/printerproperties.py')
SCP_PRINTERPROPERTIES = _PRINTERPROPERTIES_PATH if _PRINTERPROPERTIES_PATH.is_file() else None


@unittest.skipUnless(shutil.which('xvfb-run') and shutil.which('Xvfb'),
                     'requires Xvfb')
@unittest.skipUnless(SCP_PRINTERPROPERTIES is not None, 'requires the Debian system-config-printer modules')
class PrintStallButtonTests(unittest.TestCase):
    def test_button_path_submits_reports_and_watches(self):
        result = subprocess.run(
            ['xvfb-run', '-a', sys.executable, str(PROBE)],
            capture_output=True, text=True, timeout=300,
            env=dict(os.environ, NO_AT_BRIDGE='1'))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('PROBE_ALL_OK', result.stdout)
        self.assertGreaterEqual(result.stdout.count('PROBE ok '), 6,
                                'the probe checked too little')


if __name__ == '__main__':
    unittest.main()