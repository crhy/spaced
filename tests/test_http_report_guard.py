"""Offline in-process guards for scripts/vm/bench/http-report.py (task f517).

test_bench_sweep.py drives the collector only as a subprocess (a round-trip
smoke and a --selftest grep) and never references safe_join, do_GET, do_POST,
do_HEAD, do_PUT, log_message or serve in-process; this file pins those
directly against serve(pub, inbox, 0) bound to an ephemeral loopback port.
Everything offline: tempdirs for pub/inbox, HTTP to 127.0.0.1 only, no ISOs,
no QEMU. Pinned values are the measured probe behaviour, including the HEAD
delegate writing a body.
"""
import contextlib
import http.client
import importlib.util
import io
import os
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTTP_REPORT = ROOT / 'scripts/vm/bench/http-report.py'

spec = importlib.util.spec_from_file_location('http_report', str(HTTP_REPORT))
http_report = importlib.util.module_from_spec(spec)
spec.loader.exec_module(http_report)


def request(port, method, path, body=None, headers=None):
    conn = http.client.HTTPConnection('127.0.0.1', port, timeout=10)
    try:
        conn.request(method, path, body=body, headers=headers or {})
        response = conn.getresponse()
        return response.status, dict(response.getheaders()), response.read()
    finally:
        conn.close()


class SafeJoinTest(unittest.TestCase):
    def test_a_leaf_inside_the_root_is_returned_joined(self):
        self.assertEqual(http_report.safe_join('/tmp/pub', 'a/b.txt'),
                         '/tmp/pub/a/b.txt')

    def test_every_escape_is_refused_with_none(self):
        for leaf in ('../etc/passwd', '/etc/passwd', 'a/../../x', 'a b', ''):
            self.assertIsNone(http_report.safe_join('/tmp/pub', leaf),
                              f'{leaf!r} escaped the root')


class CollectorTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.pub = self.tmp / 'pub'
        self.inbox = self.tmp / 'inbox'
        self.pub.mkdir()
        self.inbox.mkdir()
        (self.pub / 'probe.txt').write_text('0123456789a', encoding='utf-8')
        old_log_path = http_report.Handler.log_path
        self.addCleanup(setattr, http_report.Handler, 'log_path', old_log_path)
        self.httpd = http_report.serve(self.pub, self.inbox, 0)
        # addCleanup runs LIFO: close last, so shutdown() stops serve_forever first.
        self.addCleanup(self.httpd.server_close)
        self.addCleanup(self.httpd.shutdown)

    def test_serve_binds_an_ephemeral_port_and_abspaths_pub_and_inbox(self):
        self.assertGreater(self.httpd.server_port, 0)
        self.assertEqual(http_report.Handler.pub, os.path.abspath(self.pub))
        self.assertEqual(http_report.Handler.inbox,
                         os.path.abspath(self.inbox))

    def test_serve_abspaths_relative_directories(self):
        cwd = os.getcwd()
        os.chdir(self.tmp)
        try:
            second = http_report.serve('pub', 'inbox', 0)
            self.addCleanup(second.server_close)
            self.addCleanup(second.shutdown)
            self.assertEqual(http_report.Handler.pub, str(self.pub))
            self.assertEqual(http_report.Handler.inbox, str(self.inbox))
        finally:
            os.chdir(cwd)

    def test_get_serves_the_file_with_the_exact_body_and_headers(self):
        status, headers, body = request(self.httpd.server_port, 'GET',
                                        '/probe.txt')
        self.assertEqual(status, 200)
        self.assertEqual(body, b'0123456789a')
        self.assertEqual(headers.get('Content-Type'),
                         'text/plain; charset=utf-8')
        self.assertEqual(headers.get('Content-Length'), str(len(body)))

    def test_get_refuses_traversal_and_missing_files_with_404(self):
        for path in ('/../etc/passwd', '/nope.txt'):
            status, _, body = request(self.httpd.server_port, 'GET', path)
            self.assertEqual(status, 404, path)
            self.assertIn(b'no such file', body, path)

    def test_post_lands_the_upload_in_the_inbox_including_sub_dirs(self):
        status, headers, body = request(self.httpd.server_port, 'POST',
                                        '/results/bench.json',
                                        body=b'{"ok":1}')
        self.assertEqual(status, 200)
        self.assertEqual(body, b'ok')
        self.assertEqual(headers.get('Content-Length'), '2')
        landed = self.inbox / 'results' / 'bench.json'
        self.assertEqual(landed.read_bytes(), b'{"ok":1}')
        self.assertEqual(list((self.inbox / 'results').glob('*.part')), [],
                         'a .part file was left behind')

    def test_post_refuses_an_empty_body(self):
        status, _, body = request(self.httpd.server_port, 'POST',
                                  '/empty.txt',
                                  headers={'Content-Length': '0'})
        self.assertEqual(status, 400)
        self.assertIn(b'bad upload', body)

    def test_post_refuses_a_content_length_over_sixty_four_mebibytes(self):
        status, _, body = request(self.httpd.server_port, 'POST', '/big.bin',
                                  headers={'Content-Length':
                                           str(64 * 1024 * 1024 + 1)})
        self.assertEqual(status, 400)
        self.assertIn(b'bad upload', body)
        self.assertFalse((self.inbox / 'big.bin').exists())

    def test_put_is_a_literal_delegate_that_lands_the_upload(self):
        status, headers, body = request(self.httpd.server_port, 'PUT',
                                        '/putres', body=b'putdata')
        self.assertEqual(status, 200)
        self.assertEqual(body, b'ok')
        self.assertEqual(headers.get('Content-Length'), '2')
        self.assertEqual((self.inbox / 'putres').read_bytes(), b'putdata')

    def test_head_is_a_literal_delegate_pinned_to_measured_behaviour(self):
        # Measured: do_HEAD calls do_GET, which even writes the body. Pin the
        # observed behaviour; do not "fix" the delegate.
        status, headers, _ = request(self.httpd.server_port, 'HEAD',
                                     '/probe.txt')
        self.assertEqual(status, 200)
        self.assertEqual(headers.get('Content-Length'), '11')


class LogMessageTest(unittest.TestCase):
    def handler(self):
        # No socket needed: log_message only uses address_string().
        handler = object.__new__(http_report.Handler)
        handler.client_address = ('1.2.3.4', 5)
        return handler

    def with_log_path(self, value):
        old = http_report.Handler.log_path
        http_report.Handler.log_path = value
        self.addCleanup(setattr, http_report.Handler, 'log_path', old)

    def test_a_log_path_appends_address_and_message_to_that_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / 'requests.log'
            self.with_log_path(str(log))
            handler = self.handler()
            handler.log_message('GET %s', '/probe.txt')
            handler.log_message('POST %s', '/results.json')
            self.assertEqual(
                log.read_text(encoding='utf-8'),
                '1.2.3.4 - GET /probe.txt\n1.2.3.4 - POST /results.json\n')

    def test_no_log_path_writes_the_same_line_to_stderr(self):
        self.with_log_path(None)
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            self.handler().log_message('probe %d', 7)
        self.assertEqual(stderr.getvalue(), '1.2.3.4 - probe 7\n')


if __name__ == '__main__':
    unittest.main()
