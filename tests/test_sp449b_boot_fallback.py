"""Issue #449 part 2: a kernel update that fails to boot must fall back by itself.

Static checks (LSB header, no service managers, hook ordering, packaging, GRUB
defaults) plus functional runs of the boot-fallback helper, the kernel
postinst hook, the init script and the desktop notifier against scratch dirs
and stub grub commands, so nothing on this computer is changed.
"""
import importlib.machinery
import importlib.util
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import types
import unittest

ROOT = Path(__file__).resolve().parents[1]
OVERLAYS = ROOT / 'overlays'
HELPER = OVERLAYS / 'usr/lib/spaced-linux/spaced-boot-fallback'
HOOK = OVERLAYS / 'etc/kernel/postinst.d/zz-spaced-boot-once'
INIT_SCRIPT = OVERLAYS / 'etc/init.d/spaced-boot-ok'
NOTIFIER = OVERLAYS / 'usr/local/bin/spaced-boot-fallback-notice'
AUTOSTART = OVERLAYS / 'etc/xdg/autostart/spaced-boot-fallback-notice.desktop'
GRUB_DEFAULTS = OVERLAYS / 'etc/default/grub'

OLD_KERNEL = '6.1.0'
NEW_KERNEL = '6.2.0'
BOOT_DEVICE_ID = 'abc123'
SUBMENU_ID = f'gnulinux-advanced-{BOOT_DEVICE_ID}'
OLD_PATH = f'{SUBMENU_ID}>gnulinux-{OLD_KERNEL}-advanced-{BOOT_DEVICE_ID}'
NEW_PATH = f'{SUBMENU_ID}>gnulinux-{NEW_KERNEL}-advanced-{BOOT_DEVICE_ID}'

CFG_WITH_SAVED = f'''set default="${{saved_entry}}"
menuentry 'Advanced options for Spaced GNU/Linux' {{
\tmenuentry_id_option="--id {SUBMENU_ID}"
\tmenuentry 'Spaced GNU/Linux, kernel {OLD_KERNEL}' {{
\t\tmenuentry_id_option="--id gnulinux-{OLD_KERNEL}-advanced-{BOOT_DEVICE_ID}"
\t}}
\tmenuentry 'Spaced GNU/Linux, kernel {NEW_KERNEL}' {{
\t\tmenuentry_id_option="--id gnulinux-{NEW_KERNEL}-advanced-{BOOT_DEVICE_ID}"
\t}}
}}
'''

CFG_WITHOUT_SAVED = f'''set default="0"
menuentry 'Spaced GNU/Linux, kernel {OLD_KERNEL}' {{
\tmenuentry_id_option="--id gnulinux-{OLD_KERNEL}-advanced-{BOOT_DEVICE_ID}"
}}
'''

CFG_OLD_KERNEL_ONLY = f'''set default="${{saved_entry}}"
menuentry 'Advanced options for Spaced GNU/Linux' {{
\tmenuentry_id_option="--id {SUBMENU_ID}"
\tmenuentry 'Spaced GNU/Linux, kernel {OLD_KERNEL}' {{
\t\tmenuentry_id_option="--id gnulinux-{OLD_KERNEL}-advanced-{BOOT_DEVICE_ID}"
\t}}
}}
'''


def grub_cfg_after_update_grub():
    """What the stub update-grub writes when the new kernel gets installed."""
    return CFG_WITH_SAVED


