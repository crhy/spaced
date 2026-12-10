"""crhy/spaced#449 item 3: the automatic boot fallback after a kernel update.

Runs the kernel postinst hook and the spaced-boot-good init script against
scratch state directories with fake grub-reboot, grub-set-default, grub-editenv
and uname on PATH, so nothing on this computer is changed and no real GRUB is
touched. The desktop notice helper is driven through a stub gi module, so it
needs no display.
"""
import importlib.util
import os
from pathlib import Path
import subprocess
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
HOOK = ROOT / 'overlays' / 'etc' / 'kernel' / 'postinst.d' / 'zz-spaced-boot-once'
INIT = ROOT / 'overlays' / 'etc' / 'init.d' / 'spaced-boot-good'
HELPER = ROOT / 'overlays' / 'usr' / 'lib' / 'spaced-linux' / 'spaced-boot-fallback-notice.py'
AUTOSTART = ROOT / 'overlays' / 'etc' / 'xdg' / 'autostart' / 'spaced-boot-fallback-notice.desktop'
GRUB_DEFAULT = ROOT / 'overlays' / 'etc' / 'default' / 'grub'

NEW_KERNEL = '6.12.0-spaced'
OLD_KERNEL = '6.11.0-spaced'
# The exact sentence issue #449 item 3 asks the desktop to show.
NOTICE_TEXT = ('Spaced started the previous system because the update did not '
               'boot. To go back fully, open Timeshift and restore the newest '
               '"Spaced update" restore point.')

FAKE_GI = '''\
def require_version(name, version):
    pass
'''

FAKE_GI_REPOSITORY = '''\
import os


class _Dialog:
    def __init__(self, message_type=None, buttons=None, text=None, **kwargs):
        self.text = text
        self.secondary = None
        self.buttons = []

    def format_secondary_text(self, text):
        self.secondary = text

    def add_button(self, label, response):
        self.buttons.append((label, response))

    def run(self):
        log = os.environ.get('FAKE_GTK_LOG')
        if log:
            with open(log, 'a') as handle:
                handle.write('text=%s\\nsecondary=%s\\nbuttons=%s\\n'
                             % (self.text, self.secondary, self.buttons))
        return int(os.environ.get('FAKE_GTK_RESPONSE', '0'))

    def destroy(self):
        pass


class Gtk:
    class MessageType:
        WARNING = 1
        INFO = 0
        ERROR = 2

    class ButtonsType:
        NONE = 0
        CLOSE = 1
        CANCEL = 2
        OK = 3

    class ResponseType:
        NONE = 0
        OK = -5
        CANCEL = -4
        DELETE_EVENT = -3

    MessageDialog = _Dialog
'''


def load_helper():
    spec = importlib.util.spec_from_file_location('spaced_boot_fallback_notice', HELPER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def lsb_header(text):
    begin = text.index('### BEGIN INIT INFO')
    end = text.index('### END INIT INFO')
    fields = {}
    for line in text[begin:end].splitlines()[1:-1]:
        key, _, value = line.lstrip('#').strip().partition(':')
        if key:
            fields[key.strip()] = value.strip()
    return fields


class FakeEnvironment:
    """Scratch state, fake grub/uname/timeshift-launcher on PATH, command log."""

    def __init__(self, test):
        temp = tempfile.TemporaryDirectory()
        test.addCleanup(temp.cleanup)
        base = Path(temp.name)
        self.state = base / 'state'
        self.bin = base / 'bin'
        self.bin.mkdir()
        self.log = base / 'commands'
        self.gtk_log = base / 'gtk-dialog'
        self.command('grub-editenv',
                     'if [ -n "$FAKE_SAVED_ENTRY" ]; then\n'
                     '    printf "saved_entry=%s\\n" "$FAKE_SAVED_ENTRY"\n'
                     'fi\n'
                     'exit 0')
        self.command('grub-reboot', 'printf "grub-reboot %s\\n" "$*" >> "$TEST_LOG"')
        self.command('grub-set-default', 'printf "grub-set-default %s\\n" "$*" >> "$TEST_LOG"')
        self.command('uname', 'printf "%s\\n" "$FAKE_UNAME_R"')
        self.command('timeshift-launcher', 'printf "timeshift-launcher\\n" >> "$TEST_LOG"')
        self.fakegi = base / 'fakegi' / 'gi'
        self.fakegi.mkdir(parents=True)
        (self.fakegi / '__init__.py').write_text(FAKE_GI)
        (self.fakegi / 'repository.py').write_text(FAKE_GI_REPOSITORY)

    def command(self, name, body):
        path = self.bin / name
        path.write_text('#!/bin/sh\n' + body + '\n')
        path.chmod(0o755)

    def env(self, **extra):
        environment = dict(os.environ,
                           PATH=str(self.bin) + os.pathsep + os.environ['PATH'],
                           SPACED_BOOT_FALLBACK_DIR=str(self.state),
                           TEST_LOG=str(self.log),
                           FAKE_GTK_LOG=str(self.gtk_log))
        environment.update({key: str(value) for key, value in extra.items()})
        return environment

    def run(self, script, args=(), env=None):
        return subprocess.run(['sh', str(script), *args], env=env,
                              text=True, capture_output=True, timeout=30)

    def commands(self):
        if not self.log.exists():
            return []
        return self.log.read_text().splitlines()

    def wait_for_command(self, name):
        for _ in range(40):
            if name in self.commands():
                return True
            time.sleep(0.05)
        return False


class KernelHookTests(unittest.TestCase):
    def setUp(self):
        self.fake = FakeEnvironment(self)

    def test_hook_records_previous_and_reboots_the_new_top_entry(self):
        env = self.fake.env(FAKE_SAVED_ENTRY='0')
        result = self.fake.run(HOOK, (NEW_KERNEL,), env)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.fake.state / 'previous').read_text(), '0\n')
        self.assertEqual((self.fake.state / 'pending').read_text(), NEW_KERNEL + '\n')
        self.assertEqual(self.fake.commands(), ['grub-reboot 0'])
        self.assertFalse((self.fake.state / 'notice').exists())

    def test_hook_keeps_a_menu_id_saved_entry(self):
        entry_id = 'gnulinux-7.3.4+deb14-amd64-advanced-d5713ccd'
        env = self.fake.env(FAKE_SAVED_ENTRY=entry_id)
        result = self.fake.run(HOOK, (NEW_KERNEL,), env)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.fake.state / 'previous').read_text(), entry_id + '\n')

    def test_first_install_saves_the_top_entry_without_pending(self):
        env = self.fake.env()
        result = self.fake.run(HOOK, (NEW_KERNEL,), env)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.fake.commands(), ['grub-set-default 0'])
        self.assertFalse((self.fake.state / 'pending').exists())
        self.assertFalse((self.fake.state / 'previous').exists())

    def test_rerun_after_the_same_update_is_idempotent(self):
        env = self.fake.env(FAKE_SAVED_ENTRY='0')
        first = self.fake.run(HOOK, (NEW_KERNEL,), env)
        second = self.fake.run(HOOK, (NEW_KERNEL,), env)
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertEqual((self.fake.state / 'previous').read_text(), '0\n')
        self.assertEqual((self.fake.state / 'pending').read_text(), NEW_KERNEL + '\n')
        self.assertEqual(self.fake.commands(), ['grub-reboot 0', 'grub-reboot 0'])


