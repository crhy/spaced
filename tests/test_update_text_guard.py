"""Offline guards for the never-tested release-notes text and flatpak-scope
helpers of overlays/usr/lib/spaced-linux/spaced-update.py: inline_markup,
render_notes_line and flatpak_scope.

The release notes of a new version arrive as GitHub markdown and a Gtk.Label
only speaks Pango, so inline_markup/render_notes_line turn it into markup that
must never let release text open its own tags. flatpak_scope turns an update
kind into one flatpak CLI argument, so it must refuse anything shell- or
option-shaped.

spaced-update.py imports offline with /usr/bin/python3 (GTK `gi` + Pango are
installed, nothing at import touches the network or root), the same way
tests/test_update_issue_277.py loads it.
"""
from pathlib import Path
import importlib.util
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
LIB = ROOT / 'overlays/usr/lib/spaced-linux'
sys.dont_write_bytecode = True

try:
    _spec = importlib.util.spec_from_file_location('spaced_update_text_guard',
                                                   LIB / 'spaced-update.py')
    spaced_update = importlib.util.module_from_spec(_spec)
    _spec.loader.exec_module(spaced_update)
except Exception:
    # Only a missing PyGObject skips these tests; any other error in
    # spaced-update.py (even a typo) must fail them, never hide them.
    if importlib.util.find_spec('gi') is not None:
        raise
    spaced_update = None


@unittest.skipIf(spaced_update is None, 'spaced-update.py does not import offline')
class InlineMarkupTests(unittest.TestCase):
    def test_raw_tags_and_entities_are_neutralised(self):
        self.assertEqual(spaced_update.inline_markup('<b>& see'),
                         '&lt;b&gt;&amp; see')
        self.assertEqual(spaced_update.inline_markup('a & b <tag> "q"'),
                         'a &amp; b &lt;tag&gt; &quot;q&quot;')
        self.assertEqual(spaced_update.inline_markup('x<a>b</a>'),
                         'x&lt;a&gt;b&lt;/a&gt;')

    def test_an_entity_in_the_text_is_escaped_not_reused(self):
        self.assertEqual(spaced_update.inline_markup('&amp;'), '&amp;amp;')

    def test_escape_runs_first_so_only_the_shapes_reopen_tags(self):
        # Markdown first would turn the inserted <b> into escaped text too.
        self.assertEqual(spaced_update.inline_markup('<b>**bold**</b>'),
                         '&lt;b&gt;<b>bold</b>&lt;/b&gt;')
        self.assertEqual(spaced_update.inline_markup('**<b>**'),
                         '<b>&lt;b&gt;</b>')
        self.assertEqual(spaced_update.inline_markup('`<i>`'),
                         '<tt>&lt;i&gt;</tt>')

    def test_markdown_link_becomes_name_bracket_url(self):
        self.assertEqual(spaced_update.inline_markup('[a](http://x)'),
                         'a [http://x]')

    def test_bold_stars_become_b_tags(self):
        self.assertEqual(spaced_update.inline_markup('**bold**'),
                         '<b>bold</b>')

    def test_backticks_become_tt_tags(self):
        self.assertEqual(spaced_update.inline_markup('`code`'), '<tt>code</tt>')

    def test_the_measured_release_note_line(self):
        self.assertEqual(
            spaced_update.inline_markup('<b>& see **bold** `code` [a](http://x)'),
            '&lt;b&gt;&amp; see <b>bold</b> <tt>code</tt> a [http://x]')


@unittest.skipIf(spaced_update is None, 'spaced-update.py does not import offline')
class RenderNotesLineTests(unittest.TestCase):
    def test_blank_lines_render_empty(self):
        self.assertEqual(spaced_update.render_notes_line(''), '')
        self.assertEqual(spaced_update.render_notes_line('   '), '')

    def test_one_and_two_hashes_are_x_large(self):
        self.assertEqual(spaced_update.render_notes_line('# Single'),
                         '<span size="x-large" weight="bold">Single</span>')
        self.assertEqual(spaced_update.render_notes_line('## Two'),
                         '<span size="x-large" weight="bold">Two</span>')

    def test_three_to_six_hashes_are_large(self):
        self.assertEqual(spaced_update.render_notes_line('### Sub'),
                         '<span size="large" weight="bold">Sub</span>')
        self.assertEqual(spaced_update.render_notes_line('###### Six'),
                         '<span size="large" weight="bold">Six</span>')

    def test_more_than_six_hashes_is_not_a_heading(self):
        self.assertEqual(spaced_update.render_notes_line('####### Seven'),
                         '####### Seven')

    def test_the_line_is_stripped_before_matching(self):
        self.assertEqual(spaced_update.render_notes_line('  ## spaced  '),
                         '<span size="x-large" weight="bold">spaced</span>')

    def test_heading_content_goes_through_inline_markup(self):
        self.assertEqual(spaced_update.render_notes_line('## **T**'),
                         '<span size="x-large" weight="bold"><b>T</b></span>')

    def test_dash_space_becomes_bullet_and_figure_space(self):
        self.assertEqual(spaced_update.render_notes_line('- item'),
                         '\u2022\u2007item')
        self.assertEqual(spaced_update.render_notes_line('-  double space'),
                         '\u2022\u2007 double space')

    def test_bullet_prefix_is_exactly_bullet_plus_u2007(self):
        rendered = spaced_update.render_notes_line('- item')
        self.assertEqual(rendered[:2], '\u2022\u2007')

    def test_dash_without_space_stays_plain_text(self):
        self.assertEqual(spaced_update.render_notes_line('-single'), '-single')
        self.assertEqual(spaced_update.render_notes_line('-\tb'), '-\tb')

    def test_plain_text_passes_through_inline_markup(self):
        self.assertEqual(spaced_update.render_notes_line('plain text'),
                         'plain text')


@unittest.skipIf(spaced_update is None, 'spaced-update.py does not import offline')
class FlatpakScopeTests(unittest.TestCase):
    def test_user_and_system_pass_through(self):
        self.assertEqual(spaced_update.flatpak_scope('user'), '--user')
        self.assertEqual(spaced_update.flatpak_scope('system'), '--system')

    def test_a_named_installation_becomes_installation_option(self):
        self.assertEqual(spaced_update.flatpak_scope('gnome'),
                         '--installation=gnome')
        self.assertEqual(spaced_update.flatpak_scope('3.26'),
                         '--installation=3.26')
        self.assertEqual(spaced_update.flatpak_scope('gnome-runtime'),
                         '--installation=gnome-runtime')

    def test_a_scope_that_is_not_a_single_word_raises(self):
        with self.assertRaises(ValueError) as raised:
            spaced_update.flatpak_scope('bad scope')
        self.assertEqual(str(raised.exception),
                         'Invalid Flatpak installation: bad scope')

    def test_the_empty_scope_raises(self):
        with self.assertRaises(ValueError) as raised:
            spaced_update.flatpak_scope('')
        self.assertEqual(str(raised.exception),
                         'Invalid Flatpak installation: ')

    def test_shell_metacharacters_raise_with_the_scope_echoed(self):
        with self.assertRaises(ValueError) as raised:
            spaced_update.flatpak_scope('user; rm -rf /')
        self.assertEqual(str(raised.exception),
                         'Invalid Flatpak installation: user; rm -rf /')


if __name__ == '__main__':
    unittest.main()
