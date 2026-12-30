"""Spaced .deb transport. Only the unprivileged worker imports libtorrent."""
import base64
import ctypes
import email.utils
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import select
import stat
import subprocess
import sys
import tempfile
import time
from urllib.parse import unquote, urlsplit

PIECE = 256 * 1024
BUDGET = 512 * 1024**2
TTL = 7 * 86400
WAIT = 12  # seconds without progress, shared by all downloads
MAX_WAIT = 120
LIMIT = Path('/etc/spaced-update-upload')
METERED_OK = Path('/etc/spaced-update-metered')  # exists: also share on metered connections
CACHE = Path('/var/cache/spaced-peers')
ARCHIVES = Path('/var/cache/apt/archives')
LISTS = Path('/var/lib/apt/lists')
PREFIX = 'crhy.github.io_spaced-apt_dists_spaced_'
KEY = '/usr/share/keyrings/spaced-archive-keyring.gpg'
ORIGIN = 'https://crhy.github.io/spaced-apt/'
DIGEST = re.compile('[a-f0-9]{64}')
DEB = re.compile(r'[a-z0-9][a-zA-Z0-9.+%_:~-]*\.deb')


def limit():
    """Decimal MB/s. Use the same default on new installations and upgrades."""
    try:
        value = int(LIMIT.read_text().strip())
        return value if 1 <= value <= 1000 else 0
    except FileNotFoundError:
        return 2
    except (OSError, ValueError):
        return 0


