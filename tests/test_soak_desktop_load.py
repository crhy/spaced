"""The soak judges a desktop in use (scripts/vm/soak/guest-desktop-load.sh):
the load's own browser and game are kept out of the leak verdict, every Spaced
process is still judged, and a soak whose load never ran fails."""
import importlib.util
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ANALYZE = ROOT / 'scripts/vm/soak/analyze-soak.py'
BUDGETS = ROOT / 'config/memory-budgets.txt'
WORKLOAD = ROOT / 'config/soak-workload.txt'
LOAD = ROOT / 'scripts/vm/soak/guest-desktop-load.sh'

spec = importlib.util.spec_from_file_location('soak_analyze_load', str(ANALYZE))
analyze = importlib.util.module_from_spec(spec)
spec.loader.exec_module(analyze)

T0 = 1_700_000_000
OFFSETS = list(range(0, 1200, 30))  # a 20-minute soak


def growth_failures(name):
    """One process leaking 2 MB a minute, named NAME."""
    pid = '4242'
    points = [(T0 + o, int((100 + 2 * o / 60.0) * 1024)) for o in OFFSETS]
    patterns, _required = analyze.load_workload(str(WORKLOAD))
    with tempfile.TemporaryDirectory() as tmp:
        last_ps = os.path.join(tmp, 'last.ps')
        with open(last_ps, 'w', encoding='utf-8') as handle:
            handle.write('%s 1 user %s /app/%s\n' % (pid, name, name))
        samples = [(T0 + o, last_ps, '') for o in OFFSETS]
        failures, _lines = analyze.memory_checks(
            samples, {pid: points}, {pid: name},
            {'budgets': str(BUDGETS), 'lifecycle': '', 'report': tmp, 'workload': patterns})
    return [f for f in failures if f.startswith('memory growth')]


class LoadProcessesTest(unittest.TestCase):
    def test_the_browser_growing_is_not_a_spaced_leak(self):
        self.assertEqual(growth_failures('brave'), [])
        self.assertEqual(growth_failures('brutalchess'), [])

    def test_a_spaced_process_growing_under_load_still_fails(self):
        self.assertEqual(len(growth_failures('caja')), 1)
        self.assertEqual(len(growth_failures('mate-panel')), 1)


class LoadProofTest(unittest.TestCase):
    def proof(self, text):
        _patterns, required = analyze.load_workload(str(WORKLOAD))
        with tempfile.TemporaryDirectory() as tmp:
            if text is not None:
                Path(tmp, 'workload.log').write_text(text, encoding='utf-8')
            failures, _lines = analyze.workload_checks(tmp, required)
        return failures

    def test_no_load_fails(self):
        self.assertTrue(self.proof(None))

    def test_too_little_load_fails(self):
        self.assertTrue(any('chess-game' in f for f in self.proof('00:00:01 site-ok Spaced Linux\n')))

    def test_a_full_load_passes(self):
        _patterns, required = analyze.load_workload(str(WORKLOAD))
        text = ''.join('00:00:01 %s x\n' % action for action, n in required.items() for _ in range(n))
        self.assertEqual(self.proof(text), [])


class RegressionCheckTest(unittest.TestCase):
    def run_checks(self, text):
        _patterns, required = analyze.load_workload(str(WORKLOAD))
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, 'workload.log').write_text(text, encoding='utf-8')
            return analyze.workload_checks(tmp, required)[0]

    def test_a_failed_regression_check_fails_the_soak(self):
        failures = self.run_checks('00:00:01 regress-FAIL panel-applets windows=7 thin=2\n')
        self.assertTrue(any('panel-applets failed: windows=7 thin=2' in f for f in failures))

    def test_every_past_bug_has_a_check_in_the_load(self):
        text = LOAD.read_text(encoding='utf-8')
        for name, issue in (('panel-applets', '#601'), ('theme-monitor', '#398'), ('tray', '#513'),
                            ('doc-portal', '#436'), ('desktop-icons', '#540'), ('dock-theme', '#583'),
                            ('no-share-icon', '#442'), ('samba-speed', '#363'), ('cjk-fonts', '#456'),
                            ('lock-picture', '#590'), ('logs-and-crashes', '#527')):
            self.assertIn('check %s ' % name, text)
            self.assertIn(issue, text)


class RealNetworkTest(unittest.TestCase):
    def failures(self, text):
        _patterns, required = analyze.load_workload(str(WORKLOAD))
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, 'workload.log').write_text(text, encoding='utf-8')
            return [f for f in analyze.workload_checks(tmp, required)[0] if 'real-' in f]

    def test_no_real_network_means_no_real_network_checks(self):
        self.assertEqual(self.failures('00:00:01 real-network none\n'), [])

    def test_a_found_printer_must_keep_working(self):
        found = self.failures('00:00:01 real-printer-found real-Brother 192.168.88.175\n')
        self.assertTrue(any('regress-ok:real-printer' in f for f in found))
        ok = '00:00:01 real-printer-found real-Brother 192.168.88.175\n' + \
             '00:00:02 regress-ok real-printer queue=real-Brother\n' * 3
        self.assertEqual(self.failures(ok), [])

    def test_the_real_printer_is_never_printed_on(self):
        text = LOAD.read_text(encoding='utf-8')
        self.assertIn('lp -d "$q" -H hold', text)
        self.assertIn('cancel "$id"', text)
        gate = (ROOT / 'scripts/vm/soak-gate.sh').read_text(encoding='utf-8')
        self.assertIn('avahi-browse -rtp _ipp._tcp', gate)
        self.assertIn('--network-conf "$NETWORK_CONF"', gate)


