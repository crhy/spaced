"""Issue #495: the "Print Test Page" stall must be reported, and a dnssd://
queue that CANNOT resolve must be offered a working fallback - never silently.

overlays/usr/lib/spaced-linux/spaced-print-stall watches the job that was just
submitted and, when the queue's device URI is a DNS-SD name the machine CANNOT
resolve (the issue's machine: Bonjour announcements never arrive), shows the
reason CUPS left on the job and offers to re-point the queue to
ipp://<last-resolved-IP>/ipp/print when that address still answers IPP.  The
pure parsing/URI functions mirror the CUPS and avahi contracts; the watcher
tests below drive cmd_watch with a scripted fake CUPS connection and fake
zenity/avahi-browse/ipptool on PATH, so nothing here needs a display, a
network, or a real cupsd.  The real button path under Xvfb is proven by
tests/test_print_stall_button.py."""
import importlib.machinery
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import time
import types
import unittest


ROOT = Path(__file__).resolve().parents[1]
STALL = ROOT / 'overlays/usr/lib/spaced-linux/spaced-print-stall'

# The issue's own queue URI and the printer it resolved to on rhY's network.
ISSUE_URI = ('dnssd://Brother%20HL-L2480DW._ipp._tcp.local/'
             '?uuid=e3248000-80ce-11db-8000-94ddf8e825fd')
ISSUE_BROWSE_LINE = ('=;wlan0;IPv4;Brother\\032HL-L2480DW;_ipp._tcp;local;'
                     'BRN94DDF8E825FD.local;192.168.88.175;631;'
                     '"rp=ipp/print" "txtvers=1"')
ISSUE_FALLBACK = 'ipp://192.168.88.175/ipp/print'
# A queue whose DNS-SD instance the scripted avahi output does NOT carry:
# live discovery then finds nothing, exactly like the issue's machine.
GHOST_URI = ISSUE_URI.replace('Brother%20HL-L2480DW', 'Spaced%20Nonexistent')


def load_stall():
    # The helper has no .py suffix (it ships as /usr/lib/spaced-linux/
    # spaced-print-stall), so spec_from_file_location needs an explicit
    # SourceFileLoader. dont_write_bytecode keeps the overlay directory free
    # of __pycache__ pollution.
    sys.dont_write_bytecode = True
    loader = importlib.machinery.SourceFileLoader('spaced_print_stall',
                                                  str(STALL))
    spec = importlib.util.spec_from_file_location('spaced_print_stall',
                                                  str(STALL), loader=loader)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class FakeCupsMixin:
    """Installs a scripted cups module and restores whatever was there."""

    def use_cups(self, connection):
        stub = types.ModuleType('cups')

        class IPPError(Exception):
            pass

        class HTTPError(Exception):
            pass

        stub.Connection = lambda: connection
        stub.setServer = lambda *a: None
        stub.setPort = lambda *a: None
        stub.setPasswordCB = lambda fn: None
        stub.setUser = lambda user: None
        stub.IPPError = IPPError
        stub.HTTPError = HTTPError
        saved = sys.modules.get('cups')
        sys.modules['cups'] = stub
        self.addCleanup(self.restore_cups, saved)

    def restore_cups(self, saved):
        if saved is None:
            sys.modules.pop('cups', None)
        else:
            sys.modules['cups'] = saved


class FakeConnection:
    def __init__(self, current):
        self.current = current

    def getPrinters(self):
        return self.current['printers']

    def getPrinterAttributes(self, name):
        return self.current['printers'][name]

    def getJobs(self, which='not-completed', **_kw):
        return sorted(self.current['jobs'])

    def getJobAttributes(self, job_id):
        return self.current['jobs'][job_id]

    def setPrinterDevice(self, name, uri):
        self.current['repoints'].append((name, uri))
        self.current['printers'][name] = dict(self.current['printers'][name],
                                              **{'device-uri': uri})
        # CUPS restarts the stalled job on the new device URI; the scripted
        # outcome above is what the fake then reports.
        for job_id, attrs in list(self.current['jobs'].items()):
            if attrs.get('job-printer-uri', '').endswith('/printers/' + name):
                self.current['jobs'][job_id] = dict(
                    attrs, **{'job-state': 9,
                              'job-state-reasons':
                                  ['job-completed-successfully']})


