"""Behavioral regression tests; no running desktop or privileged writes."""
import configparser
import importlib.util
import os
import shutil
import signal
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.dont_write_bytecode = True
BIN = ROOT / 'overlays/usr/local/bin'
spec = importlib.util.spec_from_file_location('migration', ROOT / 'overlays/usr/lib/spaced-linux/migrate-desktop.py')
migration = importlib.util.module_from_spec(spec)
spec.loader.exec_module(migration)


class MigrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.config = Path(self.temp.name)

    def test_upgrade_preserves_custom_choices_and_is_idempotent(self):
        mime = self.config / 'mimeapps.list'
        mime.write_text('[Default Applications]\nimage/png=com.brave.Browser.desktop\nimage/jpeg=gimp.desktop\ntext/plain=custom-editor.desktop\nx-scheme-handler/https=firefox.desktop\n')
        profile = self.config / 'compiz/compizconfig/Default.ini'
        profile.parent.mkdir(parents=True)
        profile.write_text('[core]\nas_active_plugins=core;ccp;commands;decoration;\n[decoration]\nas_command=gtk-window-decorator --replace\n[commands]\nas_command0=my-custom-command\nas_run_command0_key=<Control>F8\n')
        original = profile.read_text()
        migration.migrate(self.config)
        actual = migration.read_ini(mime)['Default Applications']
        self.assertEqual(actual['image/png'], 'eom.desktop')
        self.assertEqual(actual['image/jpeg'], 'gimp.desktop')
        self.assertEqual(actual['text/plain'], 'custom-editor.desktop')
        self.assertEqual(actual['x-scheme-handler/https'], 'firefox.desktop')
        updated = migration.read_ini(profile)
        self.assertEqual(updated['decoration']['as_command'], 'spaced-window-decorator')
        self.assertEqual(updated['commands']['as_command0'], 'my-custom-command')
        self.assertEqual(updated['commands']['as_command1'], 'mate-screenshot --area')
        self.assertEqual(updated['commands']['as_run_command1_key'], '<Shift>Print')
        self.assertEqual(updated['commands']['as_command2'], 'spaced-hotkey-action voxa')
        self.assertEqual(profile.with_name('Default.ini.pre-9.26.2').read_text(), original)
        files = {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in self.config.rglob('*') if p.is_file()}
        migration.migrate(self.config)
        for p, state in files.items():
            self.assertEqual((p.read_bytes(), p.stat().st_mtime_ns), state)

    def test_pre_session_restores_missing_frame_plugin_once(self):
        profile = self.config / 'compiz/compizconfig/Default.ini'
        profile.parent.mkdir(parents=True)
        broken = ('[core]\nas_active_plugins=core;ccp;commands;fade;move;\n'
                  '[decoration]\nas_command=spaced-window-decorator\n')
        profile.write_text(broken)
        migration.migrate_imgjpeg_once(self.config)
        subprocess.run([sys.executable, migration.__file__, '--imgjpeg'], check=True,
                       env=dict(os.environ, XDG_CONFIG_HOME=str(self.config)))
        self.assertEqual(migration.read_ini(profile)['core']['as_active_plugins'],
                         'core;ccp;commands;decoration;fade;move;')
        profile.write_text(broken)
        migration.migrate_decoration_once(self.config)
        self.assertEqual(profile.read_text(), broken)

    def test_custom_decorator_keeps_its_plugin_list(self):
        profile = self.config / 'compiz/compizconfig/Default.ini'
        profile.parent.mkdir(parents=True)
        custom = ('[core]\nas_active_plugins=core;ccp;fade;\n'
                  '[decoration]\nas_command=emerald --replace\n')
        profile.write_text(custom)
        migration.migrate_decoration_once(self.config)
        self.assertEqual(profile.read_text(), custom)

    def test_custom_decorator_shortcut_and_btop_survive(self):
        profile = self.config / 'compiz/compizconfig/Default.ini'
        profile.parent.mkdir(parents=True)
        profile.write_text('[decoration]\nas_command=emerald --replace\n[screenshot]\nas_initiate_button=<Alt>Button2\n[commands]\nas_command3=custom-shot\nas_run_command3_key=<Shift>Print\n')
        btop = self.config / 'btop/btop.conf'
        btop.parent.mkdir()
        btop.write_text('graph_symbol = "braille"\n')
        migration.migrate(self.config)
        updated = migration.read_ini(profile)
        self.assertEqual(updated['decoration']['as_command'], 'emerald --replace')
        self.assertEqual(updated['screenshot']['as_initiate_button'], '<Alt>Button2')
        self.assertEqual(updated['commands']['as_command0'], 'spaced-hotkey-action voxa')
        self.assertEqual(updated['commands']['as_command3'], 'custom-shot')
        self.assertEqual(btop.read_text(), 'graph_symbol = "braille"\n')

    def test_broken_configuration_is_preserved_and_retried(self):
        mime = self.config / 'mimeapps.list'
        mime.write_text('not an ini file\n')
        self.assertFalse(migration.migrate(self.config))
        self.assertEqual(mime.read_text(), 'not an ini file\n')
        self.assertFalse((self.config / 'spaced/desktop-migration-9.26-v1').exists())

    def test_script_types_open_in_pluma_without_replacing_a_choice(self):
        # Issue #182: Pluma was never retained for bash and Python files
        # because those MIME types were not declared at all.
        mime = self.config / 'mimeapps.list'
        mime.write_text('[Default Applications]\ntext/x-python=custom-ide.desktop\n')
        migration.migrate(self.config)
        defaults = migration.read_ini(mime)['Default Applications']
        self.assertEqual(defaults['text/x-python'], 'custom-ide.desktop')
        for mime_type in ('text/x-python3', 'text/x-sh', 'application/x-sh',
                          'text/x-shellscript', 'application/x-shellscript',
                          'text/x-perl', 'application/x-perl', 'text/plain'):
            self.assertEqual(defaults[mime_type], 'pluma.desktop', mime_type)

    def test_menu_editor_migration_uses_the_installed_mozo_launcher(self):
        for old_launcher in ('menulibre.desktop', 'alacarte.desktop'):
            with self.subTest(old_launcher=old_launcher):
                menu = self.config / 'menus/mate-applications.menu'
                menu.parent.mkdir(parents=True, exist_ok=True)
                menu.write_text(
                    f'<Layout>\n<Filename>{old_launcher}</Filename>\n</Layout>\n')
                migration.migrate(self.config)
                self.assertEqual(
                    menu.read_text().count('<Filename>mozo.desktop</Filename>'), 1)
                self.assertNotIn(old_launcher, menu.read_text())
                before = menu.read_bytes()
                migration.migrate(self.config)
                self.assertEqual(menu.read_bytes(), before)

    def test_mate_specific_defaults_are_migrated(self):
        mime = self.config / 'mate-mimeapps.list'
        mime.write_text('[Default Applications]\nimage/png=firefox.desktop\nimage/tiff=gimp.desktop\n')
        migration.migrate(self.config)
        defaults = migration.read_ini(mime)['Default Applications']
        self.assertEqual(defaults['image/png'], 'eom.desktop')
        self.assertEqual(defaults['image/tiff'], 'gimp.desktop')

    def test_mate_defaults_inherit_explicit_generic_choices(self):
        generic = self.config / 'mimeapps.list'
        generic.write_text('[Default Applications]\nimage/png=gimp.desktop\ntext/x-python=custom-ide.desktop\n')
        mate = self.config / 'mate-mimeapps.list'
        mate.write_text('[Default Applications]\n')
        migration.migrate(self.config)
        defaults = migration.read_ini(mate)['Default Applications']
        self.assertNotIn('image/png', defaults)
        self.assertNotIn('text/x-python', defaults)

    def test_compiz_focus_plugin_is_replaced_by_core_prevention_match(self):
        # Issue #234: 9.26.4 profiles enabled a "focus" plug-in Compiz 0.8 lacks.
        profile = self.config / 'compiz/compizconfig/Default.ini'
        profile.parent.mkdir(parents=True)
        profile.write_text('[core]\nas_active_plugins=core;ccp;focuspoll;focus;rotate;\n'
                           '[focus]\ns0_focus_stealing_prevention=false\n')
        state = self.config / 'spaced'
        state.mkdir()
        (state / 'desktop-migration-9.26.2-v1').write_text('9.26.2\n')
        migration.migrate(self.config)
        updated = migration.read_ini(profile)
        self.assertEqual(updated['core']['as_active_plugins'],
                         'core;ccp;focuspoll;rotate;firepaint;thumbnail;grid;')
        self.assertFalse(updated.has_section('focus'))
        self.assertEqual(updated['core']['s0_focus_prevention_match'], '!(class=Nm-applet)')
        before = profile.read_bytes()
        migration.migrate(self.config)
        self.assertEqual(profile.read_bytes(), before)

    def test_custom_compiz_focus_prevention_match_survives(self):
        profile = self.config / 'compiz/compizconfig/Default.ini'
        profile.parent.mkdir(parents=True)
        profile.write_text('[core]\nas_active_plugins=core;ccp;\ns0_focus_prevention_match=class=Firefox\n')
        original = profile.read_text()
        migration.migrate_compiz_focus(profile)
        self.assertEqual(profile.read_text(), original)

    def test_default_hotkeys_use_free_slots_and_preserve_user_keys(self):
        profile = self.config / 'compiz/compizconfig/Default.ini'
        profile.parent.mkdir(parents=True)
        profile.write_text('[commands]\nas_command0=custom\nas_run_command0_key=<Control><Alt>v\n'
                           'as_command2=another\nas_run_command2_key=<Control>F8\n')
        migration.migrate_default_hotkeys(profile)
        commands = migration.read_ini(profile)['commands']
        self.assertEqual(commands['as_command0'], 'custom')
        self.assertEqual(commands['as_command2'], 'another')
        self.assertNotIn('spaced-hotkey-action voxa', commands.values())
        for action in ('close-window', 'mute', 'lock', 'mute-calc', 'shortcuts', 'sound'):
            self.assertIn(f'spaced-hotkey-action {action}', commands.values())
        before = profile.read_bytes()
        migration.migrate_default_hotkeys(profile)
        self.assertEqual(profile.read_bytes(), before)

    def test_firepaint_defaults_are_added_to_an_empty_profile(self):
        # Issue #353: an account still on Compiz's firepaint defaults gets the Spaced ones.
        profile = self.config / 'compiz/compizconfig/Default.ini'
        profile.parent.mkdir(parents=True)
        profile.write_text('')
        migration.migrate_firepaint(profile)
        updated = migration.read_ini(profile)
        for key, value in (('s0_fire_size', '3.000000'), ('s0_fire_color', '#ffffffff'),
                           ('s0_fire_life', '0.800000'), ('s0_bg_brightness', '80'),
                           ('s0_num_particles', '4000'), ('as_clear_button', '<Shift><Super>Button3')):
            self.assertEqual(updated['firepaint'][key], value)

    def test_firepaint_keeps_a_size_the_user_chose(self):
        # Issue #353: a value the user picked is never overwritten.
        profile = self.config / 'compiz/compizconfig/Default.ini'
        profile.parent.mkdir(parents=True)
        profile.write_text('[firepaint]\ns0_fire_size = 9.000000\n')
        migration.migrate_firepaint(profile)
        updated = migration.read_ini(profile)
        self.assertEqual(updated['firepaint']['s0_fire_size'], '9.000000')
        for key, value in (('s0_fire_color', '#ffffffff'), ('s0_fire_life', '0.800000'),
                           ('s0_bg_brightness', '80'), ('s0_num_particles', '4000'),
                           ('as_clear_button', '<Shift><Super>Button3')):
            self.assertEqual(updated['firepaint'][key], value)

    def test_firepaint_is_activated_for_an_existing_profile(self):
        # Issue #419: 10.26 wrote firepaint settings but never loaded the plug-in.
        profile = self.config / 'compiz/compizconfig/Default.ini'
        profile.parent.mkdir(parents=True)
        profile.write_text(
            '[core]\nas_active_plugins=core;ccp;commands;workarounds;cube;\n')
        migration.migrate_firepaint(profile)
        plugins = migration.read_ini(profile)['core']['as_active_plugins'].split(';')
        self.assertEqual(plugins, [
            'core', 'ccp', 'commands', 'firepaint', 'workarounds', 'cube', ''])

    def test_firepaint_activation_is_idempotent(self):
        profile = self.config / 'compiz/compizconfig/Default.ini'
        profile.parent.mkdir(parents=True)
        profile.write_text(
            '[core]\nas_active_plugins=core;firepaint;workarounds;\n'
            '[firepaint]\ns0_fire_size=3.000000\n')
        migration.migrate_firepaint(profile)
        first = profile.read_bytes()
        migration.migrate_firepaint(profile)
        self.assertEqual(profile.read_bytes(), first)
        self.assertEqual(
            migration.read_ini(profile)['core']['as_active_plugins'].split(';').count('firepaint'), 1)

    def test_firepaint_defaults_apply_once_and_never_overwrite(self):
        # Issue #353: the firepaint defaults are gated by their own marker.
        profile = self.config / 'compiz/compizconfig/Default.ini'
        profile.parent.mkdir(parents=True)
        profile.write_text('')
        state = self.config / 'spaced'
        state.mkdir()
        (state / 'desktop-migration-10.26-v1').write_text('10.26\n')
        migration.migrate(self.config)
        updated = migration.read_ini(profile)
        for key in ('s0_fire_size', 's0_fire_color', 's0_fire_life',
                    's0_bg_brightness', 's0_num_particles', 'as_clear_button'):
            self.assertIn(key, updated['firepaint'])
        marker = state / 'desktop-migration-11.26.2-firepaint-v2'
        self.assertTrue(marker.exists())
        marker_mtime = marker.stat().st_mtime_ns
        before = (profile.read_bytes(), profile.stat().st_mtime_ns)
        migration.migrate(self.config)
        self.assertEqual((profile.read_bytes(), profile.stat().st_mtime_ns), before)
        self.assertEqual(marker.stat().st_mtime_ns, marker_mtime)

    def test_window_previews_are_enabled_for_an_existing_profile(self):
        # Issue #350: CCSM's Window Previews plug-in fixes stale taskbar images.
        profile = self.config / 'compiz/compizconfig/Default.ini'
        profile.parent.mkdir(parents=True)
        profile.write_text('[core]\nas_active_plugins=core;ccp;svg;workarounds;cube;\n')
        migration.migrate_window_previews(profile)
        plugins = migration.read_ini(profile)['core']['as_active_plugins'].split(';')
        self.assertEqual(plugins, ['core', 'ccp', 'svg', 'thumbnail',
                                   'workarounds', 'cube', ''])

    def test_window_preview_migration_is_idempotent(self):
        profile = self.config / 'compiz/compizconfig/Default.ini'
        profile.parent.mkdir(parents=True)
        profile.write_text('[core]\nas_active_plugins=core;thumbnail;workarounds;\n')
        original = profile.read_bytes()
        migration.migrate_window_previews(profile)
        self.assertEqual(profile.read_bytes(), original)

    def test_skel_compiz_profile_needs_no_focus_migration(self):
        skel = ROOT / 'overlays/etc/skel/.config/compiz/compizconfig/Default.ini'
        profile = self.config / 'Default.ini'
        profile.write_bytes(skel.read_bytes())
        migration.migrate_compiz_focus(profile)
        self.assertEqual(profile.read_bytes(), skel.read_bytes())

    def test_skel_compiz_profile_needs_no_window_preview_migration(self):
        skel = ROOT / 'overlays/etc/skel/.config/compiz/compizconfig/Default.ini'
        profile = self.config / 'Default.ini'
        profile.write_bytes(skel.read_bytes())
        migration.migrate_window_previews(profile)
        self.assertEqual(profile.read_bytes(), skel.read_bytes())

    def test_v1_inserted_mate_defaults_are_removed(self):
        generic = self.config / 'mimeapps.list'
        generic.write_text('[Default Applications]\nimage/png=gimp.desktop\ntext/x-python=custom-ide.desktop\n')
        mate = self.config / 'mate-mimeapps.list'
        mate.write_text('[Default Applications]\nimage/png=eom.desktop\ntext/x-python=pluma.desktop\nimage/tiff=eom.desktop\n')
        mate.with_name('mate-mimeapps.list.pre-9.26.1').write_text(
            '[Default Applications]\nimage/tiff=eom.desktop\n')
        state = self.config / 'spaced'
        state.mkdir()
        (state / 'desktop-migration-9.26.1-v1').write_text('9.26.1\n')
        migration.migrate(self.config)
        defaults = migration.read_ini(mate)['Default Applications']
        self.assertNotIn('image/png', defaults)
        self.assertNotIn('text/x-python', defaults)
        self.assertEqual(defaults['image/tiff'], 'eom.desktop')

    def test_spaced_product_names_are_added_to_personal_dictionary(self):
        dictionary = self.config / 'enchant/en_US.dic'
        dictionary.parent.mkdir(parents=True)
        dictionary.write_text('MyExistingWord\n')
        # A completed older desktop migration must not suppress this newer,
        # independent migration for issue #333.
        marker = self.config / 'spaced/desktop-migration-9.26.4-v1'
        marker.parent.mkdir()
        marker.write_text('10.26.4\n')
        migration.migrate(self.config)
        self.assertEqual(dictionary.read_text().splitlines(),
                         ['MyExistingWord', 'Compiz', 'Spaced'])
        self.assertFalse(
            dictionary.with_name(dictionary.name + '.pre-9.26.2').exists())
        before = (dictionary.read_bytes(), dictionary.stat().st_mtime_ns)
        migration.migrate(self.config)
        self.assertEqual((dictionary.read_bytes(), dictionary.stat().st_mtime_ns),
                         before)


class SessionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.state = Path(self.temp.name)
        self.fakebin = self.state / 'bin'
        self.fakebin.mkdir()
        self.env = dict(os.environ, HOME=str(self.state),
                        XDG_CONFIG_HOME=str(self.state / '.config'),
                        XDG_RUNTIME_DIR=str(self.state),
                        DISPLAY=':spaced-test', TEST_STATE=str(self.state),
                        PATH=str(self.fakebin) + os.pathsep + os.environ['PATH'])
        self.command('logger', 'printf "%s\\n" "$*" >> "$TEST_STATE/logger-calls"')
        # xprop answers the window-manager queries from TEST_STATE files; every
        # other call keeps the plain exit-status default so existing tests are
        # unaffected.
        self.command('xprop', '''case "$*" in
  "-root _NET_SUPPORTING_WM_CHECK")
    cat "$TEST_STATE/wm-check" 2>/dev/null || echo "_NET_SUPPORTING_WM_CHECK:  not found."
    ;;
  "-root")
    exit "${XPROP_STATUS:-0}"
    ;;
  -id*)
    case "$*" in
      *_NET_WM_NAME) cat "$TEST_STATE/wm-name" 2>/dev/null || echo "_NET_WM_NAME:  not found." ;;
      *WM_CLASS) cat "$TEST_STATE/wm-class" 2>/dev/null || echo "WM_CLASS:  not found." ;;
    esac
    ;;
esac
exit "${XPROP_STATUS:-0}"''')
        self.command('glxinfo', "printf 'direct rendering: Yes\\nOpenGL renderer string: test\\n'")
        self.command('sleep', 'printf "%s\\n" "$1" >> "$TEST_STATE/delays"')

    def command(self, name, body):
        path = self.fakebin / name
        path.write_text('#!/bin/bash\n' + body + '\n')
        path.chmod(0o755)

    def crash_program(self, name, failures):
        self.command(name, 'n=$(cat "$TEST_STATE/count" 2>/dev/null || echo 0)\n'
                           'n=$((n+1))\necho "$n" > "$TEST_STATE/count"\n'
                           f'[ "$n" -gt {failures} ] && exit 0\nexit 139')

    def run_helper(self, name, args=()):
        return subprocess.run([str(BIN / name), *args], env=self.env, capture_output=True, text=True, timeout=5)

    def run_display_transition(self, prev, new):
        return self.run_helper('spaced-display-repair',
                               args=['--screensaver-transition', str(prev), str(new)])

    def test_compiz_recovers_with_capped_backoff(self):
        # The final clean exit must be a real handover: a clean exit with no
        # window manager now restarts Compiz instead of ending the session.
        (self.state / 'wm-check').write_text('_NET_SUPPORTING_WM_CHECK(WINDOW): window id # 0xabc\n')
        (self.state / 'wm-name').write_text('_NET_WM_NAME(UTF8_STRING) = "marco"\n')
        self.crash_program('compiz', 7)
        self.assertEqual(self.run_helper('spaced-window-manager').returncode, 0)
        self.assertEqual((self.state / 'count').read_text().strip(), '8')
        self.assertEqual((self.state / 'delays').read_text().splitlines(), ['1', '2', '4', '8', '16', '30', '30'])

    def test_decorator_crash_recovers_without_restarting_compiz(self):
        self.crash_program('gtk-window-decorator', 1)
        self.assertEqual(self.run_helper('spaced-window-decorator').returncode, 0)
        self.assertEqual((self.state / 'count').read_text().strip(), '2')

    def test_x_server_exit_does_not_respawn(self):
        for helper, binary in [('spaced-window-manager', 'compiz'), ('spaced-window-decorator', 'gtk-window-decorator')]:
            with self.subTest(helper=helper):
                (self.state / 'count').unlink(missing_ok=True)
                self.crash_program(binary, 9)
                self.env['XPROP_STATUS'] = '1'
                self.assertEqual(self.run_helper(helper).returncode, 139)
                self.assertEqual((self.state / 'count').read_text().strip(), '1')
                self.assertFalse((self.state / 'delays').exists())

    def test_refresh_only_replaces_the_requested_displays_child(self):
        self.command('gtk-window-decorator',
                     'echo "$DISPLAY $$" >> "$TEST_STATE/starts"\n'
                     'trap "exit 0" TERM\nwhile :; do /bin/sleep 0.05; done')
        starts = self.state / 'starts'

        def wait_for(count):
            for _ in range(100):
                if starts.exists() and len(starts.read_text().splitlines()) >= count:
                    return
                time.sleep(0.03)
            self.fail('missing decorator start')

        processes = []
        try:
            for display in (self.env['DISPLAY'], ':other'):
                processes.append(subprocess.Popen([str(BIN / 'spaced-window-decorator')],
                                                  env=dict(self.env, DISPLAY=display)))
                wait_for(len(processes))
            self.assertEqual(self.run_helper('spaced-window-decorator', ['--refresh']).returncode, 0)
            wait_for(3)
            self.assertEqual([line.split()[0] for line in starts.read_text().splitlines()],
                             [self.env['DISPLAY'], ':other', self.env['DISPLAY']])
            self.assertFalse((self.state / 'delays').exists())
        finally:
            for proc in processes:
                proc.terminate()
                proc.wait(timeout=3)

    def test_clean_compiz_exit_with_no_window_manager_restarts(self):
        # A clean Compiz exit while X stays up and no other manager owns the
        # root is not a logout: MATE never respawns a required component that
        # exits 0, so the launcher must restart Compiz, not leave the desktop
        # unmanaged. The second start hands over to a replacement so the loop
        # ends instead of spinning.
        self.command('compiz', 'n=$(cat "$TEST_STATE/count" 2>/dev/null || echo 0)\n'
                               'n=$((n+1))\necho "$n" > "$TEST_STATE/count"\n'
                               'if [ "$n" -ge 2 ]; then\n'
                               '    echo "_NET_SUPPORTING_WM_CHECK(WINDOW): window id # 0xabc" > "$TEST_STATE/wm-check"\n'
                               '    echo \'_NET_WM_NAME(UTF8_STRING) = "marco"\' > "$TEST_STATE/wm-name"\n'
                               'fi\n'
                               'exit 0')
        self.assertEqual(self.run_helper('spaced-window-manager').returncode, 0)
        self.assertEqual((self.state / 'count').read_text().strip(), '2')
        self.assertEqual((self.state / 'delays').read_text().splitlines(), ['1'])
        logger = (self.state / 'logger-calls').read_text()
        self.assertIn('Compiz exited with status 0 with no window manager; restarting in 1s', logger)

    def test_clean_compiz_exit_with_a_replacement_manager_exits(self):
        self.crash_program('compiz', 0)
        (self.state / 'wm-check').write_text('_NET_SUPPORTING_WM_CHECK(WINDOW): window id # 0xabc\n')
        (self.state / 'wm-name').write_text('_NET_WM_NAME(UTF8_STRING) = "marco"\n')
        self.assertEqual(self.run_helper('spaced-window-manager').returncode, 0)
        self.assertEqual((self.state / 'count').read_text().strip(), '1')
        self.assertFalse((self.state / 'delays').exists())
        logger = (self.state / 'logger-calls').read_text()
        self.assertIn('marco replaced it', logger)
        self.assertNotIn('restarting', logger)

    def test_clean_compiz_exit_after_x_closed_does_not_restart(self):
        self.crash_program('compiz', 0)
        self.env['XPROP_STATUS'] = '1'
        self.assertEqual(self.run_helper('spaced-window-manager').returncode, 0)
        self.assertEqual((self.state / 'count').read_text().strip(), '1')
        self.assertFalse((self.state / 'delays').exists())
        self.assertIn('Compiz exited with status 0 after X closed',
                      (self.state / 'logger-calls').read_text())

    def test_clean_decorator_replacement_does_not_restart(self):
        self.crash_program('gtk-window-decorator', 0)
        self.assertEqual(self.run_helper('spaced-window-decorator').returncode, 0)
        self.assertEqual((self.state / 'count').read_text().strip(), '1')
        self.assertFalse((self.state / 'delays').exists())

    def test_display_repair_preserves_modes_and_disabled_dpms(self):
        # Two active 4K outputs with multiple refresh rates and non-row positions;
        # connected but disabled output and a disconnected output must stay off.
        (self.state / 'xrandr').write_text('''Screen 0: minimum 8 x 8, current 7680 x 4320, maximum 16384 x 16384
DP-0 connected primary 3840x2160+0+2160 (normal left inverted right x axis y axis)
    underscan: on
    underscan hborder: 25
    underscan vborder: 18
    Broadcast RGB: Automatic
   3840x2160 60.00 + 59.94* 30.00
DP-1 connected 3840x2160+3840+0 (normal left inverted right x axis y axis)
    underscan: off
    underscan hborder: 0
    underscan vborder: 0
   3840x2160 60.00 + 30.00*
HDMI-1 connected (normal left inverted right x axis y axis)
    underscan: on
HDMI-2 disconnected (normal left inverted right x axis y axis)
    underscan: on
''')
        self.command('xrandr', 'if [ "$*" = --prop ]; then cat "$TEST_STATE/xrandr"; else printf "%s\\n" "$*" >> "$TEST_STATE/display-writes"; fi')
        self.command('xset', 'printf "%s\\n" "$*" >> "$TEST_STATE/power-writes"')
        self.fake_power_manager('1800')
        self.assertEqual(self.run_helper('spaced-display-repair').returncode, 0)
        self.assertEqual((self.state / 'display-writes').read_text().splitlines(), [
            '--output DP-0 --set underscan off', '--output DP-0 --set underscan hborder 0',
            '--output DP-0 --set underscan vborder 0'])
        # A real timeout leaves the schedule to mate-power-manager. Forcing the
        # outputs back on here would override the user's Power Management choice.
        self.assertEqual((self.state / 'power-writes').read_text().splitlines(), ['+dpms'])

    def fake_power_manager(self, timeout, mains_online=None):
        """Stand in for MATE's power schema and, optionally, an AC adapter."""
        self.command('gsettings',
                     'case "$1" in\n'
                     '  list-schemas) echo org.mate.power-manager ;;\n'
                     f'  get) echo "uint32 {timeout}" ;;\n'
                     'esac')
        if mains_online is not None:
            supply = self.state / 'power_supply' / 'AC0'
            supply.mkdir(parents=True, exist_ok=True)
            (supply / 'type').write_text('Mains\n')
            (supply / 'online').write_text(f'{mains_online}\n')

    def test_never_turn_off_display_disables_the_x_server_defaults(self):
        # Issue #178: MATE writes 0 for "Never" and then simply stops
        # programming a timeout, leaving the X server's own DPMS and blanking
        # defaults to power the monitors down anyway.
        (self.state / 'xrandr').write_text('Screen 0: current 1920 x 1080\n'
                                           'DP-0 connected primary 1920x1080+0+0\n')
        self.command('xrandr', 'if [ "$*" = --prop ]; then cat "$TEST_STATE/xrandr"; else exit 0; fi')
        self.command('xset', 'printf "%s\\n" "$*" >> "$TEST_STATE/power-writes"')
        self.fake_power_manager('0')
        self.assertEqual(self.run_helper('spaced-display-repair').returncode, 0)
        self.assertEqual((self.state / 'power-writes').read_text().splitlines(),
                         ['-dpms', 's off', 's noblank'])

    def fake_desktop_settings(self, timeout, screensaver=None):
        """MATE's power schema, and optionally the screensaver schema too."""
        schemas = ['org.mate.power-manager']
        if screensaver is not None:
            schemas.append('org.mate.screensaver')
        self.command('gsettings',
                     'case "$1" in\n'
                     '  list-schemas) printf "%s\\n" ' + ' '.join(schemas) + ' ;;\n'
                     '  get)\n'
                     '    case "$2" in\n'
                     '      org.mate.screensaver) cat "$TEST_STATE/screensaver-value" ;;\n'
                     f'      *) echo "uint32 {timeout}" ;;\n'
                     '    esac ;;\n'
                     '  set)\n'
                     '    printf "%s %s %s\\n" "$2" "$3" "$4" >> "$TEST_STATE/settings-writes"\n'
                     '    printf "%s\\n" "$4" > "$TEST_STATE/screensaver-value" ;;\n'
                     'esac')
        if screensaver is not None:
            (self.state / 'screensaver-value').write_text(f'{screensaver}\n')

    def stub_display(self):
        (self.state / 'xrandr').write_text('Screen 0: current 1920 x 1080\n'
                                           'DP-0 connected primary 1920x1080+0+0\n')
        self.command('xrandr', 'if [ "$*" = --prop ]; then cat "$TEST_STATE/xrandr"; else exit 0; fi')
        self.command('xset', 'exit 0')

    def settings_writes(self):
        path = self.state / 'settings-writes'
        return path.read_text().splitlines() if path.exists() else []

    def test_never_also_stops_the_screensaver_from_blanking(self):
        # Issue #189: "Never" was honoured by mate-power-manager, which simply
        # never blanks without a timeout, but mate-screensaver activates on
        # org.mate.session's own idle-delay -- five minutes by default -- and
        # blanked the screen anyway. Power Preferences cannot reach that key,
        # so the timeout -> Never transition has to suppress it here.
        self.stub_display()
        self.fake_desktop_settings('0', screensaver='true')
        self.assertEqual(self.run_display_transition(1800, 0).returncode, 0)
        self.assertEqual(self.settings_writes(),
                         ['org.mate.screensaver idle-activation-enabled false'])

    def test_startup_with_never_leaves_user_idle_choice_alone(self):
        # Issue #219: the login/periodic run must never flip the checkbox,
        # so a user with display sleep Never who ticks the box keeps it.
        self.stub_display()
        self.fake_desktop_settings('0', screensaver='true')
        self.assertEqual(self.run_helper('spaced-display-repair').returncode, 0)
        self.assertEqual(self.settings_writes(), [])

    def test_choosing_a_timeout_restores_the_user_screensaver_choice(self):
        self.stub_display()
        self.fake_desktop_settings('0', screensaver='true')
        self.assertEqual(self.run_display_transition(1800, 0).returncode, 0)
        # The same session now picks a real timeout again.
        self.fake_desktop_settings('1800', screensaver='false')
        self.assertEqual(self.run_display_transition(0, 1800).returncode, 0)
        self.assertEqual(self.settings_writes(), [
            'org.mate.screensaver idle-activation-enabled false',
            'org.mate.screensaver idle-activation-enabled true'])

    def test_a_screensaver_the_user_switched_off_is_never_switched_back_on(self):
        # Nothing was suspended, so there is nothing to restore. Turning the
        # screensaver on here would enable a lock the user had disabled.
        self.stub_display()
        self.fake_desktop_settings('0', screensaver='false')
        self.assertEqual(self.run_display_transition(1800, 0).returncode, 0)
        self.fake_desktop_settings('1800', screensaver='false')
        self.assertEqual(self.run_display_transition(0, 1800).returncode, 0)
        self.assertEqual(self.settings_writes(), [])

    def test_a_desktop_without_the_screensaver_schema_is_left_alone(self):
        self.stub_display()
        self.fake_desktop_settings('0')
        self.assertEqual(self.run_helper('spaced-display-repair').returncode, 0)
        self.assertEqual(self.settings_writes(), [])

    def test_audio_state_is_saved_once_per_burst_of_events(self):
        # Dragging the volume slider emits a stream of sink events. Saving on
        # each one spawned three pactl processes per event; the helper now
        # coalesces a burst into a single save.
        pactl = self.fakebin / 'pactl'
        pactl.write_text(
            "#!/bin/bash\n"
            "case \"$1\" in\n"
            "  info) exit 0 ;;\n"
            "  get-default-sink) echo spaced-test-sink ;;\n"
            "  get-sink-volume)\n"
            "    echo 'Volume: front-left: 32768 /  50% / -18.06 dB'\n"
            "    echo saved >> \"$TEST_STATE/volume-reads\" ;;\n"
            "  get-sink-mute) echo 'Mute: no' ;;\n"
            "  subscribe)\n"
            "    for i in 1 2 3 4 5 6 7 8 9 10; do\n"
            "      echo \"Event 'change' on sink #0\"\n"
            "    done ;;\n"
            "esac\n")
        pactl.chmod(0o755)
        env = dict(self.env, XDG_CONFIG_HOME=str(self.state / 'config'))
        result = subprocess.run([str(BIN / 'spaced-audio-restore')], env=env,
                                capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            (self.state / 'config' / 'spaced' / 'audio-state').read_text().split(),
            ['50', 'no', 'spaced-test-sink'])
        # One read for the initial state and one for the settled burst, rather
        # than one per event.
        self.assertEqual(len((self.state / 'volume-reads').read_text().split()), 3)

    def test_display_power_policy_is_skipped_without_the_mate_schema(self):
        (self.state / 'xrandr').write_text('DP-0 connected primary 1920x1080+0+0\n')
        self.command('xrandr', 'if [ "$*" = --prop ]; then cat "$TEST_STATE/xrandr"; else exit 0; fi')
        self.command('xset', 'printf "%s\\n" "$*" >> "$TEST_STATE/power-writes"')
        self.command('gsettings', 'case "$1" in list-schemas) echo org.example.other ;; esac')
        self.assertEqual(self.run_helper('spaced-display-repair').returncode, 0)
        self.assertFalse((self.state / 'power-writes').exists())


