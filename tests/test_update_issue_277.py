"""Issue #277: password-free checking, real APT progress, in-app release notes."""
from pathlib import Path
import importlib.util
import os
import subprocess
import sys
import tempfile
import types
import unittest
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
LIB = ROOT / 'overlays/usr/lib/spaced-linux'
REFRESH = LIB / 'spaced-update-refresh'
HELPER = LIB / 'spaced-update-helper'
POLICY = ROOT / 'overlays/usr/share/polkit-1/actions/com.spacedlinux.update.policy'
sys.dont_write_bytecode = True

try:
    _spec = importlib.util.spec_from_file_location(
        'spaced_update_277', LIB / 'spaced-update.py')
    spaced_update = importlib.util.module_from_spec(_spec)
    _spec.loader.exec_module(spaced_update)
except Exception:
    # Only a missing PyGObject skips these tests; any other error in
    # spaced-update.py (even a typo) must fail them, never hide them.
    if importlib.util.find_spec('gi') is not None:
        raise
    spaced_update = None

APT_GET = """#!/bin/bash
printf '%s\\n' "$*" >> "$FAKE_APT_LOG"
exit 0
"""


class PolicyTests(unittest.TestCase):
    def test_only_the_refresh_action_skips_the_password(self):
        actions = {a.attrib['id']: a for a in ET.parse(POLICY).getroot().findall('action')}
        self.assertEqual(set(actions),
                         {'com.spacedlinux.update', 'com.spacedlinux.update.refresh',
                          'com.spacedlinux.update.sharing', 'com.spacedlinux.update.autocheck'})
        for action_id, action in actions.items():
            defaults = action.find('defaults')
            self.assertEqual(defaults.findtext('allow_any'), 'auth_admin')
            self.assertEqual(defaults.findtext('allow_inactive'), 'auth_admin')
            refresh = action_id.endswith('.refresh')
            self.assertEqual(defaults.findtext('allow_active') == 'yes', refresh)
            filename = (REFRESH if refresh else HELPER).name
            if action_id.endswith('.sharing'):
                self.assertEqual(defaults.findtext('allow_active'), 'auth_admin_keep')
                filename = 'spaced-peer-limit'
            if action_id.endswith('.autocheck'):  # #666
                self.assertEqual(defaults.findtext('allow_active'), 'auth_admin_keep')
                filename = 'spaced-update-autocheck'
            self.assertEqual(action.find('annotate').text,
                             str(Path('/usr/lib/spaced-linux') / filename))


class RefreshHelperTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        state = Path(self.temp.name)
        (state / 'bin').mkdir()
        (state / 'bin/apt-get').write_text(APT_GET)
        (state / 'bin/apt-get').chmod(0o755)
        self.log = state / 'apt.log'
        # The real lock lives in /run/lock, which a test user may not own.
        self.script = state / 'spaced-update-refresh'
        self.script.write_text(REFRESH.read_text().replace(
            '/run/spaced-update.lock', str(state / 'lock')))
        self.env = dict(os.environ, FAKE_APT_LOG=str(self.log),
                        PATH=str(state / 'bin') + os.pathsep + os.environ['PATH'])

    def run_refresh(self, *args):
        return subprocess.run(['bash', str(self.script), *args], env=self.env,
                              capture_output=True, text=True, timeout=30)

    def test_is_executable(self):
        self.assertTrue(os.access(REFRESH, os.X_OK))

    def test_rejects_every_argument(self):
        for args in (('apt-install', 'evil'), ('all',), ('update',), ('-o', 'x=y')):
            with self.subTest(args=args):
                result = self.run_refresh(*args)
                self.assertEqual(result.returncode, 2)
                self.assertFalse(self.log.exists())

    def test_only_refreshes_package_lists(self):
        result = self.run_refresh()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        calls = self.log.read_text().splitlines()
        self.assertEqual(len(calls), 1)
        self.assertTrue(calls[0].endswith(' update'))
        self.assertIn('SPACED_STEP:100:Package lists refreshed', result.stdout)