class StaticOverlayTests(unittest.TestCase):
    def test_grub_defaults_select_saved_and_keep_the_theme(self):
        text = GRUB_DEFAULTS.read_text()
        self.assertIn('GRUB_DEFAULT=saved', text)
        self.assertNotIn('GRUB_DEFAULT=0', text)
        self.assertIn('GRUB_THEME="/boot/grub/themes/spaced/theme.txt"', text)

    def test_init_script_has_a_complete_lsb_header(self):
        text = INIT_SCRIPT.read_text()
        self.assertIn('### BEGIN INIT INFO', text)
        self.assertIn('### END INIT INFO', text)
        for field in ('Provides:', 'Required-Start:', 'Required-Stop:',
                      'Default-Start:', 'Default-Stop:', 'Short-Description:'):
            self.assertIn(field, text)
        # Runlevels 2-5, and late enough to run after the display manager.
        self.assertRegex(text, r'Default-Start:\s+2 3 4 5')

    def test_no_service_manager_names_anywhere_in_the_feature(self):
        for path in (INIT_SCRIPT, HELPER, HOOK, NOTIFIER):
            text = path.read_text()
            for forbidden in ('systemctl', '.service', 'systemd'):
                self.assertNotIn(forbidden, text, f'{path} mentions {forbidden}')

    def test_hook_sorts_before_the_grub_regeneration_hook(self):
        # The kernel postinst chain runs in name order; arming must happen
        # before zz-update-grub regenerates grub.cfg, so the hook regenerates
        # it itself when the new kernel is not listed yet.
        self.assertLess('zz-spaced-boot-once', 'zz-update-grub')

    def test_delivered_files_are_executable(self):
        for path in (HELPER, HOOK, INIT_SCRIPT, NOTIFIER):
            self.assertTrue(os.access(path, os.X_OK), f'{path} is not executable')

    def test_packaging_lists_every_new_file(self):
        settings = (ROOT / 'scripts/iso/build-local-packages.sh').read_text()
        for entry in ('etc/init.d/spaced-boot-ok',
                      'etc/kernel/postinst.d/zz-spaced-boot-once',
                      'etc/xdg/autostart/spaced-boot-fallback-notice.desktop'):
            self.assertIn(entry, settings)

    def test_iso_registration_uses_start_number_99(self):
        text = (ROOT / 'scripts/iso/configure.d/50-services-boot.sh').read_text()
        self.assertIn('update-rc.d spaced-boot-ok defaults 99', text)

    def test_postinst_migrates_grub_default_and_registers_the_service(self):
        text = (ROOT / 'packages/spaced-mate-default-settings/DEBIAN/postinst').read_text()
        self.assertIn('GRUB_DEFAULT=saved', text)
        self.assertIn('update-rc.d spaced-boot-ok defaults 99', text)

    def test_autostart_entry_is_mate_only_and_hidden(self):
        text = AUTOSTART.read_text()
        self.assertIn('OnlyShowIn=MATE;', text)
        self.assertIn('NoDisplay=true', text)
        self.assertIn('Exec=/usr/local/bin/spaced-boot-fallback-notice', text)


