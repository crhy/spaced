#!/usr/bin/python3
"""Announce once that an update did not boot and the previous system started.

crhy/spaced#449 item 3. The spaced-boot-good init script writes the notice
file when the machine came up on the previous entry while a one-shot kernel
boot was still pending. Shown at login; the button opens Spaced Update,
whose "Undo Last Update…" restores the restore point from before the
update (issue #449 item 2, shipped in the same package revision).

The init script writes "untried" instead when GRUB never started the new
kernel (crhy/spaced#503): nothing failed, so nothing must be undone.
"""
import os
import subprocess
import sys
from pathlib import Path

STATE = Path(os.environ.get('SPACED_BOOT_FALLBACK_DIR', '/var/lib/spaced/boot-fallback'))
NOTICE = STATE / 'notice'
HEADLINE = 'Spaced started the previous system because the update did not boot.'
ACTION = 'Open Spaced Update to undo it.'
UNTRIED_HEADLINE = 'Your update is fine, but this PC started an older Linux kernel.'
UNTRIED_ACTION = (
    'The start menu of this PC probably belongs to another system, such as Linux Mint, '
    'and does not list the new Spaced kernel yet. Start that system, run '
    '"sudo update-grub" in a terminal there, then start Spaced again.')

MANUAL_HEADLINE = 'A new Linux kernel is installed. Please choose it once yourself.'
MANUAL_ACTION = (
    'This PC keeps its start files on a disk where the start menu cannot remember a first '
    'try. At the next start, open "Advanced options" in the start menu and choose the newest '
    'kernel. Spaced makes it the default when it has worked. Until then the old kernel is used.')
REJECTED_HEADLINE = 'Spaced went back to the previous Linux kernel.'
REJECTED = {
    'nvidia': 'The NVIDIA graphics driver could not be built for the new kernel. Your PC works '
              'as before with the old one. Install a newer driver in the GPU Manager, or wait '
              'for the next update.',
    'display': 'The new kernel started, but no picture appeared on the screen. Your PC works as '
               'before with the old one. You can undo the update in Spaced Update.',
}


def load_gtk():
    """Import GTK only when a notice is really pending, like the other helpers."""
    import gi

    gi.require_version('Gtk', '3.0')
    from gi.repository import Gtk
    return Gtk


def show_text(Gtk, headline, text):
    dialog = Gtk.MessageDialog(
        message_type=Gtk.MessageType.INFO,
        buttons=Gtk.ButtonsType.CLOSE,
        text=headline,
    )
    dialog.format_secondary_text(text)
    dialog.run()
    dialog.destroy()


def show_notice(Gtk):
    dialog = Gtk.MessageDialog(
        message_type=Gtk.MessageType.WARNING,
        buttons=Gtk.ButtonsType.NONE,
        text=HEADLINE,
    )
    dialog.format_secondary_text(ACTION)
    dialog.add_button('Open Spaced Update', Gtk.ResponseType.OK)
    response = dialog.run()
    dialog.destroy()
    if response == Gtk.ResponseType.OK:
        subprocess.Popen(['spaced-update'], start_new_session=True)


def rejected_kernel():
    try:
        return (STATE / 'rejected').read_text().strip()
    except OSError:
        return ''


def notice_pending():
    """Only an empty notice counts as consumed.

    The state directory is root-owned 0755, so the session user cannot unlink
    inside it; the init script writes the notice 0666 so it can be emptied.
    """
    return NOTICE.exists() and NOTICE.stat().st_size > 0


def consume_notice():
    try:
        NOTICE.unlink()
    except OSError:
        try:
            NOTICE.write_text('')
        except OSError:
            pass


def main():
    if not notice_pending():
        return 0
    Gtk = load_gtk()
    kind = NOTICE.read_text().strip()
    if kind in REJECTED and os.uname().release == rejected_kernel():
        return 0  # still on the kernel without a working screen: tell after the restart
    try:
        if kind == 'untried':
            show_text(Gtk, UNTRIED_HEADLINE, UNTRIED_ACTION)
        elif kind == 'manual':
            show_text(Gtk, MANUAL_HEADLINE, MANUAL_ACTION)
        elif kind in REJECTED:
            show_text(Gtk, REJECTED_HEADLINE, REJECTED[kind])
        else:
            show_notice(Gtk)
    finally:
        consume_notice()
    return 0


if __name__ == '__main__':
    sys.exit(main())