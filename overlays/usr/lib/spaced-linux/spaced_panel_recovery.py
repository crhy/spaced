"""Shared, journalled MATE applet reloads. Callers must hold panel_lock()."""
import ast
import configparser
import contextlib
import fcntl
import io
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time

OBJ = '/org/mate/panel/objects/'
STATE = Path(os.environ.get('SPACED_APPLET_REPAIR_STATE') or
             Path(os.environ.get('XDG_STATE_HOME') or Path.home() / '.local/state') /
             'spaced-panel-applet-repair/pending')
STASH = Path(os.environ.get('XDG_CONFIG_HOME') or Path.home() / '.config') / 'spaced/panel-stash'
LOCK = Path(os.environ.get('XDG_RUNTIME_DIR') or os.environ.get('XDG_CACHE_HOME') or
            Path.home() / '.cache') / 'spaced-switch-theme.lock'


def run(args, **kwargs):
    return subprocess.run(args, capture_output=True, text=True, check=True, **kwargs)


def log(message):
    try:
        run(['logger', '-t', 'spaced-panel-applet-repair', message])
    except (OSError, subprocess.CalledProcessError):
        pass


def objects():
    raw = run(['gsettings', 'get', 'org.mate.panel', 'object-id-list']).stdout
    result = ast.literal_eval(raw.strip().removeprefix('@as '))
    if not isinstance(result, list) or not all(isinstance(x, str) for x in result):
        raise ValueError('invalid panel object list')
    return result


def set_objects(items):
    run(['gsettings', 'set', 'org.mate.panel', 'object-id-list',
         str(items) if items else '@as []'])


def dump_settings(text, updates=None):
    """Keep nested applet preferences in their original dconf sections."""
    parser = configparser.RawConfigParser(interpolation=None)
    parser.optionxform = str
    parser.read_string(text)
    if not parser.has_option('/', 'applet-iid') or not parser['/']['applet-iid'].strip("'\""):
        raise ValueError('applet settings have no applet-iid')
    if updates:
        parser['/'].update(updates)
        output = io.StringIO()
        parser.write(output, space_around_delimiters=False)
        return output.getvalue()
    return text


def valid_id(oid):
    return bool(re.fullmatch(r'[A-Za-z0-9_-]+', oid))


def mark_pending(oid, original, settings):
    """Never remove an object until its complete settings are on disk."""
    if not valid_id(oid):
        raise ValueError('invalid applet id')
    dump_settings(settings)
    STATE.mkdir(parents=True, exist_ok=True, mode=0o700)
    target = STATE / oid
    if target.exists():
        raise ValueError('unrecovered panel transaction for ' + oid)
    name = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=STATE,
                                         prefix='.', delete=False) as handle:
            name = handle.name
            json.dump({'version': 1, 'objects': original, 'settings': settings}, handle)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(name, target)
        fd = os.open(STATE, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    finally:
        if name and os.path.exists(name):
            os.unlink(name)


def restore(oid, original, settings):
    # Load keys FIRST: MATE deletes them when the ID is removed. An ID alone
    # cannot instantiate an applet. Failed loads keep the journal for retry.
    run(['dconf', 'load', OBJ + oid + '/'], input=settings)
    latest = objects()
    if oid not in latest:
        index = min(original.index(oid), len(latest))
        set_objects(latest[:index] + [oid] + latest[index:])
    (STATE / oid).unlink()


ERRORS = (OSError, ValueError, SyntaxError, configparser.Error, subprocess.CalledProcessError)


def reload_object(oid, updates=None):
    try:
        original = objects()
        if oid not in original:
            return False
        settings = dump_settings(run(['dconf', 'dump', OBJ + oid + '/']).stdout, updates)
        mark_pending(oid, original, settings)
        settle_at = time.monotonic() + 1
        try:
            set_objects([item for item in original if item != oid])
            time.sleep(max(0, settle_at - time.monotonic()))
        finally:
            # Also wait on SIGTERM: mate-panel may still be deleting old keys.
            time.sleep(max(0, settle_at - time.monotonic()))
            restore(oid, original, settings)
        return True
    except ERRORS as error:
        log('could not reload %s; saved recovery retained: %s' % (oid, error))
        return False


def pending_markers():
    try:
        return sorted(p for p in STATE.iterdir() if valid_id(p.name) and p.is_file())
    except OSError:
        return []


def recover_pending():
    for path in pending_markers():
        try:
            text = path.read_text(encoding='utf-8')
            try:
                record = json.loads(text)
            except ValueError:
                record = ast.literal_eval(text)  # older ID-only journal
            if isinstance(record, list):
                # Old journals cannot recover deleted keys. Use surviving keys
                # only, otherwise retain the evidence instead of adding a broken ID.
                original = record
                settings = run(['dconf', 'dump', OBJ + path.name + '/']).stdout
            elif isinstance(record, dict) and record.get('version') == 1:
                original, settings = record.get('objects'), record.get('settings')
            else:
                raise ValueError('invalid recovery journal')
            if not isinstance(original, list) or path.name not in original or not isinstance(settings, str):
                raise ValueError('incomplete recovery journal')
            dump_settings(settings)
            time.sleep(1)
            restore(path.name, original, settings)
            log('recovered %s after an interrupted reload' % path.name)
        except ERRORS as error:
            log('could not recover %s; journal retained: %s' % (path.name, error))


def stash_object(oid):
    """Take an applet off the panel with its settings kept on disk, so that
    restore_stashed_applets() can always bring it back (a dock is the taskbar)."""
    original = objects()
    if oid not in original:
        return False
    settings = dump_settings(run(['dconf', 'dump', OBJ + oid + '/']).stdout)
    STASH.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=STASH,
                                     prefix='.', delete=False) as handle:
        handle.write(settings)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(handle.name, STASH / (oid + '.ini'))
    set_objects([item for item in original if item != oid])
    time.sleep(1)  # MATE deletes the keys; a restore must not race with that
    return True


def restore_stashed_applets(keep=()):
    """Bring back applets a theme (or the old Hyprland removal) took off,
    once, without resetting custom panels."""
    for oid in ('window-list', 'show-desktop'):
        path = STASH / (oid + '.ini')
        if oid in keep or not path.is_file():
            continue
        try:
            current = objects()
            if oid not in current:
                settings = dump_settings(path.read_text(encoding='utf-8'))
                original = current + [oid]
                mark_pending(oid, original, settings)
                restore(oid, original, settings)
            # An already present applet belongs to the user's current layout.
            path.unlink()
        except ERRORS as error:
            log('could not restore stashed %s; backup retained: %s' % (oid, error))


@contextlib.contextmanager
def panel_lock():
    """Reuse the theme switcher's inherited fd 7, or acquire the same lock."""
    fd = None
    try:
        LOCK.parent.mkdir(parents=True, exist_ok=True)
        try:
            inherited = os.fstat(7)
            existing = LOCK.stat()
            if (inherited.st_dev, inherited.st_ino) == (existing.st_dev, existing.st_ino):
                fd = os.dup(7)
        except OSError:
            pass
        if fd is None:
            fd = os.open(LOCK, os.O_RDWR | os.O_CREAT, 0o600)
        deadline = time.monotonic() + float(os.environ.get('SPACED_APPLET_REPAIR_LOCK_WAIT', '60'))
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    raise TimeoutError('the theme-switch lock is held')
                time.sleep(0.2)
        yield
    finally:
        if fd is not None:
            os.close(fd)
