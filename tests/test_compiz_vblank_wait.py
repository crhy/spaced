"""Issue #459: Compiz must never wait forever for a lost refresh signal.

The real code from the fifth Compiz patch is compiled against small stand-ins
for X and GLX, then driven like the main loop drives it: one call per frame.
"""
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

PATCH = Path(__file__).resolve().parents[1] / 'patches/compiz/0005-bounded-vblank-wait.patch'

PRELUDE = r'''
#define _GNU_SOURCE
#include <pthread.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>
#define TRUE 1
#define FALSE 0
#define None 0
#define VisualIDMask 1
#define COMP_SCREEN_OPTION_SYNC_TO_VBLANK 0
#define CompLogLevelWarn 1
typedef int Bool; typedef unsigned long Window; typedef int Display;
typedef void *GLXContext; typedef int Visual;
typedef struct { Visual *visual; } XWindowAttributes;
typedef struct { unsigned long visualid; } XVisualInfo;
typedef int (*GLXGetVideoSyncProc) (unsigned int *);
typedef int (*GLXWaitVideoSyncProc) (int, int, unsigned int *);
typedef struct { Display *display; } CompDisplay;
typedef struct { struct { struct { Bool b; } value; } opt[1]; CompDisplay *display;
    Window output; GLXGetVideoSyncProc getVideoSync; GLXWaitVideoSyncProc waitVideoSync; } CompScreen;
static int direct = 1, waits, lose, warnings;
static Display theDisplay; static Visual theVisual; static XVisualInfo theInfo;
static char *DisplayString (Display *d) { return ":0"; }
static Display *XOpenDisplay (char *n) { return &theDisplay; }
static void XCloseDisplay (Display *d) { }
static int XGetWindowAttributes (Display *d, Window w, XWindowAttributes *a) { a->visual = &theVisual; return 1; }
static unsigned long XVisualIDFromVisual (Visual *v) { return 1; }
static XVisualInfo *XGetVisualInfo (Display *d, long m, XVisualInfo *t, int *n) { *n = 1; return &theInfo; }
static void XFree (void *p) { }
static GLXContext glXCreateContext (Display *d, XVisualInfo *v, void *s, int dir) { return &theInfo; }
static int glXIsDirect (Display *d, GLXContext c) { return direct; }
static int glXMakeCurrent (Display *d, Window w, GLXContext c) { return 1; }
static void glXDestroyContext (Display *d, GLXContext c) { }
static void glFlush (void) { }
static void compLogMessage (const char *c, int l, const char *f, ...) { warnings++; }
static int getSync (unsigned int *c) { *c = 0; return 0; }
/* Refresh at 100 Hz; the first `lose` signals never arrive. */
static int waitSync (int d, int r, unsigned int *c)
{
    if (__sync_fetch_and_add (&waits, 1) < lose) for (;;) pause ();
    usleep (10000); return 0;
}
static double ms (void) { struct timespec t; clock_gettime (CLOCK_MONOTONIC, &t); return t.tv_sec * 1e3 + t.tv_nsec / 1e6; }
'''

MAIN = r'''
int main (int argc, char **argv)
{
    CompDisplay d = { &theDisplay }; CompScreen s = { { { { 1 } } }, &d, 1, getSync, waitSync };
    double start, worst = 0, total = 0, t; int i, frames = atoi (argv[2]), paced = 0;
    lose = atoi (argv[1]); direct = atoi (argv[3]); s.opt[0].value.b = atoi (argv[4]);
    alarm (30);
    waitForVideoSync (&s); usleep (50000); /* the helper sets itself up */
    for (i = 0; i < frames; i++) {
        start = ms (); waitForVideoSync (&s); t = ms () - start;
        if (t > worst) worst = t;
        if (t > 3) paced++;
        total += t; usleep (5000);
    }
    /* the last 20 frames show whether syncing works again */
    paced = 0;
    for (i = 0; i < 20; i++) { start = ms (); waitForVideoSync (&s); if (ms () - start > 3) paced++; }
    printf ("%.1f %d %d %d\n", worst, paced, waits, warnings);
    return 0;
}
'''


def patched_code():
    """The new waitForVideoSync and its helper, as the patch leaves them."""
    text = PATCH.read_text()
    body = '\n'.join(line[1:] for line in text[text.index('@@'):].splitlines()
                     if line[:1] in ('+', ' ') and not line.startswith('+++'))
    start = body.index('/* glXWaitVideoSyncSGI has no timeout.')
    function = body.index('waitForVideoSync (CompScreen *s)', start)
    return body[start:body.index('\n}', function) + 2]


@unittest.skipUnless(shutil.which('gcc'), 'gcc is not installed')
class BoundedWaitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        source = Path(cls.temp.name) / 'wait.c'
        source.write_text(PRELUDE + patched_code() + MAIN)
        cls.program = str(Path(cls.temp.name) / 'wait')
        built = subprocess.run(['gcc', '-O1', '-Wall', '-Wno-unused-function', '-pthread',
                                str(source), '-o', cls.program], capture_output=True, text=True)
        if built.returncode:
            raise AssertionError(built.stderr)

    def run_frames(self, lose=0, frames=20, direct=1, enabled=1):
        result = subprocess.run([self.program, str(lose), str(frames), str(direct), str(enabled)],
                                capture_output=True, text=True, timeout=40)
        self.assertEqual(result.returncode, 0, 'the main loop froze')
        worst, paced, waits, warnings = result.stdout.split()
        return float(worst), int(paced), int(waits), int(warnings)

    def test_a_working_signal_still_paces_every_frame(self):
        worst, paced, waits, warnings = self.run_frames()
        self.assertGreaterEqual(paced, 18)
        self.assertGreaterEqual(waits, 38)
        self.assertEqual(warnings, 0)

    def test_one_lost_signal_never_freezes_and_syncing_resumes(self):
        worst, paced, waits, warnings = self.run_frames(lose=1, frames=250)
        self.assertLess(worst, 250)
        self.assertGreaterEqual(paced, 18)
        self.assertEqual(warnings, 1)

    def test_signals_lost_forever_never_freeze_and_retries_are_limited(self):
        worst, paced, waits, warnings = self.run_frames(lose=10**6, frames=1900)
        self.assertLess(worst, 250)
        self.assertLessEqual(waits, 8)

    def test_unavailable_sync_is_reported_once_and_never_waits(self):
        worst, paced, waits, warnings = self.run_frames(direct=0)
        self.assertEqual((paced, waits, warnings), (0, 0, 1))

    def test_the_setting_still_turns_syncing_off(self):
        worst, paced, waits, warnings = self.run_frames(enabled=0)
        self.assertEqual((paced, waits, warnings), (0, 0, 0))


class PatchTests(unittest.TestCase):
    def test_the_main_loop_never_calls_the_endless_wait_itself(self):
        code = patched_code()
        main_loop = code[code.index('waitForVideoSync (CompScreen *s)'):]
        self.assertIsNone(re.search(r'\(\*\s*\w+->(get|wait)VideoSync\)', main_loop))


if __name__ == '__main__':
    unittest.main()
