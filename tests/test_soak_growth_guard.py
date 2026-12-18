"""Offline guard for scripts/vm/soak/analyze-soak.py's memory-growth verdict.

The soak gate fails a run on sustained RSS growth. A one-time startup step -
the desktop's compositor, Xorg and screensaver together allocate a few tens of
MB once the desktop finishes coming up, about three minutes after autologin -
followed by a flat plateau is not a leak, but a single least-squares fit over
the whole short-soak window reads the step as sustained growth. This file feeds
synthetic RSS series through memory_checks in-process and pins both halves of
the rule: a settled step does not fail the gate, a real leak does. No VM, no
network, nothing executed.
"""
import importlib.util
import os
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ANALYZE = ROOT / 'scripts/vm/soak/analyze-soak.py'
BUDGETS = ROOT / 'config/memory-budgets.txt'

spec = importlib.util.spec_from_file_location('soak_analyze', str(ANALYZE))
analyze = importlib.util.module_from_spec(spec)
spec.loader.exec_module(analyze)

T0 = 1_700_000_000
OFFSETS = list(range(0, 600, 30))  # the sampler's 30-second cadence, 10 minutes


def growth_failures(rss_kb_by_offset):
    """Run the growth and budget checks over one synthetic process."""
    pid = '4242'
    points = [(T0 + offset, rss_kb_by_offset[offset]) for offset in OFFSETS]
    with tempfile.TemporaryDirectory() as tmp:
        last_ps = os.path.join(tmp, 'last.ps')
        with open(last_ps, 'w', encoding='utf-8') as handle:
            handle.write('1 0 root init init [2]\n')
            handle.write('%s 1 root tester /usr/sbin/tester\n' % pid)
        samples = [(T0 + offset, last_ps, '') for offset in OFFSETS]
        failures, _lines = analyze.memory_checks(
            samples, {pid: points}, {pid: 'tester'},
            {'budgets': str(BUDGETS), 'lifecycle': '', 'report': tmp})
    return [failure for failure in failures
            if failure.startswith('memory growth')]


class SettledStartupStepTest(unittest.TestCase):
    def test_a_step_that_plateaus_is_not_growth(self):
        # Flat at 100 MB, a +60 MB step at three minutes, then flat: the
        # whole-window fit is far above the limit, the recent fit is zero.
        series = {offset: 100 * 1024 for offset in OFFSETS if offset <= 150}
        series.update({offset: 160 * 1024 for offset in OFFSETS if offset > 150})
        self.assertEqual(growth_failures(series), [])

    def test_the_whole_window_fit_alone_would_have_failed(self):
        # The same series, pinned so the test above stays meaningful: if the
        # fit stops reading the step as growth, this assertion fails first.
        series = {offset: 100 * 1024 for offset in OFFSETS if offset <= 150}
        series.update({offset: 160 * 1024 for offset in OFFSETS if offset > 150})
        points = [(T0 + offset, series[offset]) for offset in OFFSETS]
        first = T0 + 120  # the analyzer drops a 120-second warm-up
        window = [(epoch - T0) / 60.0 for epoch, _rss in points if epoch >= first]
        ys = [rss for epoch, rss in points if epoch >= first]
        mean_x = sum(window) / len(window)
        mean_y = sum(ys) / len(ys)
        denom = sum((x - mean_x) ** 2 for x in window)
        slope = sum((x - mean_x) * (y - mean_y)
                    for x, y in zip(window, ys)) / denom * 30.0
        self.assertGreater(slope, analyze.GROWTH_LIMIT_KB)


class SustainedGrowthTest(unittest.TestCase):
    def test_a_real_leak_still_fails(self):
        # One MB a minute for the whole soak: 30 MB over the 30-minute scale.
        series = {offset: int((50 + offset / 60.0) * 1024) for offset in OFFSETS}
        failures = growth_failures(series)
        self.assertEqual(len(failures), 1)
        self.assertIn('tester', failures[0])


if __name__ == '__main__':
    unittest.main()