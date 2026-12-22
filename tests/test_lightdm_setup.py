"""The LightDM greeter and session setup scripts run against stubbed X tools (a10-04).

LightDM runs both scripts as root around every greeter and session; before
this existed a regression (a dropped wake call, a wrong pkill pattern that
misses the AT-SPI helpers or matches too much) was only visible on an ISO.
"""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

SBIN = Path(__file__).resolve().parents[1] / 'overlays/usr/local/sbin'
GREETER = SBIN / 'spaced-lightdm-greeter-setup'
SESSION = SBIN / 'spaced-lightdm-session-setup'


class LightdmSetupTests(unittest.TestCase):
    def tool_sandbox(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        fakebin = root / 'bin'
        fakebin.mkdir()
        for tool, log in (('xset', 'xset-calls'), ('xrefresh', 'xrefresh-calls'), ('pkill', 'pkill-calls')):
            stub = fakebin / tool
            stub.write_text('#!/bin/sh\nprintf "%%s\\n" "$*" >> "$HOME/%s"\nexit 0\n' % log)
            stub.chmod(0o755)
        env = dict(os.environ, HOME=str(root), PATH=str(fakebin) + ':' + os.environ['PATH'])
        return root, env

    def test_greeter_setup_wakes_the_output_and_forces_a_repaint(self):
        root, env = self.tool_sandbox()
        env['DISPLAY'] = ':9'
        result = subprocess.run(['sh', str(GREETER)], env=env, capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((root / 'xset-calls').read_text().splitlines(),
                         ['-display :9 s reset', '-display :9 dpms force on'])
        self.assertEqual((root / 'xrefresh-calls').read_text().splitlines(), ['-display :9'])

    def test_greeter_setup_without_a_display_does_nothing(self):
        root, env = self.tool_sandbox()
        env.pop('DISPLAY', None)
        result = subprocess.run(['sh', str(GREETER)], env=env, capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse((root / 'xset-calls').exists())
        self.assertFalse((root / 'xrefresh-calls').exists())

    def test_session_setup_stops_only_lightdms_at_spi_and_bus_helpers(self):
        root, env = self.tool_sandbox()
        result = subprocess.run(['sh', str(SESSION)], env=env, capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        calls = (root / 'pkill-calls').read_text().splitlines()
        self.assertEqual(calls, [
            '-TERM -u lightdm -x at-spi2-registryd',
            '-TERM -u lightdm -f ^/usr/libexec/at-spi-bus-launcher',
            '-TERM -u lightdm -f ^/usr/bin/dbus-daemon .*at-spi2/accessibility\\.conf',
            '-TERM -u lightdm -x dbus-launch',
            '-TERM -u lightdm -f ^/usr/bin/dbus-daemon .*--session',
        ])


if __name__ == '__main__':
    unittest.main()