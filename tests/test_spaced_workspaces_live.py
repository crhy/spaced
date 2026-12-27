"""Spaced Workspaces against a real window manager on a private screen.

Four Marco desktops stand in for the cube faces. Settings live in a throwaway
keyfile, HOME is temporary, and a fake conky records its starts, so nothing of
the person running this is touched. Covers the 1.6.0 fixes: files come back
when it is turned off, a theme changed meanwhile is kept, widgets for every
workspace are not restarted, foreign conkys survive, and a damaged
configuration does not stop a running program. 1.7.0 adds a slideshow, a panel
background and a video for each workspace: each one starts, and the panel gets
its own settings back.
"""
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import time
import unittest
from pathlib import Path

PKG = Path(__file__).resolve().parents[1] / 'packages/spaced-themer'
APP = PKG / 'usr/local/bin/spaced-workspaces'
CLI = PKG / 'usr/local/bin/spaced-themer'
NEEDED = ('xvfb-run', 'dbus-run-session', 'marco', 'wmctrl', 'gsettings')


def schemas():
    return subprocess.run(['gsettings', 'list-schemas'], capture_output=True, text=True).stdout


@unittest.skipUnless(all(map(shutil.which, NEEDED)) and 'org.mate.background' in schemas()
                     and os.geteuid() != 0, 'needs a MATE desktop\'s programs')
class LiveTests(unittest.TestCase):
    def test_a_whole_session(self):
        with tempfile.TemporaryDirectory(prefix='ws-live-') as temp:
            env = {k: v for k, v in os.environ.items()
                   if not k.startswith('XDG_') and k not in ('DISPLAY', 'DBUS_SESSION_BUS_ADDRESS')}
            env.update(HOME=temp, GSETTINGS_BACKEND='keyfile', NO_AT_BRIDGE='1', WS_LIVE='1',
                       GIO_USE_VFS='local', GIO_USE_VOLUME_MONITOR='unix',
                       PYTHONDONTWRITEBYTECODE='1', XDG_RUNTIME_DIR=f'{temp}/run',
                       PATH=f'{temp}/bin:{Path(shutil.which("xvfb-run")).parent}:/usr/bin:/bin')
            os.mkdir(f'{temp}/run', 0o700)
            result = subprocess.run(
                ['xvfb-run', '-a', '-s', '-screen 0 800x600x24', 'dbus-run-session', '--',
                 sys.executable, __file__], env=env, capture_output=True, text=True, timeout=170)
            self.assertEqual(result.returncode, 0, (result.stdout + result.stderr)[-3500:])
            self.assertIn('SESSION OK', result.stdout)


