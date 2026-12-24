# One line: every panel applet's real window width / its slot width, and BROKEN marks.
import ctypes, re, subprocess
x = ctypes.CDLL('libX11.so.6'); x.XOpenDisplay.restype = ctypes.c_void_p
d = ctypes.c_void_p(x.XOpenDisplay(None))
class A(ctypes.Structure):
    _fields_ = [(n, ctypes.c_int) for n in ('x','y','w','h','bw','depth')] + [('rest', ctypes.c_char * 200)]
t = subprocess.run(['xwininfo', '-root', '-tree'], capture_output=True, text=True).stdout
out = []; bad = 0
for m in re.finditer(r'(0x[0-9a-f]+) "[^"]*": \("(brisk-menu|wnck-applet|clock-applet|notification-area-applet|mate-volume-control-applet)"[^)]*\)\s+(\d+)x(\d+)\+', t):
    if int(m[4]) > 60 or int(m[3]) == 10: continue
    w = int(m[1], 16)
    r = ctypes.c_ulong(); p = ctypes.c_ulong(); k = ctypes.c_void_p(); n = ctypes.c_uint()
    x.XQueryTree(d, ctypes.c_ulong(w), ctypes.byref(r), ctypes.byref(p), ctypes.byref(k), ctypes.byref(n))
    a = A(); b = A()
    x.XGetWindowAttributes(d, ctypes.c_ulong(w), ctypes.byref(a)); x.XGetWindowAttributes(d, p, ctypes.byref(b))
    broken = a.w != b.w and p.value != r.value
    bad += broken
    out.append(f"{m[2][:5]}:{m[1]}:{a.w}/{b.w}{':BROKEN' if broken else ''}")
ra = A(); x.XGetWindowAttributes(d, ctypes.c_ulong(x.XDefaultRootWindow(d)), ctypes.byref(ra))
print(f"screen {ra.w}x{ra.h} parts={len(out)} broken={bad} " + ' '.join(sorted(out)), flush=True)
