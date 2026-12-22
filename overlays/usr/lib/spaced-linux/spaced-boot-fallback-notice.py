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


def load_gtk():
    """Import GTK only when a notice is really pending, like the other helpers."""
    import gi

    gi.require_version('Gtk', '3.0')
    from gi.repository import Gtk
    return Gtk


def show_untried(Gtk):
    dialog = Gtk.MessageDialog(
        message_type=Gtk.MessageType.INFO,
        buttons=Gtk.ButtonsType.CLOSE,
        text=UNTRIED_HEADLINE,
    )
    dialog.format_secondary_text(UNTRIED_ACTION)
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
    show = show_untried if NOTICE.read_text().strip() == 'untried' else show_notice
    try:
        show(Gtk)
    finally:
        consume_notice()
    return 0


if __name__ == '__main__':
    sys.exit(main())