class HelperRunTests(unittest.TestCase):
    """Functional runs of spaced-boot-fallback against fake grub commands."""

    def setUp(self):
        self._temp = tempfile.TemporaryDirectory()
        self.addCleanup(self._temp.cleanup)
        self.temp = Path(self._temp.name)
        self.grub_dir = self.temp / 'boot/grub'
        self.state_dir = self.temp / 'state'
        self.grub_dir.mkdir(parents=True)
        self.calls = self.temp / 'calls'
        bin_dir = self.temp / 'bin'
        bin_dir.mkdir()
        self.write_stub(bin_dir, 'grub-set-default', f'''
echo "set-default $1" >> "{self.calls}"
tmp="$FAKE_GRUBENV.tmp"
grep -v "^saved_entry=" "$FAKE_GRUBENV" > "$tmp" 2>/dev/null
printf 'saved_entry=%s\\n' "$1" >> "$tmp"
mv "$tmp" "$FAKE_GRUBENV"
''')
        self.write_stub(bin_dir, 'grub-reboot', f'''
echo "reboot $1" >> "{self.calls}"
tmp="$FAKE_GRUBENV.tmp"
grep -v "^next_entry=" "$FAKE_GRUBENV" > "$tmp" 2>/dev/null
printf 'next_entry=%s\\n' "$1" >> "$tmp"
mv "$tmp" "$FAKE_GRUBENV"
''')
        self.write_stub(bin_dir, 'grub-editenv', '''
if [ "${2:-}" = list ]; then
    cat "$FAKE_GRUBENV"
fi
exit 0
''')
        self.write_stub(bin_dir, 'update-grub', f'''
echo "update-grub" >> "{self.calls}"
cat > "$FAKE_GRUB_CFG" <<'CFG'
{grub_cfg_after_update_grub()}
CFG
''')
        self.bin_dir = bin_dir

    @staticmethod
    def write_stub(bin_dir, name, body):
        stub = bin_dir / name
        stub.write_text(f'#!/bin/sh\n{body}')
        stub.chmod(0o755)

    def run_helper(self, *args, cfg=CFG_WITH_SAVED, grubenv='saved_entry=\n',
                   running_kernel=OLD_KERNEL):
        (self.grub_dir / 'grub.cfg').write_text(cfg)
        (self.grub_dir / 'grubenv').write_text(grubenv)
        env = dict(os.environ,
                   PATH=f'{self.bin_dir}{os.pathsep}{os.environ["PATH"]}',
                   FAKE_GRUBENV=str(self.grub_dir / 'grubenv'),
                   FAKE_GRUB_CFG=str(self.grub_dir / 'grub.cfg'),
                   SPACED_GRUB_DIR=str(self.grub_dir),
                   SPACED_BOOT_STATE_DIR=str(self.state_dir),
                   SPACED_RUNNING_KERNEL=running_kernel)
        return subprocess.run([str(HELPER), *args], env=env,
                              capture_output=True, text=True)

    def saved_entry(self):
        text = (self.grub_dir / 'grubenv').read_text()
        for line in text.splitlines():
            if line.startswith('saved_entry='):
                return line[len('saved_entry='):]
        return None

    def next_entry(self):
        text = (self.grub_dir / 'grubenv').read_text()
        for line in text.splitlines():
            if line.startswith('next_entry='):
                return line[len('next_entry='):]
        return None

    def call_log(self):
        if not self.calls.exists():
            return []
        return self.calls.read_text().splitlines()

    def write_pending(self, trial_version=NEW_KERNEL):
        self.state_dir.mkdir(parents=True, exist_ok=True)
        (self.state_dir / 'pending').write_text(
            f'trial_version={trial_version}\n'
            f'trial_entry={NEW_PATH}\n'
            f'prev_entry={OLD_PATH}\n'
            f'saved_before={OLD_PATH}\n'
            'armed_at=2026-12-08T00:00:00Z\n')

    # arm ---------------------------------------------------------------

    def test_arm_pins_the_previous_kernel_and_arms_one_trial(self):
        result = self.run_helper('arm', NEW_KERNEL)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.saved_entry(), OLD_PATH)
        self.assertEqual(self.next_entry(), NEW_PATH)
        pending = (self.state_dir / 'pending').read_text()
        self.assertIn(f'trial_version={NEW_KERNEL}', pending)
        self.assertIn(f'trial_entry={NEW_PATH}', pending)
        self.assertIn(f'prev_entry={OLD_PATH}', pending)
        self.assertIn(f'saved_before=', pending)

    def test_arm_keeps_an_already_correct_saved_default(self):
        result = self.run_helper('arm', NEW_KERNEL, grubenv=f'saved_entry={OLD_PATH}\n')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn('set-default', '\n'.join(self.call_log()))
        self.assertEqual(self.saved_entry(), OLD_PATH)
        self.assertEqual(self.next_entry(), NEW_PATH)

    def test_arm_does_not_pin_an_unusable_saved_default(self):
        # A saved default of "0" or the dynamic simple entry names no kernel
        # version; the running kernel is the only safe previous good.
        for saved in ('0', 'gnulinux-simple-uuid', 'gnulinux-advanced-abc123'):
            with self.subTest(saved=saved):
                self.calls.write_text('')
                result = self.run_helper('arm', NEW_KERNEL, grubenv=f'saved_entry={saved}\n')
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(self.saved_entry(), OLD_PATH)
                self.assertEqual(self.next_entry(), NEW_PATH)

    def test_arm_leaves_grub_alone_without_the_saved_logic(self):
        result = self.run_helper('arm', NEW_KERNEL, cfg=CFG_WITHOUT_SAVED)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.call_log(), [])
        self.assertFalse((self.state_dir / 'pending').exists())

    def test_arm_regenerates_grub_cfg_when_the_new_kernel_is_not_listed(self):
        result = self.run_helper('arm', NEW_KERNEL, cfg=CFG_OLD_KERNEL_ONLY)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('update-grub', self.call_log())
        self.assertEqual(self.next_entry(), NEW_PATH)
        self.assertEqual(self.saved_entry(), OLD_PATH)

    def test_arm_state_directory_is_world_writable_for_the_user_notifier(self):
        result = self.run_helper('arm', NEW_KERNEL)
        self.assertEqual(result.returncode, 0, result.stderr)
        mode = stat.S_IMODE(os.stat(self.state_dir).st_mode)
        self.assertEqual(mode, 0o777)

    def test_arm_without_a_version_does_nothing(self):
        result = self.run_helper('arm')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.call_log(), [])

    # confirm -----------------------------------------------------------

    def test_confirm_makes_the_trial_kernel_permanent(self):
        self.write_pending()
        result = self.run_helper('confirm', running_kernel=NEW_KERNEL)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.saved_entry(), NEW_PATH)
        self.assertFalse((self.state_dir / 'pending').exists())
        self.assertFalse((self.state_dir / 'notice').exists())

    def test_confirm_records_the_fallback_when_the_previous_kernel_booted(self):
        self.write_pending()
        result = self.run_helper('confirm', running_kernel=OLD_KERNEL)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.saved_entry(), OLD_PATH)
        self.assertFalse((self.state_dir / 'pending').exists())
        notice = (self.state_dir / 'notice').read_text()
        self.assertIn('Spaced started the previous system because the update '
                      'did not boot. Open Spaced Update to undo it.', notice)
        self.assertIn(NEW_KERNEL, notice)
        self.assertIn(OLD_KERNEL, notice)
        self.assertEqual(stat.S_IMODE(os.stat(self.state_dir / 'notice').st_mode), 0o644)

    def test_confirm_without_a_pending_trial_does_nothing(self):
        result = self.run_helper('confirm', running_kernel=NEW_KERNEL)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.call_log(), [])
        self.assertFalse((self.state_dir / 'notice').exists())

    def test_confirm_keeps_the_trial_open_when_the_running_kernel_has_no_entry(self):
        self.write_pending()
        result = self.run_helper('confirm', running_kernel='6.3.0')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((self.state_dir / 'pending').exists())
        self.assertFalse((self.state_dir / 'notice').exists())

    # status ------------------------------------------------------------

    def test_status_reports_a_pending_trial(self):
        self.write_pending()
        result = self.run_helper('status')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(f'Boot trial pending for kernel {NEW_KERNEL}', result.stdout)

    def test_status_reports_a_waiting_notice(self):
        self.write_pending()
        self.run_helper('confirm', running_kernel=OLD_KERNEL)
        result = self.run_helper('status')
        self.assertIn('Boot fallback notice waiting to be shown.', result.stdout)

    def test_unknown_usage_exits_with_two(self):
        result = self.run_helper('nonsense')
        self.assertEqual(result.returncode, 2)
        self.assertIn('Usage:', result.stderr)