def session():
    home = Path.home()
    get = lambda key, schema='org.mate.background': subprocess.run(  # noqa: E731
        ['gsettings', 'get', schema, key], capture_output=True, text=True).stdout.strip()
    put = lambda key, value, schema='org.mate.background': subprocess.run(  # noqa: E731
        ['gsettings', 'set', schema, key, value], check=True)

    def wait(what, check, seconds=12):
        deadline = time.monotonic() + seconds
        while not check():
            assert time.monotonic() < deadline, f'timed out: {what}'
            time.sleep(0.1)

    def go(number):
        subprocess.run(['wmctrl', '-s', str(number - 1)], check=True)

    (home / 'bin').mkdir()
    # Real processes named "conky" that keep the command line of a conky.
    (home / 'bin/conky').write_text(textwrap.dedent(f"""\
        #!{sys.executable} -I
        import ctypes, sys, time
        ctypes.CDLL(None).prctl(15, b'conky', 0, 0, 0)
        open({str(home / 'starts')!r}, 'a').write(sys.argv[2] + chr(10))
        time.sleep(120)
        """))
    (home / 'bin/conky').chmod(0o755)
    (home / 'bin/mpv').write_text(f'#!/bin/sh\necho $$ >> {home}/mpv.pids\nexec sleep 120\n')
    (home / 'bin/mpv').chmod(0o755)
    (home / 'clip.mp4').write_text('video')
    starts = lambda name: (home / 'starts').read_text().count(name)  # noqa: E731
    desktop, work = home / 'Desktop', home / 'Work'
    for folder in (desktop, work):
        folder.mkdir()
    (desktop / 'mine.txt').write_text('mine')
    (work / 'job.txt').write_text('job')
    for name in ('one', 'two', 'user', 'always', 'first'):
        (home / f'{name}.jpg').write_text(name)
        (home / f'{name}.rc').write_text(name)
    config = home / '.config/spaced-workspaces/config.ini'
    config.parent.mkdir(parents=True)
    config.write_text(textwrap.dedent(f"""\
        [general]
        debounce_ms = 50
        theme_delay = 0
        [all]
        conky = {home}/always.rc
        [workspace 1]
        wallpaper = {home}/one.jpg
        conky = {home}/first.rc
        [workspace 2]
        wallpaper = {home}/two.jpg
        desktop_folder = {work}
        [workspace 3]
        slideshow = true
        slideshow_interval = 5
        slideshow_images =
            {home}/one.jpg
            {home}/two.jpg
        panel_background = color
        panel_color = #102030
        panel_transparency = 25
        [workspace 4]
        video = {home}/clip.mp4
        """))
    panel_bg = 'org.mate.panel.toplevel.background:/org/mate/panel/toplevels/bottom/background/'
    put('toplevel-id-list', "['bottom']", 'org.mate.panel')
    put('object-id-list', '[]', 'org.mate.panel')
    put('type', "'image'", panel_bg)
    put('image', "'/mine.png'", panel_bg)
    put('picture-filename', f"'{home}/user.jpg'")
    put('num-workspaces', '4', 'org.mate.Marco.general')
    wm = subprocess.Popen(['marco', '--sm-disable'], stderr=subprocess.DEVNULL)
    wait('four workspaces', lambda: len(subprocess.run(
        ['wmctrl', '-d'], capture_output=True, text=True).stdout.splitlines()) == 4)
    foreign = subprocess.Popen([home / 'bin/conky', '-c', str(home / 'user.rc')])
    wait('foreign conky', lambda: (home / 'starts').exists())
    app = [sys.executable, str(APP)]
    log = open(home / 'app.log', 'w')
    daemon = subprocess.Popen(app + ['run', '--no-delay'], stderr=log, stdout=log)
    try:
        wait('workspace 1', lambda: 'one.jpg' in get('picture-filename'))
        wait('widgets', lambda: starts('always.rc') == 1 and starts('first.rc') == 1)
        go(2)
        wait('workspace 2', lambda: 'two.jpg' in get('picture-filename'))
        wait('its files', lambda: (desktop / 'job.txt').exists() and not (desktop / 'mine.txt').exists())
        # The user picks another wallpaper while it runs.
        put('picture-filename', f"'{home}/user2.jpg'")
        go(1)
        wait('back', lambda: 'one.jpg' in get('picture-filename') and (desktop / 'mine.txt').exists())
        wait('widget again', lambda: starts('first.rc') == 2)
        assert starts('always.rc') == 1, 'a widget for every workspace was restarted'
        assert foreign.poll() is None, "the user's own conky was closed"
        go(3)
        wait('panel colour', lambda: get('type', panel_bg) == "'color'")
        assert get('color', panel_bg) == "'rgba(16,32,48,0.75)'", get('color', panel_bg)
        wait('first slide', lambda: 'one.jpg' in get('picture-filename'))
        wait('next slide', lambda: 'two.jpg' in get('picture-filename'))
        go(4)
        wait('panel as it was', lambda: get('type', panel_bg) == "'image'")
        assert get('image', panel_bg) == "'/mine.png'"
        wait('video', lambda: (home / 'mpv.pids').exists())
        # A player that dies is noticed within seconds, not at the next visit.
        os.kill(int((home / 'mpv.pids').read_text()), 15)
        wait('dead player', lambda: 'mpv exited' in (home / 'app.log').read_text())
        go(1)
        wait('back again', lambda: 'one.jpg' in get('picture-filename') and (desktop / 'mine.txt').exists())
        # A typing mistake in the configuration.
        good = config.read_text()
        config.write_text('oops\n' + good)
        subprocess.run(app + ['reload'], check=True, stdout=subprocess.DEVNULL)
        time.sleep(1)
        assert daemon.poll() is None, 'a damaged configuration ended the program'
        config.write_text(good)
        go(2)
        wait('still working', lambda: (desktop / 'job.txt').exists())
        result = subprocess.run([sys.executable, str(CLI), 'disable'], capture_output=True, text=True)
        assert result.returncode == 0, result.stdout + result.stderr
        assert daemon.wait(5) == 0
        assert (desktop / 'mine.txt').read_text() == 'mine', 'the files did not come back'
        assert (work / 'job.txt').read_text() == 'job'
        assert 'user2.jpg' in get('picture-filename'), get('picture-filename')
        assert foreign.poll() is None
        left = subprocess.run(['pgrep', '-u', str(os.getuid()), '-f', str(home / 'always.rc')],
                              capture_output=True, text=True).stdout
        assert not left, 'a widget was left running'
        print('SESSION OK')
    except BaseException:
        print((home / 'app.log').read_text())
        raise
    finally:
        for process in (daemon, foreign, wm):
            process.kill()


if __name__ == '__main__':
    session() if os.environ.get('WS_LIVE') else unittest.main()
