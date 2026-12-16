"""Issue #441: the default CUPS test page is Spaced-branded and useful."""
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
PDF = ROOT / 'overlays/usr/share/cups/data/default-testpage.pdf'
GENERATOR = ROOT / 'scripts/make-testpage.py'


class PrinterTestPageTests(unittest.TestCase):
    def test_shipped_page_is_a_substantial_pdf(self):
        data = PDF.read_bytes()
        self.assertTrue(data.startswith(b'%PDF-'))
        self.assertGreater(len(data), 40_000)
        self.assertNotIn(b'Debian', data)

    def test_generator_contains_spaced_branding_and_diagnostic_patterns(self):
        source = GENERATOR.read_text(encoding='utf-8')
        self.assertIn('Spaced Linux - printer test page', source)
        self.assertIn('grey_wheel(', source)
        self.assertIn('half_screen_circle(', source)
        self.assertIn('ruler(ctx, "top")', source)
        for colour in ('Cyan', 'Magenta', 'Yellow', 'Black',
                       'Red', 'Green', 'Blue'):
            self.assertIn(f'("{colour}"', source)


if __name__ == '__main__':
    unittest.main()