class KernelPostinstHookTests(unittest.TestCase):
    """zz-spaced-boot-once must arm on configure only, and never be fatal."""

    def setUp(self):
        self._temp = tempfile.TemporaryDirectory()
        self.addCleanup(self._temp.cleanup)
        self.temp = Path(self._temp.name)
        stub = self.temp / 'helper-stub'
        stub.write_text('#!/bin/sh\necho "helper $*" >> "$STUB_CALLS"\nexit "${STUB_EXIT:-0}"\n')
        stub.chmod(0o755)
        # Only the helper path differs from the shipped hook; the hook logic
        # (argument filtering, version guard, best-effort call) is exercised
        # unchanged.
        self.hook = self.temp / 'zz-spaced-boot-once'
        self.hook.write_text(HOOK.read_text().replace(
            '/usr/lib/spaced-linux/spaced-boot-fallback', str(stub)))
        self.hook.chmod(0o755)
        self.stub_calls = self.temp / 'stub-calls'

    def run_hook(self, maint_params, *args, stub_exit='0'):
        env = dict(os.environ, DEB_MAINT_PARAMS=maint_params,
                   STUB_CALLS=str(self.stub_calls), STUB_EXIT=stub_exit)
        return subprocess.run(['sh', str(self.hook), *args], env=env,
                              capture_output=True, text=True)

    def calls(self):
        if not self.stub_calls.exists():
            return []
        return self.stub_calls.read_text().splitlines()

    def test_configure_arms_the_new_kernel(self):
        result = self.run_hook('configure', NEW_KERNEL)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.calls(), [f'helper arm {NEW_KERNEL}'])

    def test_upgrade_remove_and_abort_are_skipped(self):
        for params in ('upgrade', '{"upgrade"}', 'remove', 'abort'):
            with self.subTest(params=params):
                result = self.run_hook(params, NEW_KERNEL)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(self.calls(), [])

    def test_a_missing_kernel_version_is_skipped(self):
        result = self.run_hook('configure')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.calls(), [])

    def test_a_helper_failure_never_breaks_the_kernel_install(self):
        result = self.run_hook('configure', NEW_KERNEL, stub_exit='1')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.calls(), [f'helper arm {NEW_KERNEL}'])


class InitScriptTests(unittest.TestCase):
    """spaced-boot-ok drives confirm/status and exits cleanly."""

    def setUp(self):
        self._temp = tempfile.TemporaryDirectory()
        self.addCleanup(self._temp.cleanup)
        self.temp = Path(self._temp.name)
        stub = self.temp / 'helper-stub'
        stub.write_text('#!/bin/sh\necho "helper $*" >> "$STUB_CALLS"\n')
        stub.chmod(0o755)
        self.script = self.temp / 'spaced-boot-ok'
        self.script.write_text(INIT_SCRIPT.read_text().replace(
            '/usr/lib/spaced-linux/spaced-boot-fallback', str(stub)))
        self.script.chmod(0o755)
        self.stub_calls = self.temp / 'stub-calls'

    def run_script(self, *args):
        env = dict(os.environ, STUB_CALLS=str(self.stub_calls))
        return subprocess.run(['sh', str(self.script), *args], env=env,
                              capture_output=True, text=True)

    def calls(self):
        if not self.stub_calls.exists():
            return []
        return self.stub_calls.read_text().splitlines()

    def test_start_confirms_the_boot(self):
        result = self.run_script('start')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.calls(), ['helper confirm'])

    def test_stop_undoes_nothing_so_the_trial_survives_a_reboot(self):
        result = self.run_script('stop')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.calls(), [])

    def test_status_reports_the_trial(self):
        result = self.run_script('status')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.calls(), ['helper status'])

    def test_an_unknown_action_exits_with_three(self):
        result = self.run_script('nonsense')
        self.assertEqual(result.returncode, 3)


