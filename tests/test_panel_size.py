"""Exercise the panel sizing CLI without touching the desktop."""
import contextlib
import io
import runpy
import subprocess
import unittest
from pathlib import Path
from unittest import mock

SCRIPT = Path(__file__).resolve().parents[1] / 'overlays/usr/local/bin/spaced-panel-arrange'


class PanelSizeTests(unittest.TestCase):
    def setUp(self):
        self.main = runpy.run_path(str(SCRIPT))['main']
        self.enterContext(mock.patch('signal.signal'))
        self.enterContext(mock.patch('spaced_panel_recovery.panel_lock'))
        self.run_command = self.enterContext(mock.patch('subprocess.run'))
        self.enterContext(contextlib.redirect_stderr(io.StringIO()))

    def test_only_resize_first_active_panel(self):
        for flag, value in [('--shrink-to-content', 'false'), ('--expand', 'true')]:
            self.run_command.reset_mock()
            self.run_command.return_value.stdout = "['top', 'bottom']"
            self.assertEqual(self.main([str(SCRIPT), flag]), 0)
            self.assertEqual(self.run_command.call_count, 2)
            self.run_command.assert_called_with([
                'gsettings', 'set', 'org.mate.panel.toplevel:/org/mate/panel/toplevels/top/',
                'expand', value], check=True)

    def test_no_panel_or_locked_setting_returns_failure(self):
        self.run_command.return_value.stdout = '@as []'
        self.assertEqual(self.main([str(SCRIPT), '--expand']), 1)
        self.assertEqual(self.run_command.call_count, 1)
        self.run_command.side_effect = [mock.Mock(stdout="['top']"),
                                        subprocess.CalledProcessError(1, 'gsettings')]
        self.assertEqual(self.main([str(SCRIPT), '--expand']), 1)
