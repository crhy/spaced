"""x-error-storm.py DISPLAY N: create, map and destroy N windows faster than a window manager can follow them.

The window manager's requests on the windows that are already gone fail with BadWindow and similar errors.
"""
import ctypes
import sys

x = ctypes.CDLL('libX11.so.6')
x.XOpenDisplay.restype = ctypes.c_void_p
x.XOpenDisplay.argtypes = [ctypes.c_char_p]
x.XDefaultRootWindow.restype = ctypes.c_ulong
x.XDefaultRootWindow.argtypes = [ctypes.c_void_p]
x.XCreateSimpleWindow.restype = ctypes.c_ulong
x.XCreateSimpleWindow.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_int, ctypes.c_int, ctypes.c_uint,
                                  ctypes.c_uint, ctypes.c_uint, ctypes.c_ulong, ctypes.c_ulong]
for name in ('XMapWindow', 'XDestroyWindow'):
    getattr(x, name).argtypes = [ctypes.c_void_p, ctypes.c_ulong]
x.XSync.argtypes = [ctypes.c_void_p, ctypes.c_int]

display, count = sys.argv[1], int(sys.argv[2])
if display in (':0', ':0.0'):
    sys.exit('never on :0')
dpy = x.XOpenDisplay(display.encode())
if not dpy:
    sys.exit(f'cannot open {display}')
root = x.XDefaultRootWindow(dpy)
for i in range(count):
    w = x.XCreateSimpleWindow(dpy, root, 10, 10, 200, 100, 0, 0, 0)
    x.XMapWindow(dpy, w)
    x.XDestroyWindow(dpy, w)
    if i % 50 == 49:
        x.XSync(dpy, 0)
x.XSync(dpy, 0)
print(f'{count} windows created and destroyed on {display}')