class HelperProgressTests(unittest.TestCase):
    def test_apt_progress_uses_a_dedicated_file_descriptor(self):
        # Issue #373: when Status-Fd was stdout, APT closed stdout before
        # invoking dpkg and every maintainer script failed to write output.
        text = HELPER.read_text()
        self.assertIn('APT::Status-Fd=3', text)
        self.assertIn('3>&1 |', text)
        self.assertNotIn('APT::Status-Fd=1', text)

    def test_progress_filter_keeps_ordinary_apt_output(self):
        # The log in the Details pane is the only record of a failed upgrade.
        text = HELPER.read_text()
        start = text.index("sed -u -e '") + len("sed -u -e '")
        expression = text[start:text.index("'", start)]
        result = subprocess.run(
            ['sed', '-e', expression], capture_output=True, text=True,
            input='Setting up brave (1.0) ...\npmstatus:brave:50.0:Installing brave (amd64)\n'
                  'dlstatus:1:10.0:Retrieving file 1 of 3\n')
        self.assertEqual(result.stdout.splitlines(), [
            'Setting up brave (1.0) ...',
            'STATUS pmstatus:brave:50.0:Installing brave (amd64)',
            'STATUS dlstatus:1:10.0:Retrieving file 1 of 3'])


@unittest.skipIf(spaced_update is None, 'needs PyGObject/GTK')
class AppTests(unittest.TestCase):
    def test_check_uses_the_password_free_helper(self):
        source = (LIB / 'spaced-update.py').read_text()
        self.assertIn('run_capture(["pkexec", REFRESH_HELPER]', source)
        self.assertNotIn('HELPER, "apt-refresh"', source)
        self.assertEqual(spaced_update.REFRESH_HELPER, '/usr/lib/spaced-linux/' + REFRESH.name)

    def test_apt_status_lines_become_progress(self):
        parse = spaced_update.parse_apt_status
        self.assertEqual(parse('dlstatus:1:25.5:Retrieving file 2 of 8'), (25.5, 'Downloading 2 of 8'))
        self.assertEqual(parse('pmstatus:brave:150:Installing brave (amd64)'), (100.0, 'Installing brave'))
        self.assertIsNone(parse('Setting up brave (1.0) ...'))

    def test_release_notes_render_or_fall_back_to_plain_text(self):
        to_markup = spaced_update.notes_to_markup
        markup = to_markup('## 10.26.2\n### Fixes\n- **Bold** and `code` <tag> [link](https://x.y/z)\n')
        spaced_update.Pango.parse_markup(markup, -1, '\0')
        self.assertIn('<b>Bold</b>', markup)
        self.assertIn('&lt;tag&gt;', markup)
        self.assertNotIn('#', markup)
        # Overlapping bold and code spans are not valid Pango markup; the
        # dialog must show the text instead of an empty label.
        broken = '- **bold `code** tail`'
        self.assertEqual(to_markup(broken), spaced_update.GLib.markup_escape_text(broken))


@unittest.skipIf(spaced_update is None or not os.environ.get('DISPLAY'),
                     'requires GTK and a display')
