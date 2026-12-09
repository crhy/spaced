"""Offline in-process guards for scripts/vm/bench/compare.py's pure helpers.

test_bench_matrix.py drives the comparator only as a subprocess (CLI stdout and
exit codes) and never pins median, format_value, medians_for, gather, collect
or write_svg; this file pins those directly, feeding synthetic rows and reading
the SVG written to a tmp path. No VM, no network, nothing executed.
"""
import contextlib
import importlib.util
import io
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COMPARATOR = ROOT / 'scripts/vm/bench/compare.py'

spec = importlib.util.spec_from_file_location('bench_compare', str(COMPARATOR))
compare = importlib.util.module_from_spec(spec)
spec.loader.exec_module(compare)


class MedianTest(unittest.TestCase):
    def test_even_length_averages_the_two_middle(self):
        self.assertEqual(compare.median([4, 6]), 5.0)
        self.assertEqual(compare.median([1, 2, 3, 4]), 2.5)

    def test_odd_length_takes_the_middle(self):
        self.assertEqual(compare.median([3, 1, 2]), 2)

    def test_single_value_returns_it_unchanged(self):
        self.assertEqual(compare.median([5]), 5)
        self.assertIsInstance(compare.median([5]), int)

    def test_order_does_not_matter_for_odd(self):
        self.assertEqual(compare.median([9, 1, 5]), 5)


class FormatValueTest(unittest.TestCase):
    def test_integer_valued_drops_the_decimals(self):
        self.assertEqual(compare.format_value(3.0), '3')
        self.assertEqual(compare.format_value(3), '3')
        self.assertEqual(compare.format_value(480.0), '480')

    def test_other_values_get_two_decimals(self):
        self.assertEqual(compare.format_value(1.5), '1.50')
        self.assertEqual(compare.format_value(2.25), '2.25')
        self.assertEqual(compare.format_value(0.1), '0.10')


class MediansForTest(unittest.TestCase):
    def setUp(self):
        self.data = {
            'a': {'mem_used_mib': [10.0, 20.0], 'process_count': [2.0]},
            'b': {'mem_used_mib': [30.0]},
            'c': {},
        }

    def test_text_metric_returns_empty_dict(self):
        self.assertEqual(compare.medians_for(self.data, ['a', 'b'], 'pkg_manager'), {})

    def test_median_per_os_with_data(self):
        self.assertEqual(
            compare.medians_for(self.data, ['a', 'b'], 'mem_used_mib'),
            {'a': 15.0, 'b': 30.0},
        )

    def test_os_without_the_metric_is_absent_not_zero(self):
        medians = compare.medians_for(self.data, ['a', 'b', 'c'], 'process_count')
        self.assertEqual(medians, {'a': 2.0})
        self.assertNotIn('b', medians)
        self.assertNotIn('c', medians)


class GatherTest(unittest.TestCase):
    def test_text_metric_kept_as_raw_string(self):
        rows = [{'os_label': 'a', 'pkg_manager': 'apt'}]
        self.assertEqual(compare.gather(rows)['a']['pkg_manager'], 'apt')

    def test_numeric_metric_floats_and_junk_skipped(self):
        rows = [{'os_label': 'a', 'process_count': '42', 'mem_used_mib': 'n/a'}]
        values = compare.gather(rows)['a']
        self.assertEqual(values['process_count'], [42.0])
        self.assertNotIn('mem_used_mib', values)

    def test_empty_cells_skipped(self):
        rows = [{'os_label': 'a', 'process_count': '', 'top10_rss_kib': '  '}]
        values = compare.gather(rows)['a']
        self.assertNotIn('process_count', values)
        self.assertNotIn('top10_rss_kib', values)

    def test_repeated_rows_of_one_os_append(self):
        rows = [{'os_label': 'a', 'process_count': '10'},
                {'os_label': 'a', 'process_count': '20'}]
        self.assertEqual(compare.gather(rows)['a']['process_count'], [10.0, 20.0])

    def test_rows_keep_their_order(self):
        rows = [{'os_label': 'a', 'process_count': '30'},
                {'os_label': 'b', 'process_count': '40'},
                {'os_label': 'a', 'process_count': '10'}]
        data = compare.gather(rows)
        self.assertEqual(list(data), ['a', 'b'])
        self.assertEqual(data['a']['process_count'], [30.0, 10.0])


class CollectTest(unittest.TestCase):
    HEADER = 'os_label\tpkg_manager\tprocess_count\n'

    def test_missing_path_prints_skip_and_is_dropped(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / 'nope.tsv'
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                rows, _ = compare.collect(
                    ['--repo', str(tmp), str(missing)])
            self.assertIn(f'SKIP: {missing} no such TSV file', out.getvalue())
            self.assertEqual(rows, [])

    def test_rows_without_os_label_are_dropped(self):
        with tempfile.TemporaryDirectory() as tmp:
            tsv = Path(tmp) / 'row.tsv'
            tsv.write_text(self.HEADER + 'a\tapt\t10\n\tapt\t30\n',
                           encoding='utf-8')
            rows, _ = compare.collect(['--repo', str(tmp), str(tsv)])
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]['os_label'], 'a')

    def test_default_svg_path_is_build_bench_compare_svg(self):
        with tempfile.TemporaryDirectory() as tmp:
            with contextlib.redirect_stdout(io.StringIO()):
                _, svg = compare.collect(['--repo', str(tmp)])
            self.assertEqual(svg, Path(tmp) / 'build/bench/compare.svg')


class WriteSvgTest(unittest.TestCase):
    def test_bars_best_label_refused_block_and_theme_colours(self):
        data = {
            'good': {'uptime_at_desktop_ready_s': [3.0]},
            'slow': {'uptime_at_desktop_ready_s': [5.0]},
        }
        with tempfile.TemporaryDirectory() as tmp:
            svg_path = Path(tmp) / 'nested/compare.svg'
            compare.write_svg(svg_path, data, ['good', 'slow'],
                              ['uptime_at_desktop_ready_s'], ['package_count'])
            svg = svg_path.read_text(encoding='utf-8')
        self.assertTrue(svg.startswith('<svg xmlns='))
        self.assertTrue(svg.endswith('</svg>\n'))
        # best bar (min value) uses the lighter theme colour and says "best"
        best_rows = [line for line in svg.splitlines()
                     if f'fill="{compare.BEST_BAR}"' in line
                     and 'height="16"' in line]
        other_rows = [line for line in svg.splitlines()
                      if f'fill="{compare.OTHER_BAR}"' in line
                      and 'height="16"' in line]
        self.assertEqual(len(best_rows), 1)
        self.assertEqual(len(other_rows), 1)
        self.assertIn('>3  best</text>', svg)
        self.assertIn('>5</text>', svg)
        # bar widths scale to the maximum: 480 for the max, 480*3/5 for the min
        self.assertIn('width="480.0"', svg)
        self.assertIn('width="288.0"', svg)
        # refused metric (fewer than two OSes) lands in its own block
        self.assertIn('not ranked, fewer than two OSes measured:', svg)
        self.assertIn('package_count', svg)
        # metatheme colours
        for colour in (compare.BACKGROUND, compare.TRACK, compare.TEXT):
            self.assertIn(colour, svg)


if __name__ == '__main__':
    unittest.main()
