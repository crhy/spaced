"""Offline guards for the never-tested migrate-desktop.py migrations (f496).

Behaviour below was measured with /usr/bin/python3 on this tip; these tests
lock it in. Fixtures live in a fresh tmpdir per test; nothing touches HOME.
"""
import importlib.util
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('migration', ROOT / 'overlays/usr/lib/spaced-linux/migrate-desktop.py')
migration = importlib.util.module_from_spec(spec)
spec.loader.exec_module(migration)


class MigrateDesktopGuardTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.config = Path(self.temp.name)

    # --- read_ini -> save_ini round trip -------------------------------------

    def test_save_ini_writes_no_spaces_around_equals_and_keeps_blank_line(self):
        path = self.config / 'mimeapps.list'
        path.write_text('[Default Applications]\nimage/png=eog.desktop\n')
        migration.save_ini(path, migration.read_ini(path))
        self.assertEqual(
            path.read_text(),
            '[Default Applications]\nimage/png=eog.desktop\n\n',
        )

    def test_save_ini_creates_absent_file_without_backup(self):
        path = self.config / 'deep' / 'mimeapps.list'
        parser = migration.read_ini(path)
        self.assertEqual(parser.sections(), [])
        parser.add_section('Default Applications')
        parser['Default Applications']['image/png'] = 'eog.desktop'
        migration.save_ini(path, parser)
        self.assertEqual(
            path.read_text(),
            '[Default Applications]\nimage/png=eog.desktop\n\n',
        )
        self.assertEqual([p.name for p in (self.config / 'deep').iterdir()],
                         ['mimeapps.list'])

    def test_pre_9_26_2_backup_appears_once_only(self):
        path = self.config / 'mate-mimeapps.list'
        original = '[Default Applications]\nimage/png=first.desktop\n'
        path.write_text(original)
        migration.save_ini(path, migration.read_ini(path))
        backup = path.with_name(path.name + '.pre-9.26.2')
        self.assertEqual(backup.read_text(), original)
        parser = migration.read_ini(path)
        parser['Default Applications']['image/jpeg'] = 'eom.desktop'
        migration.save_ini(path, parser)
        self.assertEqual(backup.read_text(), original)
        backups = [p for p in self.config.iterdir() if '.pre-9.26.2' in p.name]
        self.assertEqual([p.name for p in backups], [backup.name])

    # --- migrate_mime ---------------------------------------------------------

    def test_migrate_mime_absent_file_creates_36_assignments(self):
        path = self.config / 'mimeapps.list'
        migration.migrate_mime(path)
        parser = migration.read_ini(path)
        self.assertEqual(parser.sections(), ['Default Applications'])
        defaults = parser['Default Applications']
        self.assertEqual(len(migration.IMAGE_TYPES), 27)
        self.assertEqual(len(migration.TEXT_TYPES), 9)
        self.assertEqual(len(defaults), 36)
        for mime in migration.IMAGE_TYPES:
            self.assertEqual(defaults[mime], 'eom.desktop')
        for mime in migration.TEXT_TYPES:
            self.assertEqual(defaults[mime], 'pluma.desktop')

    def test_migrate_mime_flips_inherited_browser_choices_to_eom(self):
        path = self.config / 'mate-mimeapps.list'
        inherited = {mime: 'firefox.desktop' for mime in migration.IMAGE_TYPES}
        migration.migrate_mime(path, inherited)
        defaults = migration.read_ini(path)['Default Applications']
        self.assertEqual(len(defaults), 36)
        for mime in migration.IMAGE_TYPES:
            self.assertEqual(defaults[mime], 'eom.desktop')
        for mime in migration.TEXT_TYPES:
            self.assertEqual(defaults[mime], 'pluma.desktop')

    def test_migrate_mime_keeps_non_browser_inherited_choice(self):
        path = self.config / 'mate-mimeapps.list'
        inherited = {
            'image/png': 'gimp.desktop',
            'image/jpeg': 'brave-browser.desktop',
        }
        migration.migrate_mime(path, inherited)
        defaults = migration.read_ini(path)['Default Applications']
        self.assertNotIn('image/png', defaults)
        self.assertEqual(defaults['image/jpeg'], 'eom.desktop')

    def test_migrate_mime_keeps_existing_local_choice(self):
        path = self.config / 'mate-mimeapps.list'
        path.write_text('[Default Applications]\nimage/jpeg=gimp.desktop\n')
        migration.migrate_mime(path)
        defaults = migration.read_ini(path)['Default Applications']
        self.assertEqual(defaults['image/jpeg'], 'gimp.desktop')
        self.assertEqual(defaults['image/png'], 'eom.desktop')

    def test_migrate_mime_repair_v1_false_skips_the_v1_repair(self):
        path = self.config / 'mate-mimeapps.list'
        path.write_text('[Default Applications]\nimage/png=eom.desktop\n')
        path.with_name(path.name + '.pre-9.26.1').write_text('[Default Applications]\n')
        migration.migrate_mime(path, {'image/png': 'gimp.desktop'}, repair_v1=False)
        defaults = migration.read_ini(path)['Default Applications']
        self.assertEqual(defaults['image/png'], 'eom.desktop')

    def test_migrate_mime_repair_v1_true_pops_the_fallback_override(self):
        path = self.config / 'mate-mimeapps.list'
        path.write_text('[Default Applications]\nimage/png=eom.desktop\n')
        path.with_name(path.name + '.pre-9.26.1').write_text('[Default Applications]\n')
        migration.migrate_mime(path, {'image/png': 'gimp.desktop'}, repair_v1=True)
        defaults = migration.read_ini(path)['Default Applications']
        self.assertNotIn('image/png', defaults)

    # --- remove_v1_mime_overrides ---------------------------------------------

    def test_remove_v1_false_without_backup(self):
        path = self.config / 'mate-mimeapps.list'
        path.write_text('[Default Applications]\nimage/png=eom.desktop\n')
        parser = migration.read_ini(path)
        self.assertFalse(migration.remove_v1_mime_overrides(
            path, parser, {'image/png': 'gimp.desktop'}))

    def test_remove_v1_false_without_default_applications_section(self):
        path = self.config / 'mate-mimeapps.list'
        path.write_text('[Added Associations]\nimage/png=gimp.desktop\n')
        path.with_name(path.name + '.pre-9.26.1').write_text('[Default Applications]\n')
        parser = migration.read_ini(path)
        self.assertFalse(migration.remove_v1_mime_overrides(
            path, parser, {'image/png': 'gimp.desktop'}))

    def test_remove_v1_pops_our_fallback_and_returns_true(self):
        path = self.config / 'mate-mimeapps.list'
        path.write_text('[Default Applications]\nimage/png=eom.desktop\n')
        path.with_name(path.name + '.pre-9.26.1').write_text('[Default Applications]\n')
        parser = migration.read_ini(path)
        self.assertTrue(migration.remove_v1_mime_overrides(
            path, parser, {'image/png': 'gimp.desktop'}))
        self.assertEqual(dict(parser['Default Applications']), {})

    def test_remove_v1_never_pops_a_mime_the_backup_declared(self):
        path = self.config / 'mate-mimeapps.list'
        path.write_text('[Default Applications]\nimage/png=eom.desktop\n')
        path.with_name(path.name + '.pre-9.26.1').write_text(
            '[Default Applications]\nimage/png=gimp.desktop\n')
        parser = migration.read_ini(path)
        self.assertFalse(migration.remove_v1_mime_overrides(
            path, parser, {'image/png': 'gimp.desktop'}))
        self.assertEqual(parser['Default Applications']['image/png'], 'eom.desktop')

    # --- migrate_compiz ---------------------------------------------------------

    def test_migrate_compiz_missing_file_is_a_no_op(self):
        path = self.config / 'compiz/compizconfig/Default.ini'
        migration.migrate_compiz(path)
        self.assertFalse(path.exists())

    def test_the_compiz_profile_is_written_into_and_never_replaced(self):
        # A running Compiz watches the file itself and would ignore every
        # later change after a replacement (#685).
        path = self.config / 'compiz/compizconfig/Default.ini'
        path.parent.mkdir(parents=True)
        path.write_text('[core]\nas_active_plugins=core;ccp;\n' + '# tail\n' * 200)
        before = path.stat().st_ino
        migration.migrate_compiz(path)
        self.assertEqual(path.stat().st_ino, before)
        self.assertIn('decoration', migration.read_ini(path).sections())
        self.assertNotIn('# tail', path.read_text())

    def test_migrate_compiz_creates_sections_and_claims_first_slot(self):
        path = self.config / 'Default.ini'
        path.write_text('[core]\nas_active_plugins=core;ccp;\n')
        migration.migrate_compiz(path)
        parser = migration.read_ini(path)
        self.assertIn('decoration', parser.sections())
        self.assertIn('screenshot', parser.sections())
        self.assertIn('commands', parser.sections())
        self.assertEqual(parser['decoration']['as_command'], 'spaced-window-decorator')
        self.assertEqual(parser['screenshot']['as_initiate_button'],
                         '<Control><Shift>Button1')
        self.assertEqual(parser['commands']['as_command0'], 'mate-screenshot --area')
        self.assertEqual(parser['commands']['as_run_command0_key'], '<Shift>Print')

    def test_migrate_compiz_rewrites_decorator_and_initiate_aliases(self):
        path = self.config / 'Default.ini'
        path.write_text(
            '[decoration]\nas_command=/usr/bin/gtk-window-decorator --replace\n'
            '[screenshot]\nas_initiate_button=<Super>Button1\n'
        )
        migration.migrate_compiz(path)
        parser = migration.read_ini(path)
        self.assertEqual(parser['decoration']['as_command'], 'spaced-window-decorator')
        self.assertEqual(parser['screenshot']['as_initiate_button'],
                         '<Control><Shift>Button1')

    def test_migrate_compiz_claims_first_vacant_slot(self):
        path = self.config / 'Default.ini'
        path.write_text(
            '[commands]\nas_command0=my-command\nas_run_command0_key=<Control>F8\n'
        )
        migration.migrate_compiz(path)
        parser = migration.read_ini(path)
        self.assertEqual(parser['commands']['as_command0'], 'my-command')
        self.assertEqual(parser['commands']['as_command1'], 'mate-screenshot --area')
        self.assertEqual(parser['commands']['as_run_command1_key'], '<Shift>Print')

    def test_migrate_compiz_user_bound_shift_print_suppresses_claim(self):
        path = self.config / 'Default.ini'
        path.write_text(
            '[commands]\nas_command3=custom-shot\nas_run_command3_key=<Shift>Print\n'
        )
        migration.migrate_compiz(path)
        parser = migration.read_ini(path)
        self.assertNotIn('as_command0', parser['commands'])
        self.assertNotIn('as_command1', parser['commands'])
        # the decorator/initiate rewrites still happen
        self.assertEqual(parser['decoration']['as_command'], 'spaced-window-decorator')

    def test_migrate_compiz_shift_printscreen_elsewhere_suppresses_claim(self):
        path = self.config / 'Default.ini'
        path.write_text(
            '[screenshot]\nas_initiate_button=<Alt>Button2\n'
            '[commands]\nas_command5=shot\nas_run_command5_key=<Shift>PrintScreen\n'
        )
        migration.migrate_compiz(path)
        parser = migration.read_ini(path)
        self.assertNotIn('as_command0', parser['commands'])
        self.assertEqual(parser['screenshot']['as_initiate_button'], '<Alt>Button2')

    def test_the_laptop_print_key_takes_a_free_slot(self):
        path = self.config / 'Default.ini'
        path.write_text('[commands]\nas_command0=mine\nas_run_command0_key=<Control>F8\n')
        for _ in range(2):
            migration.migrate_laptop_print_key(path)
            commands = migration.read_ini(path)['commands']
            self.assertEqual(commands['as_command0'], 'mine')
            self.assertEqual(commands['as_command1'], 'mate-screenshot')
            self.assertEqual(commands['as_run_command1_key'], '<Shift><Super>s')
            self.assertNotIn('as_command2', commands)

    def test_the_laptop_print_key_respects_a_users_shortcut(self):
        path = self.config / 'Default.ini'
        before = '[scale]\nas_initiate_key=<Super><Shift>s\n'
        path.write_text(before)
        migration.migrate_laptop_print_key(path)
        self.assertEqual(path.read_text(), before)

    def test_new_accounts_have_the_laptop_print_key(self):
        skel = ROOT / 'overlays/etc/skel/.config/compiz/compizconfig/Default.ini'
        commands = migration.read_ini(skel)['commands']
        self.assertEqual(commands['as_command8'], 'mate-screenshot')
        self.assertEqual(commands['as_run_command8_key'], '<Shift><Super>s')

    # --- migrate_spelling --------------------------------------------------------

    def test_migrate_spelling_creates_dictionary_words(self):
        migration.migrate_spelling(self.config)
        dictionary = self.config / 'enchant/en_US.dic'
        self.assertEqual(dictionary.read_text().splitlines(), ['Compiz', 'Spaced'])

    def test_migrate_spelling_is_idempotent(self):
        migration.migrate_spelling(self.config)
        migration.migrate_spelling(self.config)
        words = (self.config / 'enchant/en_US.dic').read_text().split()
        self.assertEqual(sorted(words), ['Compiz', 'Spaced'])

    # --- migrate_menu_editor ------------------------------------------------------

    def test_menu_editor_is_unique_per_layout(self):
        path = self.config / 'mate-applications.menu'
        editor = '<Filename>mozo.desktop</Filename>'
        other = '<Filename>pluma.desktop</Filename>'
        comment = '<!-- ' + editor + ' -->'
        for first in ('mozo', 'menulibre'):
            path.write_text('<Menu><Layout>' + comment +
                            f'<Filename>{first}.desktop</Filename>' + other +
                            '<Filename>alacarte.desktop</Filename>' + editor +
                            '</Layout><Layout>' + editor + '</Layout></Menu>')
            migration.migrate_menu_editor(path)
            self.assertEqual(path.read_text(), '<Menu><Layout>' + comment +
                             editor + other + '</Layout><Layout>' + editor + '</Layout></Menu>')
            before = path.stat().st_ino
            migration.migrate_menu_editor(path)
            self.assertEqual(path.stat().st_ino, before)

    def test_migrate_menu_editor_swaps_both_launches_to_mozo(self):
        path = self.config / 'mate-applications.menu'
        path.write_text(
            '<Menu><Include><Filename>menulibre.desktop</Filename></Include>'
            '<Include><Filename>alacarte.desktop</Filename></Include></Menu>\n'
        )
        migration.migrate_menu_editor(path)
        updated = path.read_text()
        self.assertNotIn('menulibre', updated)
        self.assertNotIn('alacarte', updated)
        self.assertEqual(updated.count('<Filename>mozo.desktop</Filename>'), 2)

    def test_migrate_menu_editor_does_not_write_when_nothing_changed(self):
        path = self.config / 'mate-applications.menu'
        path.write_text('<Menu><Include><Filename>mate-terminal.desktop</Filename></Include></Menu>\n')
        before = (path.stat().st_ino, path.stat().st_mtime_ns)
        migration.migrate_menu_editor(path)
        self.assertEqual((path.stat().st_ino, path.stat().st_mtime_ns), before)

    def test_migrate_menu_editor_missing_file_is_silent(self):
        path = self.config / 'menus/mate-applications.menu'
        migration.migrate_menu_editor(path)
        self.assertFalse(path.exists())


if __name__ == '__main__':
    unittest.main()