class UpdateControlsTests(unittest.TestCase):
    def test_copy_log_tracks_current_run_and_new_output(self):
        from unittest.mock import patch
        panel = spaced_update.LogPanel()
        self.addCleanup(panel.destroy)
        self.assertFalse(panel.copy_button.get_sensitive())
        with patch.object(spaced_update.Gtk, 'Clipboard') as clipboard:
            panel.append('Checking…')
            panel.append('Done')
            self.assertTrue(panel.copy_button.get_sensitive())
            clipboard.get.assert_not_called()
            panel.copy_button.clicked()
            clipboard.get.return_value.set_text.assert_called_once_with('Checking…\nDone\n', -1)
            self.assertEqual(panel.copy_button.get_label(), 'Copied')
            panel.append('More')
            self.assertEqual(panel.copy_button.get_label(), 'Copy log')
            panel.clear()
            self.assertFalse(panel.copy_button.get_sensitive())
            panel.append('Next run')
            panel.copy_button.clicked()
            clipboard.get.return_value.set_text.assert_called_with('Next run\n', -1)

    def test_select_all_tracks_mixed_rows_and_counts_once_per_batch(self):
        from unittest.mock import Mock
        gtk = spaced_update.Gtk
        app = types.SimpleNamespace(selectall=gtk.CheckButton(), runbtn=gtk.Button(),
                                    selection_count=gtk.Label(), _busy=False,
                                    _syncing_selection=False)
        for method in ('on_selection_changed', 'on_select_all', 'selected_items'):
            setattr(app, method, types.MethodType(getattr(spaced_update.App, method), app))
        app.selected_items = Mock(wraps=app.selected_items)
        app.selectall.connect('toggled', app.on_select_all)
        app._apt_rows = [spaced_update.UpdateRow(
            dict(kind='apt', name='example', cur='1', new='2'), app.on_selection_changed)]
        app._fp_rows = [spaced_update.UpdateRow(
            dict(kind='flatpak', name='org.example.App', display='App', scope='user'),
            app.on_selection_changed)]
        app.selectall.clicked()
        app.selected_items.assert_called_once()
        self.assertEqual(app.selection_count.get_text(), '2 selected')
        app._apt_rows[0].set_active(False)
        self.assertTrue(app.selectall.get_inconsistent())
        self.assertTrue(app._fp_rows[0].get_active())
        self.assertEqual(app.selection_count.get_text(), '1 selected')
        app.selectall.clicked()
        self.assertFalse(app.selectall.get_inconsistent())
        self.assertTrue(app._apt_rows[0].get_active())
        app.selectall.clicked()
        self.assertFalse(app.runbtn.get_sensitive())
        self.assertEqual(app.selection_count.get_text(), '0 selected')
        app._apt_rows[0].set_active(True)
        app._fp_rows[0].set_active(True)
        self.assertTrue(app.selectall.get_active())
        self.assertFalse(app.selectall.get_inconsistent())


class SharingDialogTests(unittest.TestCase):
    @unittest.skipIf(spaced_update is None, "requires GTK")
    def test_unreadable_limit_does_not_display_off(self):
        from unittest import mock
        parent = mock.Mock()
        for value in ("", "-1", "1001"):
            with mock.patch.object(spaced_update, "run_capture", return_value=value):
                spaced_update.App._sharing_dialog(parent)
                parent._sharing_error.assert_called_once()
                parent.reset_mock()

    @unittest.skipIf(spaced_update is None or not os.environ.get('DISPLAY'),
                     'requires GTK and a display')
    def test_switch_maps_off_to_zero_and_keeps_rate_editable(self):
        from unittest import mock
        gtk = spaced_update.Gtk
        parent = gtk.Window()
        self.addCleanup(parent.destroy)
        for current, new in [(2, 0), (0, 8), (8, 2)]:
            def respond(dialog):
                box = dialog.get_content_area()
                toggle = next(w for w in box if isinstance(w, gtk.CheckButton)
                              and w.get_label().startswith('Share Spaced updates'))
                spin = next(c for w in box if isinstance(w, gtk.Box)
                            for c in w if isinstance(c, gtk.SpinButton))
                self.assertEqual(toggle.get_active(), bool(current))
                self.assertEqual(spin.get_value_as_int(), current or 2)
                toggle.set_active(bool(new))
                self.assertEqual(spin.get_sensitive(), bool(new))
                if new:
                    spin.set_value(new)
                return gtk.ResponseType.OK
            with mock.patch.object(gtk.Dialog, 'run', respond), \
                    mock.patch.object(spaced_update, 'run_capture', return_value=str(current)) as run, \
                    mock.patch.object(spaced_update.threading, 'Thread') as thread:
                spaced_update.App._sharing_dialog(parent)
                thread.call_args.kwargs['target']()
                run.assert_called_with(['pkexec', '/usr/lib/spaced-linux/spaced-peer-limit',
                                        str(new), 'unmetered'], timeout=None)


