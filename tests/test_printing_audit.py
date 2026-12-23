"""Printing findings of the audit: #543 (addresses), #544 (reasons), #591 (slow printers)."""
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
