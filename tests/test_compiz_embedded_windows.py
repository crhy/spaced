"""Issue #601: Compiz managed panel applets whose windows were already inside the panel, and the Menu came up blank.

The patches are applied to the pinned upstream sources, and the patched code is read back from there.
"""
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CORE = ROOT / 'patches/compiz'
PLUGINS = ROOT / 'patches/compiz-plugins-main'


def function(source, name):
    """The body of a C function: from its name at the start of a line to the closing brace in column one."""
    match = re.search(rf'^{re.escape(name)} [(].*?^[}}]', source, re.MULTILINE | re.DOTALL)
    return match.group(0) if match else ''


def patched_file(patches, name):
    """The hunks of one file, as the patches leave them: context and added lines."""
    text = []
    for patch in sorted(patches.glob('*.patch')):
        inside = False
        for line in patch.read_text().splitlines():
            if line.startswith('+++ '):
                inside = line.split('\t')[0].endswith(name)
            elif line.startswith(('diff ', '--- ')):
                inside = False
            elif inside and line[:1] in ('+', ' '):
                text.append(line[1:])
    return '\n'.join(text)


class EmbeddedWindows(unittest.TestCase):
    def test_a_window_inside_another_one_is_not_managed(self):
        code = patched_file(CORE, 'src/window.c')
        self.assertIn('return parent == screen->root;', code)
        self.assertRegex(code, r'else if \(!isTopLevelWindow \(screen, id\)\)')
        for guard in (r'if \(topLevel\)\s+XSelectInput', r'if \(topLevel\)\s+XGrabButton', r'shapeExtension && topLevel'):
            self.assertRegex(code, guard)

    def test_no_made_up_size_for_a_window_inside_another_one(self):
        code = patched_file(CORE, 'src/window.c')
        after = code[code.index('XConfigureEvent xev;'):]
        self.assertLess(after.index('if (!isTopLevelWindow (w->screen, w->id))'), after.index('xev.type   = ConfigureNotify;'))

    def test_focuspoll_stops_before_it_uses_a_missing_bus(self):
        code = patched_file(PLUGINS, 'src/focuspoll/accessibilitywatcher.cpp')
        self.assertLess(code.index('if (!dbus)'), code.index('atspi_set_main_context (g_main_context_default ());'))

    def test_all_patches_apply_to_the_pinned_sources(self):
        for script, marker in (('build-compiz.sh', 'src/window.c'), ('build-compiz-plugins-main.sh', 'src/focuspoll/accessibilitywatcher.cpp')):
            with self.subTest(script), tempfile.TemporaryDirectory() as tmp:
                run = subprocess.run(['bash', str(ROOT / 'scripts/iso' / script), '--prepare-only', tmp],
                                     capture_output=True, text=True, check=False)
                if 'curl: (' in run.stderr:
                    self.skipTest('the pinned sources cannot be downloaded here')
                self.assertEqual(run.returncode, 0, run.stderr[-2000:])
                source = Path((Path(tmp) / 'prepared-source').read_text().strip())
                text = (source / marker).read_text(errors='replace')
                if marker.endswith('window.c'):
                    self.assertIn('isTopLevelWindow (screen, id)', function(text, 'addWindow'))
                    self.assertIn('isTopLevelWindow (w->screen, w->id)', function(text, 'sendConfigureNotify'))
                else:
                    self.assertIn('if (!focusListener)', text)


if __name__ == '__main__':
    unittest.main()