class BootGoodInitScriptTests(unittest.TestCase):
    def setUp(self):
        self.fake = FakeEnvironment(self)

    def pending(self, kernel=NEW_KERNEL):
        self.fake.state.mkdir(parents=True, exist_ok=True)
        (self.fake.state / 'pending').write_text(kernel + '\n')

    def test_booted_on_the_new_entry_marks_the_boot_good(self):
        self.pending()
        env = self.fake.env(FAKE_UNAME_R=NEW_KERNEL)
        result = self.fake.run(INIT, ('start',), env)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.fake.commands(), ['grub-set-default 0'])
        self.assertFalse((self.fake.state / 'pending').exists())
        self.assertFalse((self.fake.state / 'notice').exists())

    def test_booted_on_the_previous_entry_writes_the_notice(self):
        self.pending()
        env = self.fake.env(FAKE_UNAME_R=OLD_KERNEL)
        result = self.fake.run(INIT, ('start',), env)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.fake.state / 'notice').read_text(), NEW_KERNEL + '\n')
        # 0666 so the session user, who cannot write inside this root-owned
        # directory, can empty the file instead of unlinking it.
        self.assertEqual((self.fake.state / 'notice').stat().st_mode & 0o777, 0o666)
        self.assertFalse((self.fake.state / 'pending').exists())
        self.assertEqual(self.fake.commands(), [])

    def test_no_pending_means_nothing_happens(self):
        env = self.fake.env(FAKE_UNAME_R=NEW_KERNEL)
        result = self.fake.run(INIT, ('start',), env)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.fake.commands(), [])
        self.assertFalse((self.fake.state / 'notice').exists())

    def test_rerun_after_the_boot_was_marked_is_idempotent(self):
        self.pending()
        env = self.fake.env(FAKE_UNAME_R=NEW_KERNEL)
        first = self.fake.run(INIT, ('start',), env)
        second = self.fake.run(INIT, ('start',), env)
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertEqual(self.fake.commands(), ['grub-set-default 0'])
        self.assertFalse((self.fake.state / 'notice').exists())

    def test_status_reports_pending_and_idle(self):
        env = self.fake.env(FAKE_UNAME_R=NEW_KERNEL)
        idle = self.fake.run(INIT, ('status',), env)
        self.assertEqual(idle.returncode, 3)
        self.pending()
        pending = self.fake.run(INIT, ('status',), env)
        self.assertEqual(pending.returncode, 0)
        self.assertIn('pending', pending.stdout)

    def test_unknown_argument_is_a_usage_error(self):
        result = self.fake.run(INIT, ('nonsense',), self.fake.env())
        self.assertEqual(result.returncode, 1)
        self.assertIn('Usage:', result.stderr)