class DesktopIconTests(unittest.TestCase):
    """Issue #184: desktop icons saved against a monitor that no longer exists."""

    LAYOUT = ('Screen 0: minimum 8 x 8, current 5760 x 1080, maximum 16384 x 16384\n'
              'DP-0 connected primary 1920x1080+0+0 (normal left inverted right)\n'
              '   1920x1080 60.00*+\n'
              'DP-1 connected 1920x1080+1920+0 (normal left inverted right)\n'
              '   1920x1080 60.00*+\n'
              'HDMI-1 connected (normal left inverted right)\n'
              'HDMI-2 disconnected (normal left inverted right)\n')

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.state = Path(self.temp.name)
        self.fakebin = self.state / 'bin'
        self.fakebin.mkdir()
        self.config = self.state / '.config'
        (self.config / 'caja').mkdir(parents=True)
        self.desktop = self.state / 'Desktop'
        self.desktop.mkdir()
        self.env = dict(os.environ, HOME=str(self.state), DISPLAY=':spaced-test',
                        XDG_CONFIG_HOME=str(self.config), XDG_DESKTOP_DIR=str(self.desktop),
                        TEST_STATE=str(self.state),
                        PATH=str(self.fakebin) + os.pathsep + os.environ['PATH'])
        self.command('xrandr', 'cat "$TEST_STATE/xrandr"')
        self.command('xprop', 'exit 1')
        (self.state / 'xrandr').write_text(self.LAYOUT)

    def command(self, name, body):
        path = self.fakebin / name
        path.write_text('#!/bin/bash\n' + body + '\n')
        path.chmod(0o755)

    def run_repair(self):
        return subprocess.run([str(BIN / 'spaced-desktop-icon-repair')], env=self.env,
                              capture_output=True, text=True, timeout=20)

    def metadata(self, text):
        path = self.config / 'caja' / 'desktop-metadata'
        path.write_text(text)
        return path

    def gio_batch_stub(self, stranded='Public on nas'):
        # Emulates the real gio batch output (glib 2.90): one "uri:" block
        # per queried file, the metadata attribute line under "attributes:",
        # and the set subcommand recorded for the writes.
        return (
            'if [ "$1" = info ]; then\n'
            '  shift\n'
            '  [ "${1-}" = -a ] && shift 2\n'
            '  for file in "$@"; do\n'
            '    printf "uri: file://%s\\n" "$file"\n'
            '    echo "attributes:"\n'
            '    case "$file" in\n'
            f'      *"{stranded}"*) printf "  metadata::caja-icon-position: 9000,4000\\n" ;;\n'
            '      *) printf "  metadata::caja-icon-position: 100,200\\n" ;;\n'
            '    esac\n'
            '  done\n'
            'else\n'
            '  printf "%s\\n" "$*" >> "$TEST_STATE/gio-writes"\n'
            'fi')

    def test_login_repair_finishes_before_caja_desktop_phase(self):
        pre_caja = (ROOT / 'overlays/etc/xdg/autostart/'
                    'spaced-desktop-icon-repair-before-caja.desktop').read_text()
        watcher = (ROOT / 'overlays/etc/xdg/autostart/'
                   'spaced-desktop-icon-repair.desktop').read_text()
        self.assertIn('Exec=/usr/local/bin/spaced-desktop-icon-repair\n', pre_caja)
        self.assertNotIn('--watch', pre_caja)
        self.assertIn('X-MATE-Autostart-Phase=Panel', pre_caja)
        self.assertIn('Exec=/usr/local/bin/spaced-desktop-icon-repair --watch', watcher)
        self.assertIn('X-MATE-Autostart-Phase=Applications', watcher)

    def test_offscreen_volume_positions_are_cleared_and_others_kept(self):
        path = self.metadata(
            '[smb:__nas__public]\ncaja-icon-position=7400,2600\n'
            '[smb:__nas__media]\ncaja-icon-position=64,120\n'
            '[trash]\ncaja-icon-position=3000,900\n')
        result = self.run_repair()
        self.assertEqual(result.returncode, 0, result.stderr)
        parser = configparser.ConfigParser(interpolation=None, strict=False)
        parser.optionxform = str
        parser.read_string(path.read_text())
        self.assertNotIn('caja-icon-position', parser['smb:__nas__public'])
        self.assertEqual(parser['smb:__nas__media']['caja-icon-position'], '64,120')
        self.assertEqual(parser['trash']['caja-icon-position'], '3000,900')
        self.assertIn('smb:__nas__public', result.stdout)

    def test_a_desktop_that_is_entirely_on_screen_is_left_alone(self):
        path = self.metadata('[smb:__nas__public]\ncaja-icon-position=64,120\n')
        before = (path.read_bytes(), path.stat().st_mtime_ns)
        result = self.run_repair()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((path.read_bytes(), path.stat().st_mtime_ns), before)
        self.assertEqual(result.stdout, '')

    def test_positions_reserved_for_the_top_panel_are_reflowed(self):
        self.command(
            'xprop',
            'printf "%s\\n" '
            '"_NET_CURRENT_DESKTOP(CARDINAL) = 0" '
            '"_NET_WORKAREA(CARDINAL) = 0, 30, 3840, 1050"')
        path = self.metadata(
            '[under-panel]\ncaja-icon-position=8,8\n'
            '[visible]\ncaja-icon-position=64,120\n')
        result = self.run_repair()
        self.assertEqual(result.returncode, 0, result.stderr)
        parser = configparser.ConfigParser(interpolation=None, strict=False)
        parser.optionxform = str
        parser.read_string(path.read_text())
        self.assertNotIn('caja-icon-position', parser['under-panel'])
        self.assertEqual(parser['visible']['caja-icon-position'], '64,120')
        self.assertIn('under-panel', result.stdout)

    def test_work_area_for_the_current_desktop_is_selected(self):
        self.command(
            'xprop',
            'printf "%s\\n" '
            '"_NET_CURRENT_DESKTOP(CARDINAL) = 1" '
            '"_NET_WORKAREA(CARDINAL) = 0, 0, 3840, 1080, 0, 44, 3840, 1036"')
        path = self.metadata('[under-panel]\ncaja-icon-position=8,30\n')
        result = self.run_repair()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn('caja-icon-position', path.read_text())

    def test_unreadable_layout_makes_the_repair_do_nothing(self):
        self.command('xrandr', 'exit 1')
        path = self.metadata('[smb:__nas__public]\ncaja-icon-position=7400,2600\n')
        before = path.read_bytes()
        self.assertEqual(self.run_repair().returncode, 0)
        self.assertEqual(path.read_bytes(), before)

    def test_stranded_file_icon_positions_are_unset_through_gio(self):
        (self.desktop / 'Public on nas').write_text('')
        (self.desktop / 'Notes.txt').write_text('')
        self.command('gio', self.gio_batch_stub())
        result = self.run_repair()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.state / 'gio-writes').read_text().splitlines(),
                         [f'set -t unset {self.desktop}/Public on nas '
                          'metadata::caja-icon-position'])

    def test_custom_xdg_desktop_directory_is_used_without_environment_override(self):
        custom_desktop = self.state / 'Arbeitsfläche'
        custom_desktop.mkdir()
        (self.config / 'user-dirs.dirs').write_text(
            'XDG_DESKTOP_DIR="$HOME/Arbeitsfläche"\n')
        (custom_desktop / 'Public on nas').write_text('')
        environment = dict(self.env)
        environment.pop('XDG_DESKTOP_DIR')
        self.command('gio', self.gio_batch_stub())
        result = subprocess.run([str(BIN / 'spaced-desktop-icon-repair')], env=environment,
                                capture_output=True, text=True, timeout=20)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            (self.state / 'gio-writes').read_text().splitlines(),
            [f'set -t unset {custom_desktop}/Public on nas metadata::caja-icon-position'])


