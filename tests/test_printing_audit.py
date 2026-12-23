"""Printing findings of the audit: #543 (addresses), #544 (reasons), #591 (slow printers)."""
import os
import tempfile
import types
import unittest
from unittest.mock import patch

from test_print_stall import load_stall
from test_printer_state_reasons import load_statereason

stall = load_stall()


def service(address, interface='eth0', name='Lab'):
    return {'event': '=', 'name': name, 'type': '_ipp._tcp', 'address': address,
            'interface': interface, 'port': 631, 'txt': '"rp=ipp/print"'}


class AddressTests(unittest.TestCase):
    def test_accented_names_are_decoded_as_utf_8(self):
        self.assertEqual(stall.unescape_avahi_label('B\\195\\188ro\\032\\.1'), 'B\u00fcro .1')

    def test_ipv6_addresses_are_written_the_way_cups_reads_them(self):
        self.assertEqual(stall.fallback_uri(service('2001:db8::5')), 'ipp://[2001:db8::5]/ipp/print')
        self.assertEqual(stall.fallback_uri(service('fe80::5')), 'ipp://[fe80::5%25eth0]/ipp/print')

    def test_an_ipv4_answer_is_preferred(self):
        entries = [service('fe80::5'), service('2001:db8::5'), service('10.0.0.5')]
        self.assertEqual(stall.find_matching_service(entries, 'Lab')['address'], '10.0.0.5')
        self.assertEqual(stall.find_matching_service(entries[:2], 'Lab')['address'], '2001:db8::5')
        self.assertIsNone(stall.find_matching_service(entries, 'Other'))


class SlowPrinterTests(unittest.TestCase):
    def printing(self, state=5, printer=4, message=''):
        conn = types.SimpleNamespace(
            getPrinterAttributes=lambda _q: {'printer-state': printer,
                                             'printer-state-message': message})
        return stall.is_printing(conn, 'q', {'job-state': state})

    def test_only_a_working_printer_gets_more_time(self):
        self.assertTrue(self.printing())
        self.assertTrue(self.printing(message='Warming up'))
        self.assertFalse(self.printing(message='Unable to locate printer "x".'))
        self.assertFalse(self.printing(state=3))
        self.assertFalse(self.printing(printer=5))

    def test_every_cups_wording_for_an_unreachable_printer_counts(self):
        # Seen with CUPS 2.4.21: the second one kept a stalled test page waiting
        # for three minutes, and the new address was never offered.
        for message in ('The printer is not responding.',
                        'The printer may not exist or is unavailable at this time.',
                        'The printer is unreachable at this time.',
                        'The printer is not connected.',
                        'Unable to locate printer "BRN94.local".'):
            self.assertFalse(self.printing(message=message), message)
        for message in ('Connected to printer.', 'The printer is in use.',
                        'Waiting for job to complete.', 'Spooling job, 40% complete.'):
            self.assertTrue(self.printing(message=message), message)

    def test_the_translated_wordings_count_too(self):
        catalog = '''
msgid "Connected to printer."
msgstr "Verbunden mit Drucker."

msgid "The printer may not exist or is unavailable at this time."
msgstr ""
"Der Drucker existiert nicht oder "
"ist zurzeit nicht verf\u00fcgbar."

msgid "Unable to locate printer \\"%s\\"."
msgstr "Der Drucker \u00bb%s\u00ab kann nicht lokalisiert werden."

msgid "The printer is not responding."
msgstr ""
'''
        with tempfile.TemporaryDirectory() as root:
            os.mkdir(os.path.join(root, 'de'))
            with open(os.path.join(root, 'de', 'cups_de.po'), 'w', encoding='utf-8') as handle:
                handle.write(catalog)
            stall.unreachable_pattern.cache_clear()
            self.addCleanup(stall.unreachable_pattern.cache_clear)
            with patch.object(stall, 'CUPS_LOCALES', root):
                for message in ('Der Drucker existiert nicht oder ist zurzeit nicht verf\u00fcgbar.',
                                'Der Drucker \u00bbB\u00fcro\u00ab kann nicht lokalisiert werden.'):
                    self.assertFalse(self.printing(message=message), message)
                self.assertTrue(self.printing(message='Verbunden mit Drucker.'))
                self.assertTrue(self.printing(message=''))


class ReasonTests(unittest.TestCase):
    def test_faults_without_a_suffix_are_errors(self):
        reason = load_statereason().StateReason
        for name in ('media-jam', 'media-empty', 'door-open', 'cover-open', 'output-area-full',
                     'marker-supply-empty', 'stopped'):
            self.assertEqual(reason('q', name).get_level(), reason.ERROR, name)
        for name in ('none', 'media-low', 'toner-low', 'connecting-to-device',
                     'cups-waiting-for-job-completed'):
            self.assertEqual(reason('q', name).get_level(), reason.REPORT, name)
        self.assertEqual(reason('q', 'vendor-thing').get_level(), reason.WARNING)


if __name__ == '__main__':
    unittest.main()
