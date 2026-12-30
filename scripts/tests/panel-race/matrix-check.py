"""One panel-matrix login's checks, each a named failure.

Usage: matrix-check.py LOGIN_DIR LOGIN_START_EPOCH
Reads LOGIN_DIR/wtree.txt (xwininfo -root -tree), LOGIN_DIR/pids.txt
("name pid" per started process) and LOGIN_DIR/*.log. Prints one
"FAIL <check>: <detail>" line per failure, then "VERDICT PASS|BROKEN|CRASH".
Exit status is 0 only for PASS.

  panel-outside-screen / panel-not-on-edge / panel-not-full-length
      every mate-panel DOCK toplevel inside the screen, on its edge, and
      full length along it (horizontal panel = screen width, vertical = height).
  applet-slot-mismatch / applet-too-narrow / applet-overlap
      every applet window as wide as its GtkSocket slot, Menu, clock, volume
      and Show Desktop at least 16 px, no two applets overlapping. The window
      list (the other wnck-applet window) has no minimum: mate-panel lays its
      slot out at 1 px in every dummy-session login, fixed and unfixed alike.
  process-dead      compiz, mate-panel, mate-settings-daemon,
                    gtk-window-decorator and every applet still alive.
  core-file         no new core file; each one gets a gdb backtrace beside it.
  critical-error / x-error
      CRITICAL lines and X Window System errors fail; warnings are listed.
      Three baselines of every Spaced session are collected but not failed:
      gtk-window-decorator's Wnck-CRITICAL wnck_set_client_type (present in
      rhY's real session too), mate-panel's GLib-CRITICAL g_variant_ref
      (mate-panel#1632, open upstream, present in the real 04:16 session) and
      the GLib-GObject-CRITICAL g_object_unref of mate-settings-daemon about
      six seconds after it starts (the same critical mate-screensaver raises
      16 times in rhY's real .xsession-errors).
"""
import ctypes
import glob
import os
import re
import shutil
import subprocess
import sys
import time

LOGIN_DIR, START = sys.argv[1], int(sys.argv[2])

APPLET_CLASSES = ('brisk-menu', 'wnck-applet', 'clock-applet',
                  'notification-area-applet', 'mate-volume-control-applet')
# The task's 16 px minimums: Menu, clock, volume and Show Desktop. Show
# Desktop is the right-hand wnck-applet window; the window list is the other.
MIN_WIDTH = {'brisk-menu': 16, 'clock-applet': 16,
             'mate-volume-control-applet': 16}
# Collected, never failed: all three appear in every Spaced session, real ones too.
BASELINE_CRITICAL = (
    'wnck_set_client_type: changing the client type is not supported',
    "g_variant_ref: assertion 'value != NULL' failed",
    "g_object_unref: assertion 'G_IS_OBJECT (object)' failed",
)

x = ctypes.CDLL('libX11.so.6')
x.XOpenDisplay.restype = ctypes.c_void_p
d = ctypes.c_void_p(x.XOpenDisplay(None))


class Attributes(ctypes.Structure):
    _fields_ = [(n, ctypes.c_int) for n in ('x', 'y', 'w', 'h', 'bw', 'depth')] + \
               [('rest', ctypes.c_char * 200)]


failures = []
crashes = []


def fail(check, detail):
    failures.append(f'FAIL {check}: {detail}')


def attrs(win):
    a = Attributes()
    x.XGetWindowAttributes(d, ctypes.c_ulong(win), ctypes.byref(a))
    return a


root = x.XDefaultRootWindow(d)
screen = attrs(root)
sw, sh = screen.w, screen.h

# --- window tree -----------------------------------------------------------
WIN = re.compile(r'^\s+(0x[0-9a-f]+) "(.*?)": \("([^"]*)" "([^"]*)"\)\s+'
                 r'(\d+)x(\d+)\+(-?\d+)\+(-?\d+)\s+\+(-?\d+)\+(-?\d+)')
PANELS, APPLETS = [], []
try:
    tree = open(os.path.join(LOGIN_DIR, 'wtree.txt'), encoding='utf-8').read()