class DesktopIconRepairLoginCostTests(unittest.TestCase):
    """Audit a02-3: the login repair must not fork one gio per icon, and the
    watcher must not repeat the pre-Caja pass at every login."""

    LAYOUT = ('Screen 0: minimum 8 x 8, current 1920 x 1080, maximum 16384 x 16384\n'
              'DP-0 connected primary 1920x1080+0+0 (normal left inverted right)\n'
              '   1920x1080 60.00*+\n')

    # Emulates the real gio 2.90 batch output: one "uri:" block per queried
    # file, the metadata attribute line under "attributes:", and the set
    # subcommand recorded for the writes. A file whose metadata was unset is
    # remembered, so a later query reports it without the attribute (the way
    # the real gio does), and the watcher's own write does not re-trigger it.
    GIO_STUB = (
        'printf "%s\\n" "$*" >> "$TEST_STATE/gio-calls"\n'
        'if [ "$1" = info ]; then\n'
        '  shift\n'
        '  [ "${1-}" = -a ] && shift 2\n'
        '  for file in "$@"; do\n'
        '    printf "uri: file://%s\\n" "$file"\n'
        '    if grep -qxF "$file" "$TEST_STATE/gio-unset" 2>/dev/null; then\n'
        '      continue\n'
        '    fi\n'
        '    echo "attributes:"\n'
        '    case "$file" in\n'
        '      *stranded*) printf "  metadata::caja-icon-position: 9000,4000\\n" ;;\n'
        '      *) printf "  metadata::caja-icon-position: 100,200\\n" ;;\n'
        '    esac\n'
        '  done\n'
        'else\n'
        '  printf "%s\\n" "$*" >> "$TEST_STATE/gio-writes"\n'
        '  if [ "${1-}" = set ] && [ "${2-}" = -t ] && [ "${3-}" = unset ]; then\n'
        '    printf "%s\\n" "${4-}" >> "$TEST_STATE/gio-unset"\n'
        '  fi\n'
        'fi')

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.state = Path(self.temp.name)
        self.fakebin = self.state / 'bin'
        self.fakebin.mkdir()
        self.config = self.state / '.config'
        (self.config / 'caja').mkdir(parents=True)
        self.desktop = self.state / 'Desktop'
        self.desktop.mkdir()
        self.runtime = self.state / 'run'
        self.runtime.mkdir()
        for index in range(20):
            (self.desktop / f'icon-{index:02d}.txt').write_text('')
        self.env = dict(os.environ, HOME=str(self.state), DISPLAY=':spaced-test',
                        XDG_CONFIG_HOME=str(self.config), XDG_DESKTOP_DIR=str(self.desktop),
                        XDG_RUNTIME_DIR=str(self.runtime),
                        TEST_STATE=str(self.state),
                        PATH=str(self.fakebin) + os.pathsep + os.environ['PATH'])
        self.command('xrandr', 'cat "$TEST_STATE/xrandr"')
        self.command('xprop', 'exit 1')
        self.command('gio', self.GIO_STUB)
        (self.state / 'xrandr').write_text(self.LAYOUT)

    def command(self, name, body):
        path = self.fakebin / name
        path.write_text('#!/bin/bash\n' + body + '\n')
        path.chmod(0o755)

    def marker(self):
        return self.runtime / f'spaced-desktop-icon-repair-{os.getuid()}'

    def run_repair(self):
        return subprocess.run([str(BIN / 'spaced-desktop-icon-repair')], env=self.env,
                              capture_output=True, text=True, timeout=30)

    def run_watcher(self):
        xvfb = shutil.which('xvfb-run')
        self.assertIsNotNone(xvfb, 'xvfb-run is needed to drive the watcher')
        return subprocess.Popen([xvfb, '-a', str(BIN / 'spaced-desktop-icon-repair'),
                                 '--watch'], env=self.env,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                start_new_session=True)

    def stop_watcher(self, watcher):
        # xvfb-run keeps Xvfb and the script in its own session; signal the
        # whole group or the pipes stay open behind a surviving grandchild.
        try:
            os.killpg(os.getpgid(watcher.pid), signal.SIGTERM)
        except (ProcessLookupError, OSError):
            watcher.terminate()
        try:
            watcher.communicate(timeout=15)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(os.getpgid(watcher.pid), signal.SIGKILL)
            except (ProcessLookupError, OSError):
                watcher.kill()
            watcher.communicate(timeout=15)

    def test_the_login_repair_reads_every_icon_metadata_in_one_gio_call(self):
        (self.desktop / 'stranded.txt').write_text('')
        result = self.run_repair()
        self.assertEqual(result.returncode, 0, result.stderr)
        calls = (self.state / 'gio-calls').read_text().splitlines() \
            if (self.state / 'gio-calls').exists() else []
        info_calls = [line for line in calls if line.startswith('info ')]
        self.assertEqual(
            len(info_calls), 1,
            f'the icon metadata read is not batched: {len(info_calls)} gio info calls')
        self.assertIn(str(self.desktop / 'stranded.txt'), info_calls[0])
        writes = (self.state / 'gio-writes').read_text().splitlines()
        self.assertEqual(writes, [f'set -t unset {self.desktop}/stranded.txt '
                                  'metadata::caja-icon-position'])

    def test_the_one_shot_pass_records_that_this_login_repaired(self):
        result = self.run_repair()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(self.marker().exists(),
                        'the watcher has no way to know the pre-Caja pass ran')

    def test_the_watcher_only_repeats_the_pass_when_the_login_did_not(self):
        # Control: without the pre-Caja record the watcher's start-up pass
        # repairs, proving the harness would see a repair under xvfb.
        watcher = self.run_watcher()
        try:
            deadline = time.time() + 15
            while time.time() < deadline and not (self.state / 'gio-calls').exists():
                time.sleep(0.2)
            self.assertTrue((self.state / 'gio-calls').exists(),
                            'the watcher never repaired without the pre-Caja record')
        finally:
            self.stop_watcher(watcher)
        # With the record, the same watcher must not fork the repair pass.
        self.run_repair()
        self.assertTrue(self.marker().exists())
        (self.state / 'gio-calls').unlink()
        watcher = self.run_watcher()
        try:
            time.sleep(3)
            self.assertFalse((self.state / 'gio-calls').exists(),
                             'the watcher repeated the login repair pass at start-up')
        finally:
            self.stop_watcher(watcher)

    def test_the_watcher_repairs_only_the_file_the_monitor_names(self):
        # Finding a04-4: the watcher used to throw away the file named by the
        # directory-monitor signal and rescan the whole desktop for it; its own
        # write re-triggered another full scan. It must repair only the named
        # file, and its own unset must not re-trigger anything.
        self.marker().touch()
        target = self.desktop / 'watched-stranded.txt'
        watcher = self.run_watcher()
        try:
            # Wait for the events themselves, with generous limits: a loaded
            # test run can take long to start Xvfb and Python, and a quick
            # event ends each wait at once. Change the file only once the
            # directory monitors are armed, and only once, so no later change
            # pushes back the watcher's settle timer.
            self.assertTrue(self._wait_until(
                lambda: self._watching(watcher, self.desktop), 120),
                'the watcher never started watching the desktop')
            target.write_text('')
            self.assertTrue(self._wait_until(
                lambda: (self.state / 'gio-calls').exists(), 120),
                'the watcher never reacted to a desktop file change')
            self.assertTrue(self._wait_until(
                lambda: (self.state / 'gio-writes').exists(), 120),
                'the named stranded file was never repaired')
            # Give the write's own re-trigger a chance to fire before asserting.
            time.sleep(3)
            calls = (self.state / 'gio-calls').read_text().splitlines()
            info_calls = [line for line in calls if line.startswith('info ')]
            self.assertTrue(info_calls, f'no gio info call recorded: {calls}')
            prefix = 'info -a metadata::caja-icon-position '
            for line in info_calls:
                self.assertTrue(line.startswith(prefix), f'unexpected gio call: {line}')
                files = line[len(prefix):].split()
                self.assertEqual(files, [str(target)],
                                 f'the watcher queried more than the changed file: {line}')
            writes = (self.state / 'gio-writes').read_text().splitlines()
            self.assertEqual(writes, [f'set -t unset {target} '
                                      'metadata::caja-icon-position'],
                             'the watcher did not repair exactly the named file once')
        finally:
            self.stop_watcher(watcher)

    def _wait_until(self, predicate, timeout):
        deadline = time.time() + timeout
        while time.time() < deadline:
            if predicate():
                return True
            time.sleep(0.2)
        return False

    @staticmethod
    def _watching(watcher, directory):
        """True once the watcher's Python process holds an inotify watch on
        directory, which GLib adds while the directory monitor is created."""
        st = os.stat(directory)
        # fdinfo prints the kernel's device number: major << 20 | minor.
        mark = f' ino:{st.st_ino:x} sdev:{os.major(st.st_dev) << 20 | os.minor(st.st_dev):x} '
        for proc in Path('/proc').iterdir():
            if not proc.name.isdigit():
                continue
            try:
                # After the command name: state, ppid, pgrp, session, ...
                if int((proc / 'stat').read_text().rsplit(')', 1)[1].split()[3]) != watcher.pid:
                    continue
                if b'spaced-desktop-icon-repair' not in (proc / 'cmdline').read_bytes():
                    continue
                if any(mark in info.read_text() for info in (proc / 'fdinfo').iterdir()):
                    return True
            except (OSError, ValueError, IndexError):
                continue
        return False


