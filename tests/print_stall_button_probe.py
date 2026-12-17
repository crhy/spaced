#!/usr/bin/env python3
"""Issue #495: the printer dialog's "Print Test Page" button must queue the job
and never fail silently.  This probe drives the REAL system-config-printer
PrinterPropertiesDialog under Xvfb: it clicks the real btnPrintTestPage and
checks that Spaced's override of on_btnPrintTestPage_clicked (a) still lets
Debian's handler submit the job, (b) reports the submission, and (c) starts the
spaced-print-stall watcher that surfaces a stalled job's CUPS reason and offers
the dnssd re-point.  A backend failure is surfaced too, not swallowed.

The CUPS connection is fake (authconn is replaced by a recorder), so nothing
here needs a cupsd, a network, or a real printer; the stall watcher's own
reporting and re-point are proven separately by tests/test_print_stall.py.  The
real pycups and the real Debian system-config-printer modules are used, so this
is the genuine button path, not a re-implementation of it.

Prints one PROBE line per check and PROBE_ALL_OK when all pass; exit 0 only
then.  tests/test_print_stall_button.py runs it under xvfb-run."""
import importlib.machinery
import importlib.util
import os
from pathlib import Path
import subprocess
import sys
import time
import types

sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, '/usr/share/system-config-printer')

OVERRIDE = ROOT / 'overlays/usr/share/system-config-printer/printerproperties.py'
HELPER = ROOT / 'overlays/usr/lib/spaced-linux/spaced-print-stall'
QUEUE = 'SpacedProbePrinter'

# The real pycups, for IPPError and the printer-state constants the Debian
# module reads at class-definition time.
import cups  # noqa: E402


class FakeConnection:
    """Records what the handler asked CUPS to do, and can fail on demand."""
    mode = 'ok'            # 'ok' submits a job, 'raise' forces a backend error
    submitted = []         # queue names printTestPage was called for
    submitted_at = 0.0     # time.time() of the latest printTestPage call

    def __init__(self, *args, **kwargs):
        pass

    def _begin_operation(self, message):
        pass

    def _end_operation(self):
        pass

    def printTestPage(self, name, **kwargs):
        FakeConnection.submitted.append(name)
        FakeConnection.submitted_at = time.time()
        if FakeConnection.mode == 'raise':
            raise cups.IPPError(cups.IPP_INTERNAL_ERROR,
                                'probe: forced backend failure')
        return 42


# Installed before the override loads Debian's module, whose "import authconn"
# then binds this recorder.  Any other authconn attribute stays a harmless dummy.
authconn = types.ModuleType('authconn')
authconn.Connection = FakeConnection
sys.modules['authconn'] = authconn

import gi  # noqa: E402  (the Gdk 3.0 pin must precede anything that loads Gdk)
gi.require_version('Gdk', '3.0')
gi.require_version('Gtk', '3.0')

# Load Spaced's override; it locates and loads Debian's printerproperties.py
# (the diverted .distrib on an installed system, the packaged copy here).
_loader = importlib.machinery.SourceFileLoader('spaced_printerproperties',
                                               str(OVERRIDE))
_spec = importlib.util.spec_from_file_location('spaced_printerproperties',
                                               str(OVERRIDE), loader=_loader)
mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mod)

os.environ['SPACED_PRINT_STALL_HELPER'] = str(HELPER)

# Debian's blocking dialogs become recorders so the probe never hangs on a modal
# window; what they were called with is the assertion.
DIALOGS = {'info': [], 'ipp': [], 'err': []}
mod._distrib.show_info_dialog = lambda *a, **k: DIALOGS['info'].append((a, k))
mod._distrib.show_IPP_Error = lambda *a, **k: DIALOGS['ipp'].append((a, k))
mod._distrib.show_error_dialog = lambda *a, **k: DIALOGS['err'].append((a, k))

POPEN_RECORDS = []


def _fake_popen(args, **kwargs):
    POPEN_RECORDS.append((list(args), kwargs))
    return None


FAILED = []


def check(name, condition, detail=''):
    if condition:
        print(f'PROBE ok {name}', flush=True)
    else:
        FAILED.append(name)
        print(f'PROBE fail {name} :: {detail}', flush=True)


class _FakePrinter:
    name = QUEUE


def _click(dlg):
    """Emit the real button's clicked signal with the watcher launch recorded."""
    original = subprocess.Popen
    subprocess.Popen = _fake_popen
    try:
        dlg.btnPrintTestPage.clicked()
    finally:
        subprocess.Popen = original


def main():
    check('Spaced overrides Debian on_btnPrintTestPage_clicked',
          mod.PrinterPropertiesDialog.on_btnPrintTestPage_clicked
          is mod._spaced_on_btnPrintTestPage_clicked,
          'the handler was not replaced')

    dlg = mod.PrinterPropertiesDialog()
    dlg.printer = _FakePrinter()
    dlg.ppd = False        # no PPD: Debian's handler takes the default-page path
    dlg._host = 'localhost'
    dlg._encryption = 'never'
    dlg.parent = None
    check('the real dialog has a Print Test Page button',
          dlg.btnPrintTestPage is not None, 'btnPrintTestPage missing')

    # --- a healthy submit queues the job, reports it, and starts the watcher
    #     that would surface a silent failure ---
    FakeConnection.mode = 'ok'
    FakeConnection.submitted.clear()
    FakeConnection.submitted_at = 0.0
    for records in DIALOGS.values():
        records.clear()
    POPEN_RECORDS.clear()
    _click(dlg)

    check('clicking the button queues a test-page job on the queue',
          FakeConnection.submitted == [QUEUE], FakeConnection.submitted)
    check('the submission is reported to the user',
          bool(DIALOGS['info']) and bool(DIALOGS['info'][0][0][1]),
          DIALOGS['info'])
    watcher = (len(POPEN_RECORDS) == 1 and POPEN_RECORDS[0][0][:3]
               == [str(HELPER), 'watch', QUEUE] and POPEN_RECORDS[0][0][3] == '--since')
    check('the stall watcher is launched detached for that queue',
          watcher and POPEN_RECORDS[0][1].get('start_new_session') is True,
          POPEN_RECORDS)
    since = float(POPEN_RECORDS[0][0][4]) if len(POPEN_RECORDS) == 1 else 0.0
    check('the watcher looks for jobs from the click, before the submit',
          since <= FakeConnection.submitted_at + 1e-6,
          (since, FakeConnection.submitted_at))

    # --- a backend failure is surfaced, never a false "submitted" ---
    FakeConnection.mode = 'raise'
    FakeConnection.submitted.clear()
    for records in DIALOGS.values():
        records.clear()
    POPEN_RECORDS.clear()
    _click(dlg)

    check('a backend failure is surfaced with its reason',
          FakeConnection.submitted == [QUEUE] and bool(DIALOGS['ipp'])
          and not DIALOGS['info'],
          (FakeConnection.submitted, DIALOGS['ipp'], DIALOGS['info']))

    if FAILED:
        print(f'PROBE FAILED ({len(FAILED)}): ' + '; '.join(FAILED), flush=True)
        return 1
    print('PROBE_ALL_OK', flush=True)
    return 0


if __name__ == '__main__':
    sys.exit(main())