"""Squeeze one panel applet window to 1 px wide, as a failed login looks.

Usage: squeeze-applet.py [APPLET_CLASS]   (default brisk-menu)

Finds the applet's own window inside the panel (the one whose parent is its
GtkSocket plug, not the root window), takes it out of the compositor's hands
with override_redirect=1, resizes it to width 1, puts override_redirect back
and syncs - the state #601 leaves behind when Compiz's synthetic
ConfigureNotify wins the race. Compiz then re-applies its managed geometry
within a millisecond, so after a short wait the window is squeezed to 1 px
again and left there: 1 px inside its plug, while the applet itself believes
the synthetic notify's size. Exits 2 when no such window exists.
"""
import ctypes
import sys
import time

x = ctypes.CDLL('libX11.so.6')
x.XOpenDisplay.restype = ctypes.c_void_p
d = ctypes.c_void_p(x.XOpenDisplay(None))
if not d:
    sys.exit('no display')

CW_OVERRIDE_REDIRECT = 1 << 10
ROOT = x.XDefaultRootWindow(d)


class SetWindowAttributes(ctypes.Structure):
    _fields_ = [
        ('background_pixmap', ctypes.c_ulong), ('background_pixel', ctypes.c_ulong),
        ('border_pixmap', ctypes.c_ulong), ('border_pixel', ctypes.c_ulong),
        ('border_width', ctypes.c_int), ('bit_gravity', ctypes.c_int),
        ('win_gravity', ctypes.c_int), ('backing_store', ctypes.c_int),
        ('backing_planes', ctypes.c_ulong), ('backing_pixel', ctypes.c_ulong),
        ('override_redirect', ctypes.c_int), ('save_under', ctypes.c_int),
        ('event_mask', ctypes.c_long), ('do_not_propagate_mask', ctypes.c_long),
        ('colormap', ctypes.c_ulong), ('cursor', ctypes.c_ulong),
    ]


class Attributes(ctypes.Structure):
    _fields_ = [(n, ctypes.c_int) for n in ('x', 'y', 'w', 'h', 'bw', 'depth')] + \
               [('rest', ctypes.c_char * 200)]


class ClassHint(ctypes.Structure):
    _fields_ = [('res_name', ctypes.c_char_p), ('res_class', ctypes.c_char_p)]


def query_tree(win):
    parent = ctypes.c_ulong()
    children = ctypes.c_void_p()
    n = ctypes.c_uint()
    x.XQueryTree(d, ctypes.c_ulong(win), ctypes.byref(ctypes.c_ulong()),
                 ctypes.byref(parent), ctypes.byref(children), ctypes.byref(n))
    kids = ctypes.cast(children, ctypes.POINTER(ctypes.c_ulong))[:n.value] if n.value else []
    return parent.value, list(kids)


def class_name(win):
    hint = ClassHint()
    if not x.XGetClassHint(d, ctypes.c_ulong(win), ctypes.byref(hint)):
        return ''
    return hint.res_name.decode('utf-8', 'replace') if hint.res_name else ''


target = sys.argv[1] if len(sys.argv) > 1 else 'brisk-menu'
found = []


def walk(win, depth):
    parent, kids = query_tree(win)
    # The applet's own window lives inside its plug; a popup of the same class
    # hangs off the root window and is not the one the panel measures.
    if class_name(win) == target and parent != ROOT:
        found.append((depth, win, parent))
    for k in kids:
        walk(k, depth + 1)


walk(ROOT, 0)
if not found:
    sys.exit(f'no {target} window inside a plug on this display')
depth, win, parent = max(found)
a = Attributes()
x.XGetWindowAttributes(d, ctypes.c_ulong(win), ctypes.byref(a))
attrs = SetWindowAttributes(override_redirect=1)
x.XChangeWindowAttributes(d, ctypes.c_ulong(win), CW_OVERRIDE_REDIRECT, ctypes.byref(attrs))
x.XResizeWindow(d, ctypes.c_ulong(win), 1, a.h)
attrs = SetWindowAttributes(override_redirect=0)
x.XChangeWindowAttributes(d, ctypes.c_ulong(win), CW_OVERRIDE_REDIRECT, ctypes.byref(attrs))
x.XSync(d, 0)
# Compiz re-applies its managed geometry as soon as override_redirect goes
# back to 0; squeeze again after that, and the 1 px stays.
time.sleep(0.3)
x.XResizeWindow(d, ctypes.c_ulong(win), 1, a.h)
x.XSync(d, 0)
print(f'squeezed {target} window 0x{win:x} to 1x{a.h} inside plug 0x{parent:x}')