class ThemeSwitchTests(unittest.TestCase):
    """Issue #181: rapid theme switching pegged the CPU and crashed the desktop."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.state = Path(self.temp.name)
        self.fakebin = self.state / 'bin'
        self.fakebin.mkdir()

    def command(self, name, body):
        path = self.fakebin / name
        path.write_text('#!/bin/bash\n' + body + '\n')
        path.chmod(0o755)

    def test_a_burst_of_theme_changes_applies_only_the_settled_choice(self):
        script = BIN / 'spaced-theme-monitor'
        source = script.read_text()
        start = source.index('SETTLE_SECONDS=')
        harness = self.state / 'loop.sh'
        harness.write_text(
            '#!/bin/bash\nset -u\n'
            'applied=()\n'
            'get_gtk() { cat "$TEST_STATE/current"; }\n'
            'apply_for_gtk() { applied+=("$1"); }\n'
            'save_desktop_state() { :; }\n'
            'LAST=Spaced-Linux-Dark\n'
            'save_setting() { :; }\n'
            + source[source.index('handle_path() {'):source.index('\n}\n', source.index('handle_path() {')) + 3]
            + source[start:source.index("done < <(dconf watch", start)]
            + 'done < <(\n'
            '  for theme in A B C D E F G H; do\n'
            '    printf "%s" "$theme" > "$TEST_STATE/current"\n'
            '    printf "/org/mate/desktop/interface/gtk-theme\\n  x\\n\\n"; sleep 0.02\n'
            '    printf "/org/mate/panel/general/object-id-list\\n  x\\n\\n"\n'
            '  done\n'
            '  sleep 0.5\n'
            '  printf Z > "$TEST_STATE/current"\n'
            '  printf "/org/mate/desktop/interface/gtk-theme\\n  x\\n\\n"\n'
            ')\n'
            'printf "%s\\n" "${applied[@]}"\n')
        harness.chmod(0o755)
        env = dict(os.environ, TEST_STATE=str(self.state),
                   SPACED_THEME_SETTLE_SECONDS='0.25')
        (self.state / 'current').write_text('Spaced-Linux-Dark')
        result = subprocess.run(['bash', str(harness)], env=env, capture_output=True,
                                text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        # Eight rapid clicks collapse into one switch; the later, separate
        # choice still gets applied.
        self.assertEqual(result.stdout.split(), ['H', 'Z'])

    def test_a_single_click_does_not_wait_for_a_burst(self):
        # Issue #678: one theme picked after a quiet time is applied at once.
        source = (BIN / 'spaced-theme-monitor').read_text()
        handle = source[source.index('handle_path() {'):source.index('\n}\n', source.index('handle_path() {')) + 3]
        loop = source[source.index('SETTLE_SECONDS='):source.index('done < <(dconf watch')]
        harness = self.state / 'single.sh'
        harness.write_text(
            '#!/bin/bash\nset -u\nget_gtk() { echo B; }\nsave_setting() { :; }\nsave_desktop_state() { :; }\n'
            'apply_for_gtk() { echo "$1 $(( ${EPOCHREALTIME/./} - begin ))"; }\nLAST=A\nbegin=${EPOCHREALTIME/./}\n'
            + handle + loop
            + 'done < <(printf "/org/mate/desktop/interface/gtk-theme\\n"; sleep 2.5)\n')
        env = {key: value for key, value in os.environ.items() if not key.startswith('SPACED_THEME_')}
        result = subprocess.run(['bash', str(harness)], env=env, capture_output=True, text=True, timeout=30)
        theme, waited = result.stdout.split()
        self.assertEqual(theme, 'B')
        self.assertLess(int(waited), 1_200_000)


class ThemeMonitorSupervisionTests(unittest.TestCase):
    """Issue #181 follow-up: the monitor must survive crashes and never leak
    watchers after a child crash or graceful supervisor shutdown."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.state = Path(self.temp.name)
        self.bin = self.state / 'bin'
        self.bin.mkdir()
        self.script = self.state / 'spaced-theme-monitor'
        self.script.write_text((BIN / 'spaced-theme-monitor').read_text())
        self.script.chmod(0o755)
        self.env = dict(os.environ, HOME=str(self.state),
                        XDG_CONFIG_HOME=str(self.state / 'config'),
                        XDG_RUNTIME_DIR=str(self.state),
                        TEST_STATE=str(self.state),
                        PATH=f'{self.bin}:{os.environ["PATH"]}')

        # A fake gsettings whose `monitor` blocks in a builtin read (no long-lived
        # child of its own), so killing it never orphans a grandchild.
        (self.bin / 'gsettings').write_text(
            '#!/bin/bash\n'
            'case "$1" in\n'
            '  get) printf "'"'"'Spaced-Linux-Dark'"'"'\n" ;;\n'
            '  monitor) read -r _ < "$TEST_STATE/monitor-fifo" ;;\n'
            '  set) printf "%s\n" "$*" >> "$TEST_STATE/settings-writes" ;;\n'
            'esac\n')
        (self.bin / 'gsettings').chmod(0o755)
        # #646: the monitor follows its keys with one `dconf watch`; it hands
        # off to the fake gsettings monitor above (and any later replacement),
        # so blocking and end-of-stream behave as before.
        (self.bin / 'dconf').write_text(
            '#!/bin/bash\n[ "$1" = watch ] || exit 1\n'
            'exec "$(dirname "$0")/gsettings" monitor dconf-watch\n')
        (self.bin / 'dconf').chmod(0o755)
        (self.bin / 'logger').write_text(
            '#!/bin/bash\nprintf "%s\n" "$*" >> "$TEST_STATE/logger-calls"\n')
        (self.bin / 'logger').chmod(0o755)
        # Stub pgrep so the orphan sweep never sees the developer's real PPID-1
        # gsettings monitors; the test exercises the supervise/cleanup path only.
        (self.bin / 'pgrep').write_text('#!/bin/bash\nexit 1\n')
        (self.bin / 'pgrep').chmod(0o755)

    def _proc_children(self, parent):
        kids = []
        for entry in Path('/proc').glob('[0-9]*'):
            try:
                stat = (entry / 'stat').read_text()
                cmd = (entry / 'cmdline').read_bytes().split(b'\0')
            except (FileNotFoundError, ProcessLookupError, PermissionError):
                continue
            ppid = stat.rsplit(')', 1)[1].split()[1]
            if ppid == str(parent) and str(self.script).encode() in cmd:
                kids.append(int(entry.name))
        return kids

    def _fake_gsettings_procs(self):
        procs = []
        for entry in Path('/proc').glob('[0-9]*'):
            try:
                cmd = (entry / 'cmdline').read_bytes().split(b'\0')
            except (FileNotFoundError, ProcessLookupError, PermissionError):
                continue
            if str(self.bin / 'gsettings').encode() in cmd:
                procs.append(int(entry.name))
        return procs

    def _wait_until(self, predicate, timeout):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if predicate():
                return True
            time.sleep(0.1)
        return False

    def _lines(self, name):
        path = self.state / name
        return path.read_text(encoding='utf-8').splitlines() if path.exists() else []

    def _isolated_script(self):
        """Point the copied monitor's absolute helper paths and its theme
        registry into this test's disposable directory, so no shipped helper is
        ever executed for real."""
        (self.state / 'themes.json').write_text(
            '{"themes": [{"id": "spaced-dark", "gtk_theme": "Spaced-Linux-Dark"}]}\n',
            encoding='utf-8')
        for name, log in (('spaced-switch-theme', 'switch-calls'),
                          ('spaced-theme-palette', 'palette-calls')):
            path = self.bin / name
            path.write_text('#!/bin/bash\nprintf "%s\\n" "$*" >> '
                            f'"$TEST_STATE/{log}"\n', encoding='utf-8')
            path.chmod(0o755)
        self.script.write_text(
            (BIN / 'spaced-theme-monitor').read_text(encoding='utf-8')
            .replace('THEMES_JSON="/usr/share/spaced-themes/themes.json"',
                     f'THEMES_JSON="{self.state / "themes.json"}"')
            .replace('/usr/local/bin/spaced-switch-theme',
                     str(self.bin / 'spaced-switch-theme'))
            .replace('/usr/local/bin/spaced-theme-palette',
                     str(self.bin / 'spaced-theme-palette')),
            encoding='utf-8')

    def _watchers_exit_at_once(self):
        """A fake gsettings whose `monitor` reaches EOF immediately: the monitor
        child then exits at once and the supervisor restarts it in a loop."""
        (self.bin / 'gsettings').write_text(
            '#!/bin/bash\n'
            'case "$1" in\n'
            '  get) printf "'"'"'Spaced-Linux-Dark'"'"'\n" ;;\n'
            '  monitor) printf "monitor\\n" >> "$TEST_STATE/monitor-calls"; exit 0 ;;\n'
            '  set) printf "%s\n" "$*" >> "$TEST_STATE/settings-writes" ;;\n'
            'esac\n', encoding='utf-8')
        (self.bin / 'gsettings').chmod(0o755)

    def _run_supervisor(self):
        supervisor = subprocess.Popen([str(self.script), '--supervise'],
                                      env=self.env, stdout=subprocess.DEVNULL,
                                      stderr=subprocess.STDOUT)

        def _reap():
            try:
                supervisor.terminate()
                supervisor.wait(timeout=5)
            except (ProcessLookupError, subprocess.TimeoutExpired):
                supervisor.kill()
        self.addCleanup(_reap)
        return supervisor

    def _logged_exits(self):
        return [line for line in self._lines('logger-calls')
                if 'monitor exited' in line]

    def test_a_restarted_monitor_does_not_re_theme_the_desktop(self):
        # Finding a03-1: a monitor that dies at once used to re-run the whole
        # login sequence (full spaced-switch-theme run, palette publish, state
        # save) on every supervisor restart, re-theming the desktop forever.
        self._isolated_script()
        self._watchers_exit_at_once()
        self._run_supervisor()

        # Two logged exits means two children have finished; a child only exits
        # after its own login sequence would have run.
        self.assertTrue(self._wait_until(lambda: len(self._logged_exits()) >= 2, 20),
                        'the supervisor never restarted the exiting monitor twice')
        # The watch of both children was re-armed (one dconf watch per child,
        # #646), so the restart really did happen before the assertions below.
        self.assertTrue(self._wait_until(
            lambda: len(self._lines('monitor-calls')) >= 2, 5),
            'the restarted monitor never re-armed its dconf watch')
        self.assertEqual(self._lines('switch-calls'), ['spaced-dark --login'],
                         'a restarted monitor re-ran the full theme switch')
        self.assertEqual(len(self._lines('palette-calls')), 1,
                         'a restarted monitor re-published the palette')

    def test_the_restart_log_names_the_delay_actually_slept(self):
        # Finding a03-2: the restart message used to report the delay of the
        # previous restart, so it lied exactly when the 30 s backoff started.
        self._isolated_script()
        self._watchers_exit_at_once()
        # Record the delay the supervisor really sleeps, instead of waiting out
        # the 30 s backoff for real.
        (self.bin / 'sleep').write_text(
            '#!/bin/bash\nprintf "%s\\n" "$1" >> "$TEST_STATE/sleep-calls"\n',
            encoding='utf-8')
        (self.bin / 'sleep').chmod(0o755)
        supervisor = self._run_supervisor()

        # Six restarts: the backoff to 30 s must have kicked in during them. The
        # sleep call is written right after its log line, so wait for both.
        self.assertTrue(self._wait_until(
            lambda: len(self._logged_exits()) >= 6
            and len(self._lines('sleep-calls')) >= 6, 20),
            'the supervisor never reached the backoff restarts')
        supervisor.terminate()
        supervisor.wait(timeout=5)
        logged = [line.split('restarting in ')[1][:-1]
                  for line in self._logged_exits() if 'restarting in ' in line]
        slept = self._lines('sleep-calls')
        compared = min(len(logged), len(slept))
        self.assertGreaterEqual(compared, 6, 'not enough restarts were recorded')
        self.assertIn('30', slept[:compared],
                      'the restart backoff to 30s never happened')
        self.assertEqual(logged[:compared], slept[:compared],
                         'the restart log names a different delay than it sleeps')

    def test_supervision_restarts_a_killed_monitor_and_leaves_no_gsettings(self):
        fifo = self.state / 'monitor-fifo'
        os.mkfifo(str(fifo))
        fifo_writer = os.open(str(fifo), os.O_RDWR)
        self.addCleanup(os.close, fifo_writer)

        supervisor = subprocess.Popen([str(self.script), '--supervise'],
                                      env=self.env, stdout=subprocess.PIPE,
                                      stderr=subprocess.STDOUT)
        def _reap():
            try:
                supervisor.terminate()
                supervisor.wait(timeout=5)
            except (ProcessLookupError, subprocess.TimeoutExpired):
                pass
            supervisor.stdout.close()
        self.addCleanup(_reap)

        self.assertTrue(self._wait_until(
            lambda: len(self._proc_children(supervisor.pid)) >= 1, 30),
            'supervisor never started a monitor child')
        first = self._proc_children(supervisor.pid)[0]

        self.assertTrue(self._wait_until(
            lambda: len(self._fake_gsettings_procs()) == 1, 30),  # a busy computer starts it slowly
            'monitor never started its dconf watch')

        # Kill the monitor out from under the supervisor (simulates a crash).
        os.kill(first, signal.SIGKILL)

        # A replacement child must appear within the restart window.
        self.assertTrue(self._wait_until(
            lambda: any(pid != first for pid in
                        self._proc_children(supervisor.pid)), 5),
            'supervisor did not restart the monitor within 5s')

        self.assertTrue(self._wait_until(
            lambda: len(self._fake_gsettings_procs()) == 1, 30),  # a busy computer starts it slowly
            'replacement monitor leaked watchers from the killed monitor')

        # SIGKILL cannot run the monitor's cleanup trap: its supervisor must.
        calls = (self.state / 'logger-calls').read_text()
        self.assertIn('status 137', calls)

        # Stopping the supervisor must tear the whole tree down.
        os.kill(supervisor.pid, signal.SIGTERM)
        supervisor.wait(timeout=5)
        self.assertTrue(self._wait_until(
            lambda: len(self._fake_gsettings_procs()) == 0, 5),
            'stopping the supervisor left an orphaned gsettings process')

    def _cpu_seconds(self, pid):
        """CPU used by a process, its descendants and their finished children."""
        try:
            fields = Path(f'/proc/{pid}/stat').read_text().rsplit(')', 1)[1].split()
        except OSError:
            return 0.0
        used = sum(int(value) for value in fields[11:15]) / os.sysconf('SC_CLK_TCK')
        return used + sum(self._cpu_seconds(child) for child in self._proc_children(pid))

    def test_shared_reader_routes_each_companion_key(self):
        self._isolated_script()
        self.env['SPACED_THEME_MONITOR_RESTART'] = '1'
        (self.bin / 'gsettings').write_text("""#!/bin/bash
case "$1" in
    get) echo "$2:$3" ;;
esac
""")
        # #646: one dconf watch stream carries all three companion keys.
        (self.bin / 'dconf').write_text("""#!/bin/bash
[ "$1" = watch ] || exit 1
for path in /org/mate/desktop/interface/icon-theme /org/mate/marco/general/theme \\
            /org/mate/desktop/background/picture-filename; do
    printf '%s\\n  %s\\n\\n' "$path" "'example: value'"
done
exec sleep 30
""")
        self._run_supervisor()
        for name, expected in (
                ('icon-theme', 'org.mate.interface:icon-theme'),
                ('window-theme', 'org.mate.Marco.general:theme'),
                ('wallpaper', 'org.mate.background:picture-filename')):
            path = self.state / 'config/spaced' / name
            self.assertTrue(self._wait_until(path.exists, 5), name)
            self.assertEqual(path.read_text().strip(), expected)

    def test_an_idle_monitor_uses_no_cpu(self):
        # The supervisor watchdog paused by reading /dev/zero, which never
        # blocks: one CPU core ran at 100 % for the whole session.
        (self.bin / 'pgrep').write_text(
            '#!/bin/bash\necho scan >> "$TEST_STATE/scans"\nexit 1\n')
        self._isolated_script()
        fifo = self.state / 'monitor-fifo'
        os.mkfifo(str(fifo))
        fifo_writer = os.open(str(fifo), os.O_RDWR)
        self.addCleanup(os.close, fifo_writer)
        supervisor = self._run_supervisor()
        self.assertTrue(self._wait_until(
            lambda: len(self._fake_gsettings_procs()) == 1, 5),
            'monitor never started its dconf watch')
        time.sleep(1)
        self.assertEqual((self.state / 'scans').read_text().splitlines(), ['scan'])
        # Every key shares a single event reader: one dconf watch (#646).
        self.assertEqual(len(self._fake_gsettings_procs()), 1)
        before = self._cpu_seconds(supervisor.pid)
        time.sleep(3)
        used = self._cpu_seconds(supervisor.pid) - before
        self.assertLess(used, 0.3, f'an idle theme monitor used {used:.2f} s of CPU in 3 s')

    def test_cleanup_reaps_every_watcher_it_kills(self):
        # Issue #419: merely killing the watcher wrappers leaves defunct
        # children until their monitor parent exits. Keep the waits explicit so
        # a future cleanup refactor can reintroduce live-session zombies.
        text = (BIN / 'spaced-theme-monitor').read_text(encoding='utf-8')
        cleanup = text.split('cleanup_monitor() {', 1)[1].split('\n}', 1)[0]
        self.assertIn('wait "$wpid"', cleanup)
        self.assertIn('wait "$main_watch_pid"', cleanup)

    def test_killing_only_the_supervisor_stops_the_monitor_and_its_watchers(self):
        # Finding a03-3: the monitor child runs in its own session, so a
        # SIGKILLed supervisor used to leave the child and its four watchers
        # running unsupervised, where the stale-monitor sweep could not find
        # them. The child must notice the supervisor is gone and clean up.
        self._isolated_script()
        fifo = self.state / 'monitor-fifo'
        os.mkfifo(str(fifo))
        fifo_writer = os.open(str(fifo), os.O_RDWR)
        self.addCleanup(os.close, fifo_writer)
        supervisor = subprocess.Popen([str(self.script), '--supervise'],
                                      env=self.env, stdout=subprocess.DEVNULL,
                                      stderr=subprocess.STDOUT)
        try:
            self.assertTrue(self._wait_until(
                lambda: len(self._proc_children(supervisor.pid)) >= 1, 5),
                'supervisor never started a monitor child')
            self.assertTrue(self._wait_until(
                lambda: len(self._fake_gsettings_procs()) == 1, 5),
                'monitor never started its dconf watch')

            # Kill only the supervisor: the child and its watchers must follow.
            os.kill(supervisor.pid, signal.SIGKILL)

            self.assertTrue(self._wait_until(
                lambda: len(self._fake_gsettings_procs()) == 0, 10),
                'killing the supervisor left the monitor or its watchers running')
        finally:
            try:
                supervisor.wait(timeout=5)
            except subprocess.TimeoutExpired:
                supervisor.kill()

    def test_an_unregistered_theme_does_not_leave_the_old_palette_in_place(self):
        # Finding a03-8: picking a theme outside themes.json used to leave the
        # previous theme's palette files (and RustDesk) in place for the rest
        # of the session, so GTK 4 apps kept the old colours.
        self._isolated_script()
        # Report a GTK theme that is not in the disposable registry, so the
        # monitor's login sequence takes the unregistered branch.
        (self.bin / 'gsettings').write_text(
            '#!/bin/bash\n'
            'case "$1" in\n'
            '  get) printf "'"'"'Unregistered-Theme'"'"'\n" ;;\n'
            '  monitor) read -r _ < "$TEST_STATE/monitor-fifo" ;;\n'
            '  set) printf "%s\n" "$*" >> "$TEST_STATE/settings-writes" ;;\n'
            'esac\n', encoding='utf-8')
        (self.bin / 'gsettings').chmod(0o755)
        fifo = self.state / 'monitor-fifo'
        os.mkfifo(str(fifo))
        fifo_writer = os.open(str(fifo), os.O_RDWR)
        self.addCleanup(os.close, fifo_writer)

        # Seed stale palette files the monitor must get rid of.
        state_dir = self.state / 'config' / 'spaced'
        state_dir.mkdir(parents=True, exist_ok=True)
        (state_dir / 'libadwaita.css').write_text('SENTINEL\n', encoding='utf-8')
        (state_dir / 'theme.json').write_text('SENTINEL\n', encoding='utf-8')

        supervisor = subprocess.Popen([str(self.script), '--supervise'],
                                      env=self.env, stdout=subprocess.DEVNULL,
                                      stderr=subprocess.STDOUT)

        def _reap():
            try:
                supervisor.terminate()
                supervisor.wait(timeout=5)
            except (ProcessLookupError, subprocess.TimeoutExpired):
                supervisor.kill()
        self.addCleanup(_reap)

        # The login sequence runs apply_for_gtk with the unregistered theme.
        self.assertTrue(self._wait_until(
            lambda: not (state_dir / 'libadwaita.css').exists(), 20),
            'an unregistered theme left the stale palette in place')
        self.assertFalse((state_dir / 'theme.json').exists(),
                         'an unregistered theme left the stale palette sidecar')