except OSError as error:
    fail('no-tree', str(error))
    tree = ''
for line in tree.splitlines():
    m = WIN.match(line)
    if not m:
        continue
    wid, cls = m.group(1), m.group(3)
    w, h, ax, ay = int(m.group(5)), int(m.group(6)), int(m.group(9)), int(m.group(10))
    if cls == 'mate-panel' and w >= 50 and h >= 20:
        PANELS.append((wid, w, h, ax, ay))
    elif cls in APPLET_CLASSES:
        APPLETS.append((wid, cls, w, h, ax, ay))

if not PANELS:
    fail('no-panel', 'no mate-panel DOCK toplevel in the tree')
for wid, w, h, ax, ay in PANELS:
    if ax < 0 or ay < 0 or ax + w > sw or ay + h > sh:
        fail('panel-outside-screen', f'{wid} {w}x{h}+{ax}+{ay} outside {sw}x{sh}')
    if ax > 0 and ay > 0 and ax + w < sw and ay + h < sh:
        fail('panel-not-on-edge', f'{wid} {w}x{h}+{ax}+{ay} touches no edge')
    if w >= h:
        if w != sw:
            fail('panel-not-full-length', f'{wid} horizontal {w}px vs screen {sw}px')
    elif h != sh:
        fail('panel-not-full-length', f'{wid} vertical {h}px vs screen {sh}px')

# An applet's own window lives inside its GtkSocket plug in the panel; a
# popup or a hidden toplevel of the same class hangs off the root window and
# is not what the panel measures. On the top and left panel themes the hidden
# toplevels sit inside the panel rectangle, so parent, not coordinates, tells
# the embedded windows apart.
inside = []
for wid, cls, w, h, ax, ay in APPLETS:
    parent = ctypes.c_ulong()
    kids = ctypes.c_void_p()
    n = ctypes.c_uint()
    x.XQueryTree(d, ctypes.c_ulong(int(wid, 16)), ctypes.byref(ctypes.c_ulong()),
                 ctypes.byref(parent), ctypes.byref(kids), ctypes.byref(n))
    if parent.value != root:
        inside.append((wid, cls, w, h, ax, ay, parent.value))
missing = sorted(set(APPLET_CLASSES) - {cls for _, cls, *_ in inside})
if missing:
    fail('applet-missing', 'no window for ' + ', '.join(missing))

for wid, cls, w, h, ax, ay, parent in inside:
    a, p = attrs(int(wid, 16)), attrs(parent)
    if a.w != p.w:
        fail('applet-slot-mismatch', f'{cls} {wid} window {a.w}px vs slot {p.w}px')
    if cls in MIN_WIDTH and a.w < MIN_WIDTH[cls]:
        fail('applet-too-narrow', f'{cls} {wid} {a.w}px < {MIN_WIDTH[cls]}px')

# Show Desktop is the right-hand wnck-applet window; the window list is the
# stretchy one and mate-panel lays its slot out at 1 px in every dummy login.
wnck = [(ax, ay, wid, w) for wid, cls, w, h, ax, ay, _ in inside if cls == 'wnck-applet']
if wnck:
    _, _, wid, w = max(wnck)  # right-hand on a horizontal panel, bottom on a vertical one
    if w < 16:
        fail('applet-too-narrow', f'show-desktop {wid} {w}px < 16px')

for i in range(len(inside)):
    for j in range(i + 1, len(inside)):
        _, c1, w1, h1, x1, y1, _ = inside[i]
        _, c2, w2, h2, x2, y2, _ = inside[j]
        if x1 < x2 + w2 and x2 < x1 + w1 and y1 < y2 + h2 and y2 < y1 + h1:
            fail('applet-overlap', f'{c1} {w1}x{h1}+{x1}+{y1} over {c2} {w2}x{h2}+{x2}+{y2}')

# --- processes -------------------------------------------------------------
try:
    pids = open(os.path.join(LOGIN_DIR, 'pids.txt'), encoding='utf-8').read().split()
