"""Local-only tests for the signed APT to BitTorrent bridge (#9)."""
import email.utils
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT / 'overlays/usr/lib/spaced-linux'))
import spaced_peers as p


class TransportTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for key in ('CACHE', 'ARCHIVES', 'LIMIT', 'METERED_OK'):
            self.enterContext(patch.object(p, key, self.root / key))
        p.ARCHIVES.mkdir()
        (p.CACHE / 'incoming').mkdir(parents=True)
        p.LIMIT.write_text('2\n')
        self.data = os.urandom(3 * p.PIECE + 19)
        self.digest = hashlib.sha256(self.data).hexdigest()
        self.name = 'spaced-test_1.0_all.deb'
        self.source = self.root / self.name
        self.source.write_bytes(self.data)
        self.index = self.root / 'Packages'
        filename = 'dists/spaced/main/binary-amd64/' + self.name
        self.index.write_text(f'Package: spaced-test\nFilename: {filename}\n'
                              f'Size: {len(self.data)}\nSHA256: {self.digest}\n\n')
        p.publish(self.index, self.root)
        self.record = p.fields(self.index.read_text())
        self.line = f"'{p.ORIGIN}{filename}' {self.name} {len(self.data)} MD5Sum:unused"
        self.expires = time.time() + 30 * 86400
        self.job = p.plan([self.line], [self.record], self.expires)[self.digest]

    def test_new_and_upgraded_systems_default_to_two_mb_per_second(self):
        p.LIMIT.unlink()
        self.assertEqual(p.limit(), 2)
        self.assertEqual(p.session_settings(p.limit())['upload_rate_limit'], 2000000)
        self.assertFalse(p.LIMIT.exists())

    def test_the_idle_worker_sleeps_until_the_cache_changes(self):
        # Issue #610: it looked for work every second for as long as the
        # computer ran.
        watch = p.CacheWatch(p.CACHE)
        self.addCleanup(lambda: watch.fd >= 0 and os.close(watch.fd))
        self.assertGreaterEqual(watch.fd, 0)
        start = time.monotonic()
        watch.wait(0.3)
        self.assertGreaterEqual(time.monotonic() - start, 0.25)
        p.atomic(p.CACHE / 'request.json', b'{}')
        start = time.monotonic()
        watch.wait(10)
        self.assertLess(time.monotonic() - start, 2)

    def test_the_idle_worker_leaves_the_network_question_alone(self):
        waits = []

        class Stop(Exception):
            pass

        def wait(_self, seconds):
            waits.append(seconds)
            if len(waits) == 3:
                raise Stop
        with patch.object(p, 'metered') as metered, \
                patch.object(p.os, 'geteuid', return_value=1000), \
                patch.object(p.CacheWatch, 'wait', wait):
            self.assertRaises(Stop, p.worker)
        metered.assert_not_called()
        self.assertEqual(waits, [15, 15, 15])

    def test_metered_connections_pause_sharing_unless_allowed(self):
        # issue #524: 1 and 3 are NetworkManager's "yes" and "guessed yes".
        for value, expected in ((1, True), (3, True), (0, False), (2, False), (4, False)):
            answer = subprocess.CompletedProcess([], 0, f'(<uint32 {value}>,)\n', '')
            with patch.object(p.subprocess, 'run', return_value=answer):
                self.assertEqual(p.metered(), expected, value)
                if expected:
                    p.METERED_OK.touch()
                    self.assertFalse(p.metered())
                    p.METERED_OK.unlink()
        with patch.object(p.subprocess, 'run', side_effect=FileNotFoundError):
            self.assertFalse(p.metered())

    def test_explicit_rate_and_off_override_default(self):
        p.LIMIT.write_text('8')
        self.assertEqual(p.session_settings(p.limit())['upload_rate_limit'], 8000000)
        for setting in ('0', '', 'invalid', '-1', '1001'):
            p.LIMIT.write_text(setting)
            self.assertEqual(p.limit(), 0)
            with self.assertRaises(ValueError):
                p.session_settings(p.limit())

    def test_service_restart_uses_saved_preference_or_default(self):
        # Exercise the real init decision and CLI with isolated paths and
        # stubbed service commands. Never start a daemon on the test host.
        worker = self.root / 'worker.py'
        worker.write_text(Path(p.__file__).read_text().replace(
            "Path('/etc/spaced-update-upload')", f"Path({str(p.LIMIT)!r})"))
        script = (ROOT / 'overlays/etc/init.d/spaced-peers').read_text()
        script = script.replace('/run/lock/spaced-peers.lock', str(self.root / 'lock'))
        script = script.replace('/run/spaced-peers.pid', str(self.root / 'pid'))
        script = script.replace('/usr/lib/spaced-linux/spaced_peers.py', str(worker))
        script = script.replace('/usr/bin/python3', sys.executable)
        # dash (the /bin/sh the init script runs under) rejects hyphenated
        # function names, so the stubs are executables on the script's own
        # PATH - the pattern tests/test_settings_postinst.py uses for the
        # hermetic sandbox's service-command shims.
        bin_dir = self.root / 'bin'
        bin_dir.mkdir()
        for name, body in (('install', ':'), ('start-stop-daemon', 'echo "$1"')):
            stub = bin_dir / name
            stub.write_text(f'#!/bin/sh\n{body}\n')
            stub.chmod(0o755)
        script = script.replace('PATH=/usr/sbin:/usr/bin:/sbin:/bin',
                                f'PATH={bin_dir}:/usr/sbin:/usr/bin:/sbin:/bin')
        for setting, expected in [(None, ['--stop', '--start']), ('0', ['--stop']),
                                  ('8', ['--stop', '--start']), ('invalid', ['--stop'])]:
            if setting is None:
                p.LIMIT.unlink()
            else:
                p.LIMIT.write_text(setting)
            result = subprocess.run(['sh', '-ec', script, 'sh', 'restart'],
                                    capture_output=True, text=True, check=True)
            self.assertEqual(result.stdout.splitlines(), expected)

    def test_release_binds_index_and_expiry(self):
        data = self.index.read_bytes()
        def release(when):
            return (f'Suite: spaced\nValid-Until: {email.utils.formatdate(when, usegmt=True)}\n'
                    f'SHA256:\n {hashlib.sha256(data).hexdigest()}  {len(data)} main/binary-amd64/Packages\n')
        self.assertGreater(p.verify_index(release(self.expires), data), time.time())
        with self.assertRaises(ValueError):
            p.verify_index(release(1), data)
        with self.assertRaises(ValueError):
            p.verify_index(release(self.expires), data + b'!')

    def test_fresh_github_release_rejects_redirects_and_oversized_data(self):
        with patch.object(p.http.client, 'HTTPSConnection') as connect:
            conn = connect.return_value
            response = conn.getresponse.return_value.__enter__.return_value
            response.status = 200
            response.read.return_value = b'signed release'
            self.assertEqual(p.official_release(), b'signed release')
            connect.assert_called_once_with('crhy.github.io', timeout=5)
            conn.request.assert_called_once_with(
                'GET', '/spaced-apt/dists/spaced/InRelease',
                headers={'Cache-Control': 'no-cache'})
            for status in (206, 302, 404, 503):
                response.status = status
                with self.assertRaises(ValueError):
                    p.official_release()
            response.status = 200
            response.read.return_value = bytes(1024 * 1024 + 1)
            with self.assertRaises(ValueError):
                p.official_release()
            self.assertEqual(conn.close.call_count, 6)

    def test_offline_or_invalid_github_release_cannot_use_local_seed(self):
        (p.CACHE / (self.digest + '.deb')).write_bytes(self.data)
        for failure in (TimeoutError(), ValueError('mismatched index'),
                        subprocess.CalledProcessError(1, 'gpgv')):
            with patch.object(p, 'official_release', side_effect=failure) as fetch:
                p.prepare([self.line])
                fetch.assert_called_once()
            self.assertFalse((p.CACHE / 'request.json').exists())
            self.assertFalse(list(p.ARCHIVES.iterdir()))

    def test_expiry_during_transfer_prevents_cache_admission(self):
        dest = p.ARCHIVES / self.name
        self.assertFalse(p.verified_copy(self.source, dest, self.digest,
                                         len(self.data), expires=time.time() - 1))
        self.assertFalse(dest.exists())

    def test_only_official_planned_files(self):
        for bad in (self.line.replace('crhy.github.io', 'other.example'),
                    self.line.replace(' ' + self.name, ' ../evil.deb'),
                    self.line.replace(str(len(self.data)), '17')):
            self.assertFalse(p.plan([bad], [self.record], self.expires))
        del self.record['X-Spaced-BT1']
        self.assertFalse(p.plan([self.line], [self.record], self.expires))

    def test_reject_tampering_and_symlinks(self):
        dest = p.ARCHIVES / self.name
        dest.write_bytes(b'old')
        src = p.CACHE / 'incoming' / 'input'
        src.symlink_to(self.source)
        self.assertFalse(p.verified_copy(src, dest, self.digest, len(self.data), expires=self.expires))
        src.unlink()
        for data in (self.data[:-1], bytes(len(self.data))):
            src.write_bytes(data)
            self.assertFalse(p.verified_copy(src, dest, self.digest, len(self.data), expires=self.expires))
        self.assertEqual(dest.read_bytes(), b'old')

    def test_fallback_then_seed_and_expire(self):
        with patch.object(p, 'signed_packages', return_value=([self.record], self.expires)), \
                patch.object(p, 'WAIT', 0):
            p.prepare([self.line])
        self.assertFalse(list(p.ARCHIVES.iterdir()))
        (p.ARCHIVES / self.name).write_bytes(self.data)
        p.collect()
        self.assertTrue(p.wanted()[self.digest][1])
        with patch.object(p.time, 'time', return_value=time.time() + p.TTL + 2):
            self.assertFalse(p.wanted())
            p.prune()
        self.assertFalse(list(p.CACHE.glob('*.deb')))

    def test_verified_cache_hit_does_not_request_peers(self):
        (p.CACHE / (self.digest + '.deb')).write_bytes(self.data)
        with patch.object(p, 'signed_packages', return_value=([self.record], self.expires)):
            p.prepare([self.line])
        self.assertFalse((p.CACHE / 'request.json').exists())
        self.assertEqual((p.ARCHIVES / self.name).read_bytes(), self.data)

    def test_no_index_work_for_unrelated_downloads(self):
        with patch.object(p, 'signed_packages') as verify:
            p.prepare([self.line.replace('crhy.github.io', 'elsewhere.example')])
        verify.assert_not_called()

    def test_budget_eviction(self):
        (p.CACHE / (self.digest + '.json')).write_text(json.dumps(self.job))
        (p.CACHE / (self.digest + '.deb')).write_bytes(self.data)
        p.prune(p.BUDGET)
        self.assertFalse(p.wanted())
        self.assertFalse(list(p.CACHE.glob('*.deb')))

    @unittest.skipUnless(importlib.util.find_spec('libtorrent'), 'requires python3-libtorrent')
    def test_loopback_transfer_into_apt(self):
        import libtorrent as lt
        seed = self.root / 'seeder'
        seed.mkdir()
        name = self.digest + '.deb'
        (seed / name).write_bytes(self.data)
        (seed / name).chmod(0o444)
        seed.chmod(0o555)
        config = p.session_settings(2)
        config.update(enable_dht=False, listen_interfaces='127.0.0.1:0',
                      outgoing_interfaces='127.0.0.1', dht_bootstrap_nodes='')
        sender = p.new_session(lt, config)
        self.assertEqual(sender.get_peer_class(lt.session.global_peer_class_id)['upload_limit'],
                         2000000)
        src = p.add_package(lt, sender, self.digest, self.job, seed, True)
        for _ in range(100):
            if src.status().is_seeding:
                break
            time.sleep(.05)
        self.assertTrue(src.status().is_seeding)

        # Drive the production worker. Substitute only discovery and the
        # already checked index. No public packets or real APT directories.
        handles = []
        add = p.add_package

        def connect_local(lt, session, key, job, folder, seed):
            h = add(lt, session, key, job, folder, seed)
            if not seed:
                h.connect_peer(('127.0.0.1', sender.listen_port()))
            handles.append((h, seed))
            return h

        with patch.object(p, 'signed_packages', return_value=([self.record], self.expires)), \
                patch.object(p, 'session_settings', return_value=config), \
                patch.object(p, 'add_package', side_effect=connect_local), \
                patch.object(p.os, 'geteuid', return_value=1000):
            worker = threading.Thread(target=p.worker, daemon=True)
            worker.start()
            try:
                p.prepare([self.line])
                self.assertEqual((p.ARCHIVES / self.name).read_bytes(), self.data)
                p.collect()
                for _ in range(100):
                    if handles and handles[-1][1] and handles[-1][0].status().is_seeding:
                        break
                    time.sleep(.05)
                self.assertEqual([seed for _, seed in handles], [False, True])
                self.assertTrue(handles[-1][0].status().is_seeding)
            finally:
                p.LIMIT.write_text('0')
                worker.join(5)
            self.assertFalse(worker.is_alive())