class WindowManagerNoticeTests(unittest.TestCase):
    """Issue #218: without Compiz the session paints a desktop that can never
    take focus. The launcher must explain loudly (once per session) instead of
    leaving that unresponsive desktop, and must never start another window
    manager."""

    SENTINEL_GLOB = 'spaced-window-manager-no-compiz-*'

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.state = Path(self.temp.name)
        self.bindir = self.state / 'bin'
        self.bindir.mkdir()
        # An isolated PATH without the real compiz/zenity: symlinks provide the
        # helpers can_compiz() shells out to, stubs record the rest.
        for tool in ('timeout', 'grep', 'tr', 'id'):
            target = shutil.which(tool)
            self.assertIsNotNone(target, tool)
            os.symlink(target, self.bindir / tool)
        self.env = dict(os.environ, HOME=str(self.state),
                        XDG_RUNTIME_DIR=str(self.state),
                        DISPLAY=':spaced-test', TEST_STATE=str(self.state),
                        PATH=str(self.bindir))
        self.stub('logger', 'printf "%s\\n" "$*" >> "$TEST_STATE/logger-calls"')
        self.stub('glxinfo', "printf 'direct rendering: No\\nOpenGL renderer string: llvmpipe\\n'")
        self.stub('zenity', 'printf "%s\\n" "$*" | tr "\\n" "|" >> "$TEST_STATE/zenity-calls"\n'
                              'echo >> "$TEST_STATE/zenity-calls"\n'
                              '# ZENITY_STATUS lists one exit status per call, e.g. "1,0";\n'
                              '# calls beyond the list answer 0 (Log Out).\n'
                              'IFS=, read -ra answers <<< "${ZENITY_STATUS:-0}"\n'
                              'mapfile -t seen < "$TEST_STATE/zenity-calls"\n'
                              'exit "${answers[${#seen[@]}-1]:-0}"')
        self.stub('mate-session-save', 'printf "%s\\n" "$*" >> "$TEST_STATE/logout-calls"')
        self.stub('mate-terminal', 'printf "%s\\n" "$*" >> "$TEST_STATE/terminal-calls"')
        for fallback in ('marco', 'metacity', 'mutter', 'openbox', 'xfwm4'):
            self.stub(fallback, 'printf "%s\\n" "$*" >> "$TEST_STATE/fallback-calls"')
        self.stub('compiz', 'printf invoked >> "$TEST_STATE/compiz-calls"')

    def stub(self, name, body):
        path = self.bindir / name
        path.write_text('#!/bin/bash\n' + body + '\n')
        path.chmod(0o755)

    def run_manager(self, extra=None):
        env = dict(self.env)
        if extra:
            env.update(extra)
        return subprocess.run([str(BIN / 'spaced-window-manager')], env=env,
                              capture_output=True, text=True, timeout=10)

    def calls(self, name):
        path = self.state / name
        return path.read_text().splitlines() if path.exists() else []

    def test_logout_choice_explains_vboxsvas_and_logs_out(self):
        result = self.run_manager({'ZENITY_STATUS': '0'})
        self.assertNotEqual(result.returncode, 0)
        zenity = self.calls('zenity-calls')
        self.assertEqual(len(zenity), 1)
        self.assertIn('Spaced Linux cannot start the desktop', zenity[0])
        self.assertIn('VBoxSVGA', zenity[0])
        self.assertIn('direct rendering is not enabled', zenity[0])
        self.assertEqual(self.calls('logout-calls'), ['--logout'])
        self.assertEqual(self.calls('terminal-calls'), [])
        self.assertEqual(len(list(self.state.glob(self.SENTINEL_GLOB))), 1)
        logger = self.calls('logger-calls')
        self.assertEqual(len(logger), 1)
        self.assertIn('direct rendering is not enabled', logger[0])

    def test_terminal_choice_opens_terminal_and_still_fails(self):
        result = self.run_manager({'ZENITY_STATUS': '1'})
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.calls('terminal-calls'), ['--disable-factory'])

    def test_dialog_returns_after_terminal_until_logout(self):
        # Closing the terminal must not strand the user without a window
        # manager: the choices come back until they log out.
        result = self.run_manager({'ZENITY_STATUS': '1,1,0'})
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(len(self.calls('zenity-calls')), 3)
        self.assertEqual(self.calls('terminal-calls'),
                         ['--disable-factory', '--disable-factory'])
        self.assertEqual(self.calls('logout-calls'), ['--logout'])

    def test_zenity_failure_stops_the_dialog_loop(self):
        result = self.run_manager({'ZENITY_STATUS': '5'})
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(len(self.calls('zenity-calls')), 1)
        self.assertEqual(self.calls('terminal-calls'), [])

    def test_dialog_is_shown_only_once_per_session(self):
        first = self.run_manager({'ZENITY_STATUS': '0'})
        second = self.run_manager({'ZENITY_STATUS': '0'})
        self.assertNotEqual(first.returncode, 0)
        self.assertNotEqual(second.returncode, 0)
        self.assertEqual(len(self.calls('zenity-calls')), 1)
        self.assertEqual(self.calls('logout-calls'), ['--logout'])

    def test_missing_compiz_names_the_reason(self):
        (self.bindir / 'compiz').unlink()
        result = self.run_manager({'ZENITY_STATUS': '0'})
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(len(self.calls('zenity-calls')), 1)
        self.assertIn('compiz is not installed', self.calls('zenity-calls')[0])
        self.assertIn('compiz is not installed', self.calls('logger-calls')[0])

    def test_without_display_it_just_logs_and_exits(self):
        display = self.env.pop('DISPLAY')
        try:
            result = self.run_manager()
        finally:
            self.env['DISPLAY'] = display
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.calls('zenity-calls'), [])
        self.assertEqual(len(self.calls('logger-calls')), 1)
        # A later login with a display still gets the explanation.
        result = self.run_manager({'ZENITY_STATUS': '0'})
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(len(self.calls('zenity-calls')), 1)

    def test_without_zenity_it_just_logs_and_exits(self):
        (self.bindir / 'zenity').unlink()
        result = self.run_manager()
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.calls('zenity-calls'), [])
        self.assertEqual(len(self.calls('logger-calls')), 1)

    def test_no_other_window_manager_is_ever_started(self):
        for status in ('0', '1'):
            with self.subTest(choice=status):
                for sentinel in self.state.glob(self.SENTINEL_GLOB):
                    sentinel.unlink()
                (self.state / 'zenity-calls').unlink(missing_ok=True)
                result = self.run_manager({'ZENITY_STATUS': status})
                self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.calls('fallback-calls'), [])
        self.assertEqual(self.calls('compiz-calls'), [])


