#!/usr/bin/python3

## system-config-printer

## Copyright (C) 2006, 2007, 2008, 2009, 2010, 2011, 2012, 2013, 2014 Red Hat, Inc.
## Authors:
##  Tim Waugh <twaugh@redhat.com>
##  Florian Festi <ffesti@redhat.com>

## This program is free software; you can redistribute it and/or modify
## it under the terms of the GNU General Public License as published by
## the Free Software Foundation; either version 2 of the License, or
## (at your option) any later version.

## This program is distributed in the hope that it will be useful,
## but WITHOUT ANY WARRANTY; without even the implied warranty of
## MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
## GNU General Public License for more details.

## You should have received a copy of the GNU General Public License
## along with this program; if not, write to the Free Software
## Foundation, Inc., 51 Franklin Street, Fifth Floor, Boston, MA  02110-1301, USA.

## Spaced Linux (issue #495): this file owns
## /usr/share/system-config-printer/printerproperties.py, a path Debian's
## system-config-printer-common also owns, so spaced-mate-default-settings'
## preinst runs "dpkg-divert --package spaced-mate-default-settings --rename
## --add" and moves the Debian copy to printerproperties.py.distrib (postrm
## removes the diversion).  This keeps a thin override of that module rather
## than a full copy: it loads the diverted file and re-exports it, replacing
## only PrinterPropertiesDialog.on_btnPrintTestPage_clicked (), which Debian
## backs with a "Test page submitted as job N" dialog and nothing else - so
## when the queue's device URI is a DNS-SD name (dnssd://...) that this
## machine's mDNS stack Cannot resolve, the job sits in the queue while the
## CUPS dnssd backend retries forever and the button looks like it did
## nothing.  The override records the click time before Debian's handler
## submits and then starts /usr/lib/spaced-linux/spaced-print-stall watch
## detached: that helper reports the stalled job with the reason CUPS left
## on it and, only after an explicit "yes", offers to re-point the queue to
## ipp://<ip>/ipp/print when that address still answers IPP.  Every other
## future Debian change to printerproperties.py keeps applying.

import importlib.machinery
import importlib.util
import os
import subprocess
import time


def _load_diverted_module():
    """Load Debian's printerproperties.py, wherever dpkg's diversion left it."""
    here = os.path.dirname(os.path.abspath(__file__))
    for path in (os.path.join(here, 'printerproperties.py.distrib'),
                 '/usr/share/system-config-printer/printerproperties.py.distrib',
                 '/usr/share/system-config-printer/printerproperties.py'):
        if not os.path.exists(path):
            continue
        if os.path.realpath(path) == os.path.realpath(__file__):
            continue  # this override itself, not the file it overrides
        # The diverted file is named printerproperties.py.distrib, so a
        # loader must be given explicitly instead of guessing from the suffix.
        loader = importlib.machinery.SourceFileLoader(
            'printerproperties_distrib', path)
        spec = importlib.util.spec_from_loader('printerproperties_distrib',
                                               loader)
        module = importlib.util.module_from_spec(spec)
        loader.exec_module(module)
        return module
    raise RuntimeError(
        'printerproperties.py: cannot find the Debian printerproperties.py to '
        'override; the spaced-mate-default-settings dpkg diversion is missing')


_distrib = _load_diverted_module()

PrinterPropertiesDialog = _distrib.PrinterPropertiesDialog


def _stall_helper():
    # The helper ships in the same package as this override; the environment
    # override is the test seam, the same style spaced-configure-printing
    # uses for its conf and init paths.
    for path in (os.environ.get('SPACED_PRINT_STALL_HELPER'),
                 '/usr/lib/spaced-linux/spaced-print-stall'):
        if path and os.path.exists(path):
            return path
    return None


_debian_on_btnPrintTestPage_clicked = (
    PrinterPropertiesDialog.on_btnPrintTestPage_clicked)


def _spaced_on_btnPrintTestPage_clicked(self, button):
    printer = self.printer
    # The watcher finds the job by its creation time, so the click is
    # recorded before Debian's handler submits anything.
    since = time.time()
    _debian_on_btnPrintTestPage_clicked(self, button)
    helper = _stall_helper()
    if helper is None or printer is None:
        return
    try:
        # Detached on purpose: the watcher outlives this dialog and only
        # speaks up through zenity when there is something to report (a
        # stall, or a re-point outcome), exiting silently otherwise.
        subprocess.Popen(
            [helper, 'watch', printer.name, '--since', str(since)],
            start_new_session=True,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        pass  # Debian's own "Submitted" report already happened


PrinterPropertiesDialog.on_btnPrintTestPage_clicked = (
    _spaced_on_btnPrintTestPage_clicked)