class NoticeHelperTests(unittest.TestCase):
    def setUp(self):
        self.fake = FakeEnvironment(self)
        self.helper = load_helper()

    def run_helper(self, **extra):
        env = self.fake.env(**extra)
        env['PYTHONPATH'] = str(self.fake.fakegi.parent) + os.pathsep + os.environ.get('PYTHONPATH', '')
        return subprocess.run(['python3', str(HELPER)], env=env,
                              text=True, capture_output=True, timeout=30)

    def test_the_notice_text_is_the_sentence_the_issue_asks_for(self):
        self.assertEqual(self.helper.HEADLINE + ' ' + self.helper.ACTION, NOTICE_TEXT)

    def test_without_a_notice_the_helper_stays_quiet(self):
        result = self.run_helper()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(self.fake.gtk_log.exists())
        self.assertEqual(self.fake.commands(), [])

    def test_opening_spaced_update_removes_the_notice(self):
        self.fake.state.mkdir(parents=True)
        (self.fake.state / 'notice').write_text(NEW_KERNEL + '\n')
        result = self.run_helper(FAKE_GTK_RESPONSE='-5')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse((self.fake.state / 'notice').exists())
        dialog = self.fake.gtk_log.read_text()
        self.assertIn(self.helper.HEADLINE, dialog)
        self.assertIn(self.helper.ACTION, dialog)
        self.assertIn('Open Timeshift', dialog)
        self.assertTrue(self.fake.wait_for_command('timeshift-launcher'))

    def test_closing_the_dialog_removes_the_notice_without_opening_the_updater(self):
        self.fake.state.mkdir(parents=True)
        (self.fake.state / 'notice').write_text(NEW_KERNEL + '\n')
        for response in ('-4', '-3'):
            (self.fake.state / 'notice').write_text(NEW_KERNEL + '\n')
            result = self.run_helper(FAKE_GTK_RESPONSE=response)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertFalse((self.fake.state / 'notice').exists())
        self.assertFalse(self.fake.wait_for_command('timeshift-launcher'))

    def test_an_already_emptied_notice_never_shows_again(self):
        self.fake.state.mkdir(parents=True)
        (self.fake.state / 'notice').write_text('')
        result = self.run_helper()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(self.fake.gtk_log.exists())
        self.assertEqual(self.fake.commands(), [])

    def test_a_state_directory_it_cannot_write_empties_the_notice(self):
        """The real case: /var/lib/spaced is root-owned, so unlink fails."""
        self.fake.state.mkdir(parents=True)
        notice = self.fake.state / 'notice'
        notice.write_text(NEW_KERNEL + '\n')
        notice.chmod(0o666)
        self.fake.state.chmod(0o555)
        self.addCleanup(self.fake.state.chmod, 0o755)
        result = self.run_helper(FAKE_GTK_RESPONSE='-5')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(self.helper.HEADLINE, self.fake.gtk_log.read_text())
        self.assertTrue(self.fake.wait_for_command('timeshift-launcher'))
        if notice.exists():
            self.assertEqual(notice.stat().st_size, 0)


class ScriptStyleTests(unittest.TestCase):
    def test_every_script_parses(self):
        for script in (HOOK, INIT):
            result = subprocess.run(['sh', '-n', str(script)],
                                    text=True, capture_output=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stderr)
        for script in (ROOT / 'scripts' / 'iso' / 'configure.d' / '50-services-boot.sh',
                       ROOT / 'scripts' / 'iso' / 'build-local-packages.sh'):
            result = subprocess.run(['bash', '-n', str(script)],
                                    text=True, capture_output=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stderr)
        with tempfile.TemporaryDirectory() as pycache:
            result = subprocess.run(['python3', '-m', 'py_compile', str(HELPER)],
                                    text=True, capture_output=True, timeout=30,
                                    env=dict(os.environ, PYTHONPYCACHEPREFIX=pycache))
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_init_script_has_a_valid_lsb_header(self):
        fields = lsb_header(INIT.read_text())
        self.assertEqual(fields['Provides'], 'spaced-boot-good')
        self.assertIn('$all', fields['Required-Start'])
        self.assertIn('Required-Stop', fields)
        runlevels = fields['Default-Start'].split()
        self.assertEqual(runlevels, ['2', '3', '4', '5'])
        self.assertIn('Default-Stop', fields)
        self.assertTrue(fields['Short-Description'])

    def test_no_systemd_naming_anywhere_in_the_new_scripts(self):
        for script in (HOOK, INIT):
            text = script.read_text()
            self.assertNotIn('systemctl', text)
            self.assertNotIn('.service', text)

    def test_grub_default_is_saved_and_nothing_else_changed(self):
        lines = GRUB_DEFAULT.read_text().splitlines()
        self.assertIn('GRUB_DEFAULT=saved', lines)
        self.assertIn('GRUB_CMDLINE_LINUX_DEFAULT="quiet"', lines)
        self.assertNotIn('GRUB_DEFAULT=0', lines)

    def test_autostart_entry_launches_the_notice_helper(self):
        text = AUTOSTART.read_text()
        self.assertIn('spaced-boot-fallback-notice.py', text)
        self.assertIn('OnlyShowIn=MATE;', text)


if __name__ == '__main__':
    unittest.main()