class WindowManagerMarkerTests(unittest.TestCase):
    """Audit a02-12: the no-Compiz notice marker was a world-readable /tmp
    file keyed on the parent PID, one per login attempt and never removed.
    It must be keyed on the boot id inside the user's own directory, and a
    dialog that never appeared must not keep its marker."""

    SENTINEL_PREFIX = 'spaced-window-manager-no-compiz-'

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.state = Path(self.temp.name)
        self.bindir = self.state / 'bin'
        self.bindir.mkdir()
        # An isolated PATH without the real compiz: the notice path runs and
        # only the tools the marker bookkeeping touches are provided. The
        # session has no runtime directory, so the marker must fall back to
        # the user's state directory, never to /tmp.
        for tool in ('id', 'rm', 'mkdir', 'tr'):
            target = shutil.which(tool)
            self.assertIsNotNone(target, tool)
            os.symlink(target, self.bindir / tool)
        self.tmp_before = set(Path('/tmp').glob(self.SENTINEL_PREFIX + '*'))
        self.env = dict(os.environ, HOME=str(self.state),
                        DISPLAY=':spaced-test', TEST_STATE=str(self.state),
                        PATH=str(self.bindir),
                        XDG_STATE_HOME=str(self.state / 'state'))
        self.env.pop('XDG_RUNTIME_DIR', None)
        self.stub('logger', 'printf "%s\\n" "$*" >> "$TEST_STATE/logger-calls"')
        self.stub('zenity', 'printf "%s\\n" "$*" | tr "\\n" "|" >> "$TEST_STATE/zenity-calls"\n'
                            'exit "${ZENITY_STATUS:-0}"')
        self.stub('mate-session-save', 'printf "%s\\n" "$*" >> "$TEST_STATE/logout-calls"')

    def stub(self, name, body):
        path = self.bindir / name
        path.write_text('#!/bin/bash\n' + body + '\n')
        path.chmod(0o755)

    def tearDown(self):
        for marker in Path('/tmp').glob(self.SENTINEL_PREFIX + '*'):
            if marker not in self.tmp_before:
                marker.unlink(missing_ok=True)

    def run_manager(self, extra=None):
        env = dict(self.env)
        if extra:
            env.update(extra)
        return subprocess.run([str(BIN / 'spaced-window-manager')], env=env,
                              capture_output=True, text=True, timeout=10)

    def calls(self, name):
        path = self.state / name
        return path.read_text().splitlines() if path.exists() else []

    def markers(self):
        return sorted(self.state.rglob(self.SENTINEL_PREFIX + '*'))

    def test_marker_is_keyed_on_the_boot_id_not_the_parent_pid(self):
        result = self.run_manager({'ZENITY_STATUS': '0'})
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(len(self.calls('zenity-calls')), 1)
        self.assertEqual(self.calls('logout-calls'), ['--logout'])
        boot_id = Path('/proc/sys/kernel/random/boot_id').read_text().strip()
        markers = self.markers()
        self.assertEqual(len(markers), 1,
                         f'expected one marker under HOME, found {markers}')
        self.assertEqual(markers[0].name,
                         f'{self.SENTINEL_PREFIX}{os.getuid()}-{boot_id}')

    def test_no_marker_is_left_in_tmp_when_the_session_has_none(self):
        result = self.run_manager({'ZENITY_STATUS': '0'})
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(set(Path('/tmp').glob(self.SENTINEL_PREFIX + '*')),
                         self.tmp_before)
        self.assertTrue(self.markers(),
                        'the marker must live in the user directory')

    def test_failed_dialog_removes_the_marker(self):
        result = self.run_manager({'ZENITY_STATUS': '5'})
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(len(self.calls('zenity-calls')), 1)
        self.assertEqual(self.calls('logout-calls'), [])
        # Wherever the notice path put the marker, a dialog that never
        # appeared must not leave it behind.
        self.assertEqual(self.markers(), [],
                         'a dialog that never appeared must not keep its marker')
        self.assertEqual(set(Path('/tmp').glob(self.SENTINEL_PREFIX + '*')),
                         self.tmp_before)


class FlatpakDesktopEntryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.fakebin = self.root / 'bin'
        self.fakebin.mkdir()
        self.exports = self.root / '.local/share/flatpak/exports/share/applications'
        self.exports.mkdir(parents=True)
        self.desktop = self.root / 'Desktop'
        self.desktop.mkdir()
        self.command('flatpak', 'printf "%s\n" org.example.Visible org.example.Hidden org.example.Existing org.example.Missing')
        for name in ('update-desktop-database', 'xdg-desktop-menu'):
            self.command(name, 'exit 0')
        self.env = dict(
            os.environ,
            HOME=str(self.root),
            XDG_DESKTOP_DIR=str(self.desktop),
            SPACED_FLATPAK_REAL=str(self.fakebin / 'flatpak'),
            PATH=str(self.fakebin) + os.pathsep + os.environ['PATH'],
        )

    def command(self, name, body):
        path = self.fakebin / name
        path.write_text('#!/bin/bash\n' + body + '\n')
        path.chmod(0o755)

    def run_helper(self):
        return subprocess.run(
            [str(BIN / 'spaced-flatpak-desktop-entries')],
            env=self.env,
            capture_output=True,
            text=True,
            timeout=5,
        )

    def test_flatpak_session_paths_follow_data_home(self):
        hooks = [BIN.parents[2] / 'etc' / name for name in
                 ('profile.d/spaced-flatpak-exports.sh', 'X11/Xsession.d/25spaced-flatpak-exports')]
        for data in ('', str(self.root / 'custom data')):
            with self.subTest(data=data):
                env = dict(self.env, XDG_DATA_HOME=data, XDG_DATA_DIRS='/opt/share')
                export = Path(data or self.root / '.local/share') / 'flatpak/exports/share'
                (export / 'applications').mkdir(parents=True, exist_ok=True)
                for hook in hooks:
                    paths = subprocess.check_output(
                        ['sh', '-uc', '. "$1"; . "$1"; echo "$XDG_DATA_DIRS"', 'sh', str(hook)],
                        env=env, text=True).strip().split(':')
                    self.assertEqual(paths, ['/var/lib/flatpak/exports/share', str(export), '/opt/share'])
                # The flatpak wrapper no longer refreshes menus itself: Brhysk
                # follows every XDG_DATA_DIRS entry through GIO's app monitor,
                # and Flatpak's own triggers update the desktop and MIME
                # databases (#619, s-bm4b). The paths above are what makes the
                # user exports visible.

    def test_installed_apps_do_not_create_or_overwrite_shortcuts(self):
        visible = self.exports / 'org.example.Visible.desktop'
        visible.write_text('[Desktop Entry]\nType=Application\nName=Visible App\nExec=visible\n')
        hidden = self.exports / 'org.example.Hidden.desktop'
        hidden.write_text('[Desktop Entry]\nType=Application\nName=Hidden App\nNoDisplay=true\nExec=hidden\n')
        existing_source = self.exports / 'org.example.Existing.desktop'
        existing_source.write_text('[Desktop Entry]\nType=Application\nName=Flatpak App\nExec=existing\n')
        existing_target = self.desktop / 'org.example.Existing.desktop'
        existing_target.write_text('[Desktop Entry]\nType=Application\nName=User Shortcut\nExec=custom\n')

        result = self.run_helper()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse((self.desktop / 'org.example.Visible.desktop').exists())
        self.assertFalse((self.desktop / 'org.example.Hidden.desktop').exists())
        self.assertEqual(existing_target.read_text(), '[Desktop Entry]\nType=Application\nName=User Shortcut\nExec=custom\n')
        self.assertFalse((self.desktop / 'org.example.Missing.desktop').exists())

    def test_helper_is_idempotent_and_preserves_existing_shortcuts(self):
        visible = self.exports / 'org.example.Visible.desktop'
        visible.write_text('[Desktop Entry]\nType=Application\nName=Visible App\nExec=visible\n')
        target = self.desktop / 'org.example.Visible.desktop'
        target.write_text('[Desktop Entry]\nType=Application\nName=Initial Shortcut\nExec=initial\n')

        self.assertEqual(self.run_helper().returncode, 0)
        self.assertEqual(target.read_text(), '[Desktop Entry]\nType=Application\nName=Initial Shortcut\nExec=initial\n')

        target.write_text('[Desktop Entry]\nType=Application\nName=Edited Shortcut\nExec=edited\n')
        self.assertEqual(self.run_helper().returncode, 0)
        self.assertEqual(target.read_text(), '[Desktop Entry]\nType=Application\nName=Edited Shortcut\nExec=edited\n')


if __name__ == '__main__':
    unittest.main()