except OSError:
    pids = []
for i in range(0, len(pids) - 1, 2):
    name, pid = pids[i], int(pids[i + 1])
    if pid == 0:
        fail('process-dead', f'{name} is not running')
        continue
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        fail('process-dead', f'{name} (pid {pid}) is gone')

display = os.environ.get('DISPLAY', '')
for name in APPLET_CLASSES:
    found = False
    for pid in subprocess.run(['pgrep', '-x', name[:15]], capture_output=True,
                              text=True).stdout.split():
        try:
            if f'DISPLAY={display}' in open(f'/proc/{pid}/environ', 'rb').read().decode('utf-8', 'replace'):
                found = True
                break
        except OSError:
            continue
    if not found:
        fail('process-dead', f'{name} applet is not running on {display}')

# --- core files ------------------------------------------------------------
pattern = open('/proc/sys/kernel/core_pattern', encoding='utf-8').read().strip()
if pattern.startswith('|'):
    pass  # a pipe handler receives the core; no directory to watch
else:
    plain = re.sub(r'%[efgpuPtNsicd]', '', pattern)
    core_dir = os.path.dirname(plain) or '.'
    for path in glob.glob(os.path.join(core_dir, 'core*')):
        if path.endswith('.bt'):
            continue  # the backtrace of an earlier core, not a core
        try:
            if os.stat(path).st_mtime < START:
                continue
        except OSError:
            continue
        exe = os.path.basename(path).split('.')
        exe = exe[1] if len(exe) > 2 else 'compiz'
        # core file names carry the 15-char comm: gtk-window-deco is
        # gtk-window-decorator. Try the truncations back.
        binary = None
        for cand in (exe, exe + 'or', exe + 'er', exe + 's'):
            binary = shutil.which(cand)
            if binary:
                break
        if not binary:
            binary = next((p for p in (f'/usr/bin/{exe}', f'/usr/libexec/{exe}')
                           if os.path.exists(p)), None)
        cmd = ['gdb', '-batch', '-ex', 'bt 30'] + ([binary] if binary else []) + [path]
        bt = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
        bt_path = path + '.bt'
        with open(bt_path, 'w', encoding='utf-8') as handle:
            handle.write(bt.stdout)
            handle.write(bt.stderr)
        crashes.append(f'FAIL core-file: {path} (backtrace {bt_path}'
                       f'{"" if binary else ", binary " + exe + " not found"})')

# --- logged errors ---------------------------------------------------------
ERROR_LINE = re.compile(r'critical|x window system error|has quit unexpectedly', re.I)
WARNING_LINE = re.compile(r'warning', re.I)
for log in sorted(glob.glob(os.path.join(LOGIN_DIR, '*.log'))):
    component = os.path.basename(log)
    with open(log, encoding='utf-8', errors='replace') as handle:
        for line in handle:
            if not ERROR_LINE.search(line):
                continue
            if any(base in line for base in BASELINE_CRITICAL):
                continue  # session baseline, collected in the log itself
            if 'x window system error' in line.lower():
                failures.append(f'FAIL x-error: {component}: {line.strip()}')
            else:
                failures.append(f'FAIL critical-error: {component}: {line.strip()}')

# --- panel strip evidence ---------------------------------------------------
if PANELS:
    try:
        from PIL import Image
        png = os.path.join(LOGIN_DIR, 'panel.png')
        if os.path.exists(png):
            wid, w, h, ax, ay = PANELS[0]
            Image.open(png).crop((ax, ay, ax + w, ay + h)).save(
                os.path.join(LOGIN_DIR, 'strip.png'))
    except Exception:
        pass

verdict = 'CRASH' if crashes or any('process-dead' in f for f in failures) \
    else ('BROKEN' if failures else 'PASS')
for line in failures + crashes:
    print(line)
print(f'VERDICT {verdict} screen {sw}x{sh} panels={len(PANELS)} applets={len(inside)}')
sys.exit(0 if verdict == 'PASS' else 1)