class ReleaseNotesDialogTests(unittest.TestCase):
    @unittest.skipIf(spaced_update is None or not os.environ.get('DISPLAY'),
                     'requires GTK and an X display (run under xvfb-run)')
    def test_whats_new_dialog_shows_the_notes(self):
        # Issue #295: show() mapped only the window, so the notes never drew.
        tab = types.SimpleNamespace(
            app=None, latest_release='10.26.2',
            release_notes='- **Title-bar buttons:** fixed')
        tab.build_notes_dialog = types.MethodType(
            spaced_update.OsUpdateTab.build_notes_dialog, tab)
        shown = []
        original = tab.build_notes_dialog

        def build():
            dialog = original()
            shown.append(dialog)
            return dialog
        tab.build_notes_dialog = build
        spaced_update.OsUpdateTab.show_release_notes(tab)
        dialog = shown[0]
        self.addCleanup(dialog.destroy)
        labels = []

        def walk(widget):
            if isinstance(widget, spaced_update.Gtk.Label):
                labels.append(widget)
            if isinstance(widget, spaced_update.Gtk.Container):
                widget.foreach(walk)
        walk(dialog)
        notes = [label for label in labels if 'Title-bar' in label.get_text()]
        self.assertTrue(notes)
        self.assertTrue(all(label.is_visible() for label in labels))


class OsUpdateFlatpakTests(unittest.TestCase):
    @unittest.skipIf(spaced_update is None, 'requires GTK')
    def test_failed_user_flatpak_is_a_warning_after_a_good_system_update(self):
        # 10.26.3 on bigboy: APT succeeded, then a locally built Flatpak
        # refused to "update" to an older build, and the window said
        # "System update failed".
        calls, finished, errors = [], [], []
        tab = types.SimpleNamespace(
            logline=lambda line: errors.append(line) if line.startswith('ERROR') else None,
            setstep=lambda *_: None, set_message=lambda *args: errors.append(args),
            details=types.SimpleNamespace(set_expanded=lambda *_: None),
            finish_update=lambda installed, warnings: finished.append((installed, list(warnings))))

        def run_cmd(command, *_, stdin=None):
            calls.append(command)
            return 1 if command[0] == 'flatpak' else 0
        app = types.SimpleNamespace(os_tab=tab, run_cmd=run_cmd, _set_busy=lambda *_: None,
                                    _allowed_removals=(), _handle_stop=lambda *_: False)
        patches = {'flatpak_available': lambda: True, 'enumerate_apt': lambda: [],
                   'read_installed_version': lambda: '10.26.3'}
        originals = {}
        for name in patches:
            if '.' in name:
                obj, attr = name.split('.')
                originals[name] = getattr(getattr(spaced_update, obj), attr)
            else:
                originals[name] = getattr(spaced_update, name)
        original_idle = spaced_update.GLib.idle_add
        try:
            for name, value in patches.items():
                if '.' in name:
                    obj, attr = name.split('.')
                    setattr(getattr(spaced_update, obj), attr, value)
                else:
                    setattr(spaced_update, name, value)
            spaced_update.GLib.idle_add = lambda function, *args: function(*args)
            spaced_update.App._os_update_worker(app)
        finally:
            for name, value in originals.items():
                if '.' in name:
                    obj, attr = name.split('.')
                    setattr(getattr(spaced_update, obj), attr, value)
                else:
                    setattr(spaced_update, name, value)
            spaced_update.GLib.idle_add = original_idle
        # crhy/spacedupdate#19: the whole system update is ONE pkexec of the
        # root helper's run-plan (no sudo); the per-user Flatpak update follows.
        self.assertEqual([command[0] for command in calls], ['pkexec', 'flatpak'])
        self.assertEqual(calls[0], ['pkexec', spaced_update.HELPER, 'run-plan'])
        self.assertEqual(errors, [])
        self.assertEqual(len(finished), 1)
        installed, warnings = finished[0]
        self.assertEqual(installed, '10.26.3')
        self.assertTrue(any('Flatpak' in warning for warning in warnings))


if __name__ == '__main__':
    unittest.main()