def metered():
    """True on a phone hotspot or another connection with a data limit (#524)."""
    if METERED_OK.exists():
        return False
    try:
        result = subprocess.run(
            ['gdbus', 'call', '--system', '--dest', 'org.freedesktop.NetworkManager',
             '--object-path', '/org/freedesktop/NetworkManager',
             '--method', 'org.freedesktop.DBus.Properties.Get',
             'org.freedesktop.NetworkManager', 'Metered'],
            capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return False  # no NetworkManager, no such mark
    # 1: the user said so, 3: NetworkManager recognised a phone.
    return bool(re.search(r'uint32 [13]\b', result.stdout))


def atomic(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        try:
            f.write(data)
            f.flush()
            os.fchmod(f.fileno(), 0o644)
            os.replace(f.name, path)
        finally:
            Path(f.name).unlink(missing_ok=True)


def fields(record):
    return dict(line.split(': ', 1) for line in record.splitlines()
                if line and not line[0].isspace() and ': ' in line)


def publish(index, directory):
    """Add BitTorrent v1 piece hashes BEFORE signing the Packages index."""
    records = []
    for record in index.read_text().strip().split('\n\n'):
        meta = fields(record)
        name = Path(meta['Filename']).name
        if not DEB.fullmatch(name):
            raise ValueError('unexpected archive filename')
        sha = hashlib.sha256()
        pieces = bytearray()
        with (directory / name).open('rb') as f:
            for block in iter(lambda: f.read(PIECE), b''):
                sha.update(block)
                pieces.extend(hashlib.sha1(block).digest())
            if sha.hexdigest() != meta['SHA256'] or f.tell() != int(meta['Size']):
                raise ValueError('archive changed during publication')
        if int(meta['Size']) <= BUDGET:
            record += '\nX-Spaced-BT1: ' + base64.b64encode(pieces).decode()
        records.append(record)
    index.write_text('\n\n'.join(records) + '\n\n')


def verify_index(release, data):
    headers = fields(release)
    expires = email.utils.parsedate_to_datetime(headers['Valid-Until']).timestamp()
    if headers['Suite'] != 'spaced' or expires <= time.time():
        raise ValueError('expired or unexpected suite')
    expected = re.search(r'^ ([a-f0-9]{64}) +([0-9]+) main/binary-amd64/Packages$',
                         release.split('\nSHA256:\n', 1)[1], re.M)
    if not expected or expected.groups() != (hashlib.sha256(data).hexdigest(), str(len(data))):
        raise ValueError('unsigned Packages data')
    return expires


def official_release():
    """Fetch only the small signed release from Spaced's GitHub Pages origin."""
    url = urlsplit(ORIGIN + 'dists/spaced/InRelease')
    conn = http.client.HTTPSConnection(url.hostname, timeout=5)
    try:
        conn.request('GET', url.path, headers={'Cache-Control': 'no-cache'})
        with conn.getresponse() as response:
            # Do not follow redirects or accept a partial response.
            if response.status != 200:
                raise ValueError(f'GitHub returned HTTP {response.status}')
            maximum = 1024 * 1024
            data = response.read(maximum + 1)
            if not data or len(data) > maximum:
                raise ValueError('invalid GitHub InRelease size')
            return data
    finally:
        conn.close()


def signed_packages():
    # Authenticate the exact bytes fetched for this transaction. The signed
    # SHA-256 binds our local Packages index and thus every individual .deb.
    release = subprocess.check_output(
        ['/usr/bin/gpgv', '--keyring', KEY, '--output', '-', '-'],
        input=official_release(), timeout=5).decode()
    path = LISTS / (PREFIX + 'main_binary-amd64_Packages')
    path = next(p for ext in ('', '.lz4', '.xz', '.gz', '.zst')
                if (p := Path(str(path) + ext)).is_file())
    data = subprocess.check_output(['/usr/lib/apt/apt-helper', 'cat-file', path], timeout=5)
    expires = verify_index(release, data)
    return [fields(r) for r in data.decode().split('\n\n')], expires


def plan(lines, records, expires):
    by_url = {ORIGIN + r['Filename']: r for r in records if 'X-Spaced-BT1' in r}
    jobs = {}
    budget = BUDGET
    for line in lines:
        parts = line.split()
        if len(parts) < 3 or not DEB.fullmatch(parts[1]):
            continue
        r = by_url.get(unquote(parts[0].strip("'")))
        if not r or r['Size'] != parts[2] or not DIGEST.fullmatch(r['SHA256']):
            continue
        size = int(r['Size'])
        if not 0 < size <= budget:
            continue
        pieces = r['X-Spaced-BT1']
        if len(base64.b64decode(pieces, validate=True)) != 20 * ((size + PIECE - 1) // PIECE):
            continue
        jobs[r['SHA256']] = dict(size=size, pieces=pieces, archive=parts[1], expires=expires)
        budget -= size
    return jobs


def verified_copy(source, dest, digest, size, *, expires):
    """Hash exactly the bytes written to a private file, then publish atomically."""
    try:
        fd = os.open(source, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError:
        return False
    with os.fdopen(fd, 'rb') as src:
        st = os.fstat(src.fileno())
        if not stat.S_ISREG(st.st_mode) or st.st_size != size:
            return False
        with tempfile.NamedTemporaryFile(dir=dest.parent, delete=False) as out:
            temp = Path(out.name)
            try:
                sha = hashlib.sha256()
                left = size
                while left:
                    chunk = src.read(min(PIECE, left))
                    if not chunk:
                        return False
                    sha.update(chunk)
                    out.write(chunk)
                    left -= len(chunk)
                if sha.hexdigest() != digest or time.time() >= expires:
                    return False
                out.flush()
                os.fchmod(out.fileno(), 0o644)
                os.replace(temp, dest)
                return True
            finally:
                temp.unlink(missing_ok=True)


def read_json(path):
    try:
        return json.loads(path.read_text())
    except FileNotFoundError:
        return {}


def prune(reserve=0):
    left = BUDGET - reserve
    files = sorted(CACHE.glob('*.json'), key=lambda p: p.stat().st_mtime, reverse=True)
    for path in files:
        if not DIGEST.fullmatch(path.stem):
            continue
        job = read_json(path)
        if job and job['expires'] > time.time() and job['size'] <= left:
            left -= job['size']
        else:
            path.unlink(missing_ok=True)
            path.with_suffix('.deb').unlink(missing_ok=True)


def wake_worker():
    # Serialize with boot/settings changes and replace any worker that is
    # just exiting after its last job. The queue is already on disk.
    subprocess.run(['/etc/init.d/spaced-peers', 'restart'], check=True)


def prepare(lines):
    request = CACHE / 'request.json'
    request.unlink(missing_ok=True)
    if not limit():
        return  # sharing is switched off: no index fetch, no worker, plain APT
    lines = [line for line in lines if line.startswith("'" + ORIGIN)]
    if not lines:
        return
    try:
        jobs = plan(lines, *signed_packages())
    except (OSError, http.client.HTTPException, subprocess.SubprocessError,
            ValueError, KeyError, IndexError, StopIteration) as exc:
        reason = str(exc) or type(exc).__name__
        print(f'Could not verify the official GitHub update index ({reason}). Using APT.',
              flush=True)
        return
    if not jobs:
        return
    # APT may have cleaned its own cache since the last attempt.
    for digest, job in list(jobs.items()):
        if verified_copy(CACHE / (digest + '.deb'), ARCHIVES / job['archive'],
                         digest, job['size'], expires=job['expires']):
            print('Reused verified package:', job['archive'], flush=True)
            del jobs[digest]
    if not jobs:
        return
    print('Looking for Spaced update peers…', flush=True)
    atomic(request, json.dumps(dict(jobs=jobs, until=time.time() + MAX_WAIT)).encode())
    wake_worker()
    pending = jobs.copy()
    incoming = CACHE / 'incoming'
    cutoff = time.monotonic() + MAX_WAIT
    deadline = time.monotonic() + WAIT
    progress = {}
    failed = False
    while pending and limit() and time.monotonic() < deadline:
        for digest, job in list(pending.items()):
            # Worker progress only affects how long to wait. It cannot mark
            # an archive trusted or prolong this transaction indefinitely.
            try:
                stamp = (incoming / (digest + '.progress')).lstat().st_mtime_ns
            except FileNotFoundError:
                stamp = None
            if stamp and stamp != progress.get(digest):
                progress[digest] = stamp
                deadline = min(cutoff, time.monotonic() + WAIT)
            if not (incoming / (digest + '.ready')).is_file():
                continue
            if verified_copy(incoming / (digest + '.deb'), ARCHIVES / job['archive'],
                             digest, job['size'], expires=job['expires']):
                print('Verified peer SHA-256 against GitHub:', job['archive'], flush=True)
            else:
                failed = True
            del pending[digest]
        if pending:
            time.sleep(0.25)
    # End peer requests before allowing APT to take over, keeping only the
    # authenticated source list needed to seed the eventual APT downloads.
    atomic(request, json.dumps(dict(jobs=jobs, until=0)).encode())
    if pending or failed:
        print('Using APT for remaining packages.', flush=True)


def collect():
    request = CACHE / 'request.json'
    jobs = read_json(request).get('jobs', {})
    request.unlink(missing_ok=True)
    queued = False
    for digest, job in jobs.items():
        if not limit() or job['expires'] <= time.time():
            break
        prune(job['size'])
        if verified_copy(ARCHIVES / job['archive'], CACHE / (digest + '.deb'),
                         digest, job['size'], expires=job['expires']):
            job['expires'] = min(job['expires'], time.time() + TTL)
            atomic(CACHE / (digest + '.json'), json.dumps(job).encode())
            queued = True
            print('Sharing verified Spaced package:', job['archive'], flush=True)
    if queued:
        wake_worker()


def torrent(lt, digest, job):
    return lt.torrent_info({b'info': {
        b'name': (digest + '.deb').encode(), b'length': job['size'],
        b'piece length': PIECE, b'pieces': base64.b64decode(job['pieces'])}})


def session_settings(mbps):
    if not 1 <= mbps <= 1000:
        raise ValueError('off must never be passed to libtorrent as unlimited')
    return dict(upload_rate_limit=mbps * 1_000_000, enable_dht=True,
                enable_lsd=False, enable_upnp=False, enable_natpmp=False,
                connections_limit=60, listen_interfaces='0.0.0.0:0,[::]:0',
                rate_limit_ip_overhead=True)


def new_session(lt, settings):
    session = lt.session(settings)
    # libtorrent exempts local peers by default. Charge LAN and internet
    # traffic to the same global bucket, including IPv6 connections.
    peers = lt.ip_filter()
    mask = 1 << lt.session.global_peer_class_id
    peers.add_rule('0.0.0.0', '255.255.255.255', mask)
    peers.add_rule('::', 'ffff:ffff:ffff:ffff:ffff:ffff:ffff:ffff', mask)
    session.set_peer_class_filter(peers)
    return session


def add_package(lt, session, key, job, directory, seed):
    params = lt.add_torrent_params()
    params.ti = torrent(lt, key, job)
    params.save_path = str(directory)
    params.flags &= ~(lt.torrent_flags.auto_managed | lt.torrent_flags.paused)
    if seed:
        params.flags |= lt.torrent_flags.upload_mode
    return session.add_torrent(params)


def wanted():
    now = time.time()
    request = read_json(CACHE / 'request.json')
    jobs = {}
    if request.get('until', 0) > now:
        jobs.update({key: (job, False) for key, job in request['jobs'].items()
                     if job['expires'] > now})
    for path in CACHE.glob('*.json'):
        if DIGEST.fullmatch(path.stem):
            job = read_json(path)
            if job.get('expires', 0) > now:
                jobs[path.stem] = (job, True)
    return jobs


class CacheWatch:
    """Sleep until something changes in a directory, instead of looking again
    every second for ever (#610). Without inotify it is a one-second nap."""
    CHANGES = 0x8 | 0x80 | 0x100 | 0x200  # close-write, moved-to, create, delete

    def __init__(self, directory):
        self.fd = -1
        try:
            libc = ctypes.CDLL(None, use_errno=True)
            fd = libc.inotify_init1(os.O_NONBLOCK | os.O_CLOEXEC)
            if fd >= 0 and libc.inotify_add_watch(fd, os.fsencode(directory), self.CHANGES) < 0:
                os.close(fd)
                fd = -1
            self.fd = fd
        except (OSError, AttributeError):
            pass

    def wait(self, seconds):
        if self.fd < 0:
            time.sleep(min(seconds, 1))
        elif select.select([self.fd], [], [], seconds)[0]:
            try:
                os.read(self.fd, 65536)
            except BlockingIOError:
                pass


def worker():
    if os.geteuid() == 0:
        raise SystemExit('Refusing to run the peer worker as root')
    incoming = CACHE / 'incoming'
    session = None
    active = {}
    progress = {}
    paused, checked = False, float('-inf')
    # A new request, or a package to share, is noticed at once; the time limit
    # is only for what changes elsewhere (the switch in /etc, expiry dates).
    watch = CacheWatch(CACHE)
    while (rate := limit()):
        jobs = wanted()
        queued = bool(jobs)
        # The kind of connection can change at any time; look every 15 seconds
        # while there is something to transfer.
        if jobs and time.monotonic() - checked >= 15:
            paused, checked = metered(), time.monotonic()
        if paused:
            jobs = {}
        for key, (handle, seed) in list(active.items()):
            if key not in jobs or seed != jobs[key][1]:
                session.remove_torrent(handle)
                del active[key]
                progress.pop(key, None)
        for path in incoming.iterdir():
            if path.stem not in jobs or jobs[path.stem][1]:
                path.unlink(missing_ok=True)
        if not jobs:
            session = None
            if not queued:
                break
            watch.wait(15)
            continue
        if session is None:
            import libtorrent as lt
            session = new_session(lt, session_settings(rate))
        for key, (job, seed) in jobs.items():
            if key not in active:
                folder = CACHE if seed else incoming
                active[key] = (add_package(lt, session, key, job, folder, seed), seed)
            handle, _ = active[key]
            if not seed:
                status = handle.status()
                if status.total_done > progress.get(key, 0):
                    progress[key] = status.total_done
                    (incoming / (key + '.progress')).touch()
                if status.is_seeding:
                    (incoming / (key + '.ready')).touch()
        if any(not s for _, s in active.values()):
            time.sleep(0.25)
        else:
            watch.wait(5)
    if watch.fd >= 0:
        os.close(watch.fd)


if __name__ == '__main__':
    mode = sys.argv[1]
    if mode == 'publish':
        publish(Path(sys.argv[2]), Path(sys.argv[3]))
    elif mode == 'worker':
        worker()
    elif mode == 'get':
        print(limit())
    elif mode == 'pending':
        raise SystemExit(not wanted())
    elif mode == 'set':
        choice = sys.argv[3:]
        if not 3 <= len(sys.argv) <= 4 or choice not in ([], ['metered'], ['unmetered']) or \
                not re.fullmatch(r'0|[1-9][0-9]{0,2}|1000', sys.argv[2]):
            raise SystemExit('Expected 0 (off) or 1–1000 MB/s, and optionally metered or unmetered')
        atomic(LIMIT, (sys.argv[2] + '\n').encode())
        if choice == ['metered']:
            atomic(METERED_OK, b'')
        elif choice:
            METERED_OK.unlink(missing_ok=True)
        subprocess.run(['/etc/init.d/spaced-peers', 'restart'], check=True)
    elif mode == 'prune':
        prune()
    elif limit() and mode == 'prepare' and not metered():
        prepare(sys.stdin)
    elif limit() and mode == 'collect':
        collect()