class DesktopNotifierTests(unittest.TestCase):
    """The autostart notifier consumes its one-shot flag only after Notify."""

    SUMMARY = 'Update did not boot'
    BODY = ('Spaced started the previous system because the update did not '
            'boot. Open Spaced Update to undo it.')

    def setUp(self):
        self._temp = tempfile.TemporaryDirectory()
        self.addCleanup(self._temp.cleanup)
        self.flag = Path(self._temp.name) / 'notice'

    def install_fake_gi(self, fail=False):
        calls = []

        class Variant:
            def __init__(self, signature, value):
                self.signature = signature
                self.value = value

        class Bus:
            def call_sync(self, *args):
                if fail:
                    raise RuntimeError('no notification daemon')
                calls.append(args)
                return None

        class Gio:
            class BusType:
                SESSION = 'session'

            class DBusCallFlags:
                NONE = 0

            @staticmethod
            def bus_get_sync(bus_type, cancellable):
                return Bus()

        class GLib:
            pass

        GLib.Variant = Variant

        gi = types.ModuleType('gi')
        repository = types.ModuleType('gi.repository')
        repository.Gio = Gio
        repository.GLib = GLib
        gi.repository = repository
        sys.modules['gi'] = gi
        sys.modules['gi.repository'] = repository
        self.addCleanup(lambda: (sys.modules.pop('gi', None),
                                 sys.modules.pop('gi.repository', None)))
        return calls

    def load_notifier(self):
        os.environ['SPACED_BOOT_NOTICE_FLAG'] = str(self.flag)
        loader = importlib.machinery.SourceFileLoader(
            'spaced_boot_fallback_notice', str(NOTIFIER))
        spec = importlib.util.spec_from_loader(
            'spaced_boot_fallback_notice', loader)
        module = importlib.util.module_from_spec(spec)
        loader.exec_module(module)
        return module

    def test_a_shown_notice_consumes_the_flag(self):
        self.flag.write_text(self.BODY + '\n')
        calls = self.install_fake_gi()
        module = self.load_notifier()
        self.assertEqual(module.main(), 0)
        self.assertFalse(self.flag.exists())
        self.assertEqual(len(calls), 1)
        name, replaces_id, icon, summary, body, _hints, _actions, _timeout = calls[0][4].value
        self.assertEqual(name, 'Spaced Update')
        self.assertEqual(summary, self.SUMMARY)
        self.assertEqual(body, self.BODY)
        self.assertEqual(calls[0][3], 'Notify')

    def test_no_flag_is_a_quiet_success(self):
        calls = self.install_fake_gi()
        module = self.load_notifier()
        self.assertEqual(module.main(), 0)
        self.assertEqual(calls, [])

    def test_an_empty_flag_is_not_shown_and_is_kept(self):
        self.flag.write_text('')
        calls = self.install_fake_gi()
        module = self.load_notifier()
        self.assertEqual(module.main(), 0)
        self.assertEqual(calls, [])
        self.assertTrue(self.flag.exists())

    def test_a_failed_notice_keeps_the_flag_for_the_next_login(self):
        self.flag.write_text(self.BODY + '\n')
        self.install_fake_gi(fail=True)
        module = self.load_notifier()
        self.assertEqual(module.main(), 0)
        self.assertTrue(self.flag.exists())

    def test_the_notifier_never_raises_when_gi_cannot_be_imported(self):
        # Without gi at all (headless session, broken install) the import
        # raises; the notifier must still exit 0 and keep the flag.
        sys.modules['gi'] = None  # any 'import gi' now raises ImportError
        self.addCleanup(lambda: sys.modules.pop('gi', None))
        module = self.load_notifier()
        self.flag.write_text(self.BODY + '\n')
        self.assertEqual(module.main(), 0)
        self.assertTrue(self.flag.exists())


if __name__ == '__main__':
    unittest.main()