class PrintStallParsingTests(unittest.TestCase):
    """The contracts the helper was read from: CUPS http-support.c and the
    avahi 0.8 domain.c/strlst.c escaping, plus the CUPS job states."""

    @classmethod
    def setUpClass(cls):
        cls.stall = load_stall()

    def test_the_issue_uri_parses_the_way_cups_parses_it(self):
        parsed = self.stall.parse_dnssd_uri(ISSUE_URI)
        self.assertEqual(parsed, {'instance': 'Brother HL-L2480DW',
                                  'regtype': '_ipp._tcp',
                                  'domain': 'local',
                                  'uuid': 'e3248000-80ce-11db-8000-94ddf8e825fd'})

    def test_non_dnssd_and_malformed_uris_parse_to_none(self):
        for uri in ('ipp://192.168.88.175/ipp/print',
                    'dnssd://nosep._tcp.local/',
                    'dnssd://._tcp.local/',
                    'dnssd://'):
            self.assertIsNone(self.stall.parse_dnssd_uri(uri), uri)

    def test_avahi_browse_line_unescapes_and_splits(self):
        entry = self.stall.parse_browse_line(ISSUE_BROWSE_LINE)
        self.assertEqual(entry['event'], '=')
        self.assertEqual(entry['name'], 'Brother HL-L2480DW')
        self.assertEqual(entry['type'], '_ipp._tcp')
        self.assertEqual(entry['address'], '192.168.88.175')
        self.assertEqual(entry['port'], 631)

    def test_avahi_escaping_round_trips(self):
        # avahi 0.8 domain.c: "\\." and "\\\\" are escaped characters, every
        # other byte outside [A-Za-z0-9_-] is a \\NNN decimal escape.
        self.assertEqual(self.stall.unescape_avahi_label('a\\032b'), 'a b')
        self.assertEqual(self.stall.unescape_avahi_label('a\\.b'), 'a.b')
        self.assertEqual(self.stall.unescape_avahi_label('a\\\\b'), 'a\\b')
        self.assertEqual(self.stall.unescape_avahi_label('plain-1'), 'plain-1')

    def test_txt_survives_a_semicolon_inside_the_service_record(self):
        # The parsable TXT field may itself contain ";", so only the first
        # nine fields are split; txt_value still finds rp.
        line = ('=;eth0;IPv4;P;_ipp._tcp;local;h.local;10.0.0.5;631;'
                '"rp=ipp/print;not-a-field" "txtvers=1"')
        entry = self.stall.parse_browse_line(line)
        self.assertEqual(self.stall.txt_value(entry['txt'], 'rp'),
                         'ipp/print;not-a-field')

    def test_fallback_uri_matches_the_proven_workaround(self):
        entry = self.stall.parse_browse_line(ISSUE_BROWSE_LINE)
        self.assertEqual(self.stall.fallback_uri(entry), ISSUE_FALLBACK)
        # A non-default service port is kept; the scheme default is left off.
        entry['port'] = 8631
        self.assertEqual(self.stall.fallback_uri(entry),
                         'ipp://192.168.88.175:8631/ipp/print')

    def test_job_states_are_the_cups_ones(self):
        # pycups/IPP job states, verified against a live cupsd: 3 pending,
        # 4 held, 5 processing, 6 stopped, 7 canceled, 8 aborted, 9 done.
        classify = self.stall.classify_job_state
        self.assertEqual(classify(9), 'completed')
        for state in (6, 7, 8):
            self.assertEqual(classify(state), 'ended')
        for state in (3, 4, 5):
            self.assertEqual(classify(state), 'unfinished')
        self.assertIsNone(classify(0))

    def test_error_message_prefers_the_printer_state_message(self):
        attrs = {'job-printer-state-message': ' Unable to locate printer.',
                 'job-state-message': 'stopped'}
        self.assertEqual(self.stall.job_error_message(attrs),
                         ' Unable to locate printer.')
        self.assertEqual(self.stall.job_error_message({}), '')