class GrowthLimitTest(unittest.TestCase):
    def test_compiz_has_a_wider_limit_only_under_the_load_and_a_hard_budget(self):
        _patterns, required = analyze.load_workload(str(WORKLOAD))
        self.assertEqual(required['growth-limit:compiz'], 200)
        budgets = dict((n, b) for n, b, _c in analyze.load_budgets(str(BUDGETS)))
        self.assertEqual(budgets['compiz'], 600)

    def test_compiz_growing_faster_than_the_load_limit_still_fails(self):
        pid = '7'
        points = [(T0 + o, int((150 + 10 * o / 60.0) * 1024)) for o in OFFSETS]  # 300 MB/30 min
        with tempfile.TemporaryDirectory() as tmp:
            last_ps = os.path.join(tmp, 'last.ps')
            Path(last_ps).write_text('7 1 user compiz compiz\n', encoding='utf-8')
            failures, _lines = analyze.memory_checks(
                [(T0 + o, last_ps, '') for o in OFFSETS], {pid: points}, {pid: 'compiz'},
                {'budgets': str(BUDGETS), 'lifecycle': '', 'report': tmp, 'workload': [],
                 'growth_limits': {'compiz': 200 * 1024}})
        self.assertTrue(any(f.startswith('memory growth: compiz') for f in failures))


class SoakReportTest(unittest.TestCase):
    def test_the_report_has_every_section_and_the_details(self):
        _patterns, required = analyze.load_workload(str(WORKLOAD))
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, 'workload.log').write_text(
                '10:00:00 load start: 20 minutes, 13 sites\n'
                '10:00:01 round-start 1\n'
                '10:00:01 system round=1 load1=1.20 mem_avail_mb=2100 swap_used_mb=0 root_used_pct=31 procs=230\n'
                '10:00:09 site-ok https://spacedlinux.com/ | Spaced Linux\n'
                '10:00:30 samba-copied 40 files round 1 41.5 MB/s\n'
                '10:00:31 regress-FAIL panel-applets windows=7 thin=2 start=7\n'
                '10:02:00 screenshot screens/round-1.png\n'
                '10:02:01 round-start 2\n', encoding='utf-8')
            Path(tmp, 'actions.log').write_text('gio: Operation not supported\n', encoding='utf-8')
            Path(tmp, 'last.rss').write_text('100 51200\n', encoding='utf-8')
            samples = [(1, '', str(Path(tmp, 'last.rss'))), (1200, '', str(Path(tmp, 'last.rss')))]
            report = '\n'.join(analyze.soak_report(tmp, samples, {}, {'100': 'caja'}, required))
        for text in ('## Rounds', '| 1 | 10:00:01 | 120 s | 1.20 | 2100 |', '[screens/round-1.png]',
                     '## Regression checks', '| panel-applets | 0 | **1** |',
                     '| https://spacedlinux.com/ | 1 | 0 | Spaced Linux |',
                     'median 41.5', '| caja | 100 | 50.0 |', 'gio: Operation not supported'):
            self.assertIn(text, report)


class LoadScriptTest(unittest.TestCase):
    def test_it_parses_and_uses_brave_not_firefox(self):
        subprocess.run(['bash', '-n', str(LOAD)], check=True)
        text = LOAD.read_text(encoding='utf-8')
        self.assertIn('flatpak install --system -y --noninteractive flathub com.brave.Browser', text)
        self.assertNotIn('firefox', text.lower())
        self.assertIn('brutalchess --player1=brutal --player2=random', text)
        for site in ('https://spacedlinux.com/', 'https://rhydesk.com/', 'https://coinkitty.org/'):
            self.assertIn(site, text)
        # rhY's list for the soak: Samba copy and paste, Caja, Pluma, local
        # copies and deletes, a Timeshift snapshot, and more.
        for action in ('samba-copied', 'local-copied', 'caja-browsed', 'pluma-saved',
                       'timeshift-snapshot', 'timeshift-deleted', 'archive-made',
                       'theme-switched', 'unlocked', 'update-checked', 'sound-played'):
            self.assertIn('log "%s' % action, text)
        workload = WORKLOAD.read_text(encoding='utf-8')
        for action in ('samba-copied', 'chess-game', 'site-ok', 'regress-ok:first-restore-point'):
            self.assertIn('require %s ' % action, workload)
        # The soak's own snapshot is reported, not required, and says why.
        self.assertNotIn('require timeshift-snapshot', workload)
        self.assertIn('Backup location not mounted', workload)

    def test_the_release_gate_soaks_twenty_minutes_under_load(self):
        gate = (ROOT / 'scripts/release-gate.sh').read_text(encoding='utf-8')
        self.assertIn('env SOAK_MINUTES=20 bash scripts/vm/soak-gate.sh', gate)
        soak = (ROOT / 'scripts/vm/soak-gate.sh').read_text(encoding='utf-8')
        self.assertIn('SOAK_DESKTOP_LOAD=${SOAK_DESKTOP_LOAD:-1}', soak)
        self.assertIn('--workload "$WORKLOAD"', soak)


if __name__ == '__main__':
    unittest.main()