class WatchTests(FakeCupsMixin, unittest.TestCase):
    """cmd_watch against a scripted fake CUPS and fake zenity/avahi-browse/
    ipptool: a stalled dnssd job is reported with its reason and the
    re-point is offered only after an explicit yes."""

    @classmethod
    def setUpClass(cls):
        cls.stall = load_stall()

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.state = Path(self.temp.name)
        self.fakebin = self.state / 'bin'
        self.fakebin.mkdir()
        self.log = self.state / 'calls.log'
        self.record = self.state / 'records.json'
        self.probe_test = self.state / 'probe.test'
        self.probe_test.write_text('')
        self.stall.IPPTOOL_PROBE = str(self.probe_test)

        def fake(name, body):
            path = self.fakebin / name
            path.write_text('#!/bin/bash\n' + body + '\n')
            path.chmod(0o755)

        def logging(name):
            # One log line per call with any newlines inside the arguments
            # flattened to spaces, so a multi-line --text stays one record.
            # Pure bash (no tr/sed): the fake bin is the whole PATH here.
            return "flat=\"${*//$'\\n'/ }\"; printf '%s %s\\n' '" + name + \
                "' \"$flat\" >> \"$TEST_STATE/calls.log\""

        fake('zenity', '\n'.join([
            logging('zenity'),
            'case "$1" in',
            '  --question) exit "${ZENITY_QUESTION_RC:-0}" ;;',
            '  --password) printf \'secret\\n\' ;;',
            '  *) : ;;',
            'esac',
            'exit 0',
        ]))
        fake('avahi-browse', '\n'.join([
            logging('avahi-browse'),
            'if [ -n "${AVAHIBROWSE_OUTPUT+set}" ]; then',
            '  out="$AVAHIBROWSE_OUTPUT"',
            'else',
            "  out='" + ISSUE_BROWSE_LINE + "'",
            'fi',
            'printf \'%s\\n\' "$out"',
        ]))
        fake('ipptool', '\n'.join([
            logging('ipptool'),
            'exit "${IPPTOOL_RC:-0}"',
        ]))

        self.current = {'jobs': {}, 'printers': {}, 'repoints': []}
        self.use_cups(FakeConnection(self.current))
        saved_environ = dict(os.environ)
        self.addCleanup(os.environ.update, saved_environ)
        self.addCleanup(os.environ.clear)
        os.environ['TEST_STATE'] = str(self.state)
        os.environ['SPACED_PRINT_STALL_RECORD'] = str(self.record)
        os.environ['PATH'] = str(self.fakebin)

    def calls(self):
        return self.log.read_text().splitlines() if self.log.exists() else []

    def watch(self, jobs, printers, since=None, yes=False):
        self.current['jobs'] = jobs
        self.current['printers'] = printers
        self.stall.main(['watch', next(iter(printers)),
                         '--since', repr(since if since is not None
                                         else time.time() - 1),
                         '--timeout', '30'] + (['--yes'] if yes else []))
        return self.current

    def stalled(self, **overrides):
        attrs = {'job-state': 6,
                 'job-printer-uri': 'ipp://localhost:18631/printers/SpacedDnssdTest',
                 'job-printer-state-message': ' Unable to locate printer.',
                 'time-at-creation': int(time.time()) - 1}
        attrs.update(overrides)
        return {'5': attrs}

    def dnssd_printer(self, uri=ISSUE_URI):
        return {'SpacedDnssdTest': {'device-uri': uri}}

    def test_completed_job_is_silent(self):
        jobs = self.stalled(**{'job-state': 9,
                               'job-state-reasons': ['job-completed-successfully']})
        self.watch(jobs, self.dnssd_printer())
        self.assertEqual(self.calls(), [])

    def test_stalled_dnssd_job_is_reported_and_rerepointed_after_yes(self):
        current = self.watch(self.stalled(), self.dnssd_printer())
        questions = [c for c in self.calls() if c.startswith('zenity --question')]
        self.assertEqual(len(questions), 1, self.calls())
        self.assertIn(' Unable to locate printer.', questions[0])
        self.assertIn('Re-point the queue "SpacedDnssdTest"', questions[0])
        self.assertIn(ISSUE_FALLBACK, questions[0])
        infos = [c for c in self.calls() if c.startswith('zenity --info')]
        self.assertEqual(len(infos), 1, self.calls())
        self.assertIn('re-pointed to ' + ISSUE_FALLBACK, infos[0])
        self.assertIn('test page printed', infos[0])
        self.assertEqual(current['repoints'],
                         [('SpacedDnssdTest', ISSUE_FALLBACK)])
        self.assertEqual(current['printers']['SpacedDnssdTest']['device-uri'],
                         ISSUE_FALLBACK)
        # The resolved address was recorded for the next stall.
        record = json.loads(self.record.read_text())
        self.assertEqual(record['SpacedDnssdTest']['uri'], ISSUE_FALLBACK)
        self.assertEqual(record['SpacedDnssdTest']['address'], '192.168.88.175')
        # The candidate was probed before it was offered.
        self.assertTrue(any(c.startswith('ipptool') and ISSUE_FALLBACK in c
                            for c in self.calls()), self.calls())

    def test_declining_the_question_does_not_rerepoint(self):
        os.environ['ZENITY_QUESTION_RC'] = '1'
        current = self.watch(self.stalled(), self.dnssd_printer())
        self.assertEqual(current['repoints'], [])
        self.assertTrue(current['printers']['SpacedDnssdTest']['device-uri']
                        .startswith('dnssd://'))
        self.assertFalse(any(c.startswith('zenity --info') for c in self.calls()))

    def test_yes_flag_confirms_without_a_dialog(self):
        current = self.watch(self.stalled(), self.dnssd_printer(), yes=True)
        self.assertEqual(current['repoints'], [('SpacedDnssdTest', ISSUE_FALLBACK)])
        self.assertFalse(any(c.startswith('zenity --question') for c in self.calls()))

    def test_recorded_address_is_the_fallback_when_live_discovery_fails(self):
        # The issue's machine: live avahi-browse finds nothing, but the
        # address recorded when the printer was added still works.
        os.environ['AVAHIBROWSE_OUTPUT'] = ''
        self.record.write_text(json.dumps({'SpacedDnssdTest': {
            'address': '192.168.88.175', 'port': 631,
            'uri': ISSUE_FALLBACK, 'resolved_at': int(time.time())}}))
        current = self.watch(self.stalled(), self.dnssd_printer(GHOST_URI))
        self.assertEqual(current['repoints'], [('SpacedDnssdTest', ISSUE_FALLBACK)])

    def test_unreachable_candidate_is_reported_as_not_found(self):
        os.environ['IPPTOOL_RC'] = '1'
        current = self.watch(self.stalled(), self.dnssd_printer())
        self.assertEqual(current['repoints'], [])
        errors = [c for c in self.calls() if c.startswith('zenity --error')]
        self.assertEqual(len(errors), 1, self.calls())
        self.assertIn('could not be found on the network', errors[0])

    def test_record_command_records_a_resolved_dnssd_queue(self):
        self.current['printers'] = self.dnssd_printer()
        self.stall.main(['record', '--all'])
        record = json.loads(self.record.read_text())
        self.assertEqual(record['SpacedDnssdTest']['uri'], ISSUE_FALLBACK)


if __name__ == '__main__':
    unittest.main()