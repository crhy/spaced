#!/usr/bin/env python3
"""Drive one cold boot of the installed Spaced rig and timestamp it (issue #490).

The boot benchmark measures power-on to signed-in idle desktop on the same
rig as the footprint benchmark (scripts/vm/footprint/run-footprint.sh): a
fresh offline UEFI QEMU/KVM installation of the tagged ISO, booted from disk
with the installation media detached. The installed system carries the rig's
serial getty and LightDM autologin (the install script's recorded additions),
plus the rig-only boot marker: an inittab sysinit hook that waits for the
autologin MATE session and prints one SPACED-BOOT-MARKER line to the system
console with the guest's own uptime.

This driver connects to the guest's serial socket the moment the host starts
QEMU, records the raw serial stream with host arrival timestamps (the
bootchart-style log: scripts/vm/boot/aggregate-boot.py turns it into the
stage timeline), waits for the marker, then signs in over the serial getty
and powers the guest off. It prints one JSON report to stdout and writes it
to --json-out.

Everything the host needs from one boot is in that report: the power-on and
desktop-ready host epochs, the guest's uptime at the marker, the raw serial
stream and its per-chunk arrival times, and the shutdown time.

Usage:
  boot-console.py --serial PATH --qmp PATH --poweron-epoch EPOCH
                  --user USER --password PASS [--json-out PATH]
                  [--marker-timeout S] [--login-timeout S]

Exit codes: 0 the marker was seen and the guest powered off; 1 a step timed
out (the captured tail goes to stderr for diagnosis).
"""
import argparse
import json
import os
import re
import socket
import sys
import time

MARKER_RE = re.compile(rb'SPACED-BOOT-MARKER(?:-TIMEOUT)?[^\r\n]*')


def load_serial_class():
    # The footprint rig's serial driver owns the socket handling; reuse its
    # Serial class so both rigs share one implementation. The module name has
    # a hyphen, so it is loaded by path.
    here = os.path.dirname(os.path.abspath(__file__))
    path = os.path.join(here, '..', 'footprint', 'serial-console.py')
    import importlib.util
    spec = importlib.util.spec_from_file_location('footprint_serial', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.Serial


class TimestampedSerial(load_serial_class()):
    # The parent Serial already owns connecting, pumping and waiting; this
    # subclass only records when each chunk of guest output arrives, so the
    # host clock can be laid over the boot timeline.
    def __init__(self, path, timeout):
        self.arrivals = []  # (byte offset after the chunk, host epoch)
        super().__init__(path, timeout)

    def pump(self):
        self.sock.settimeout(0.5)
        try:
            while True:
                chunk = self.sock.recv(65536)
                if not chunk:
                    return False
                self.arrivals.append((len(self.buf) + len(chunk), time.time()))
                self.buf.extend(chunk)
        except socket.timeout:
            return True
        except OSError:
            return False

    def epoch_at(self, offset):
        # The arrival epoch of the chunk that carried the byte at offset.
        for end, epoch in self.arrivals:
            if end > offset:
                return epoch
        return self.arrivals[-1][1] if self.arrivals else time.time()

    def wait_for_marker(self, timeout):
        # Wait for the guest's desktop-ready marker. The pattern is matched
        # in everything received so far plus what arrives next.
        deadline = time.time() + timeout
        while time.time() < deadline:
            self.pump()
            match = MARKER_RE.search(bytes(self.buf))
            if match:
                epoch = self.epoch_at(match.end())
                line = bytes(self.buf[match.start():match.end()]).decode(
                    'utf-8', 'replace')
                return line, epoch
            time.sleep(0.2)
        raise TimeoutError('the desktop-ready marker never arrived; tail:\n%s'
                           % self.tail(2000))

    def wait_for_login(self, timeout):
        # The serial getty spawns when init reaches runlevel 2, which can be
        # just before or just after the marker; nudge until a prompt is
        # waiting. The prompt may already sit in the buffer from before the
        # marker, so the whole buffer is searched, not just new bytes.
        deadline = time.time() + timeout
        while time.time() < deadline:
            self.pump()
            if re.search(rb'[Ll]ogin:', bytes(self.buf)):
                return
            self.send('\n')
            time.sleep(2)
        raise TimeoutError('no login prompt after the marker; tail:\n%s'
                           % self.tail(2000))

    def sign_in(self, user, password):
        self.send('%s\n' % user)
        self.wait_for(rb'Password:', 30, 'the password prompt')
        self.send('%s\n' % password)
        self.wait_for(rb'[$#] ', 60, 'the shell prompt after login')
        self.send('stty -echo\n')
        self.wait_for(rb'[$#] ', 30, 'a controllable shell')

    def tail(self, count):
        return bytes(self.buf[-count:]).decode('utf-8', 'replace')


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--serial', required=True)
    parser.add_argument('--qmp', required=True)
    parser.add_argument('--poweron-epoch', type=float, required=True,
                        help='host epoch recorded just before QEMU was started')
    parser.add_argument('--user', default='user')
    parser.add_argument('--password', default='spaced')
    parser.add_argument('--json-out', default='')
    parser.add_argument('--raw-out', default='')
    parser.add_argument('--marker-timeout', type=float, default=180)
    parser.add_argument('--login-timeout', type=float, default=120)
    args = parser.parse_args()

    serial = TimestampedSerial(args.serial, 60)
    report = {
        'host_poweron_epoch': args.poweron_epoch,
        'serial_socket': os.path.abspath(args.serial),
    }
    status = 0
    try:
        line, marker_epoch = serial.wait_for_marker(args.marker_timeout)
        report['marker_line'] = line
        report['host_marker_epoch'] = marker_epoch
        report['host_poweron_to_desktop_seconds'] = round(
            marker_epoch - args.poweron_epoch, 3)
        fields = dict(part.split('=', 1) for part in line.split() if '=' in part)
        if 'uptime' in fields:
            report['guest_uptime_at_desktop_seconds'] = float(fields['uptime'])
        if 'epoch' in fields:
            report['guest_epoch_at_desktop'] = float(fields['epoch'])
        if 'TIMEOUT' in line:
            status = 1
            print('SERIAL: the guest marker TIMED OUT', file=sys.stderr,
                  flush=True)

        # Sign in over the serial getty and power the guest off, the same way
        # the footprint rig ends its measurement session.
        serial.wait_for_login(args.login_timeout)
        serial.sign_in(args.user, args.password)
        print('SERIAL: signed in; powering the guest off', flush=True)
        serial.send("printf '%s\\n' '%s' | sudo -S -p '' poweroff\n"
                    % (args.password, args.password))
        deadline = time.time() + 60
        while time.time() < deadline and serial.pump():
            time.sleep(0.5)
        report['host_poweroff_epoch'] = time.time()

        if args.raw_out:
            with open(args.raw_out, 'wb') as handle:
                handle.write(bytes(serial.buf))
            report['serial_raw_log'] = os.path.abspath(args.raw_out)
        report['serial_chunk_arrivals'] = [
            {'offset': end, 'epoch': round(epoch, 6)}
            for end, epoch in serial.arrivals]
        if args.json_out:
            with open(args.json_out, 'w', encoding='utf-8') as handle:
                json.dump(report, handle, indent=2)
                handle.write('\n')
            print('WROTE: %s' % args.json_out, flush=True)
    except TimeoutError as error:
        print('SERIAL: FAILED %s' % error, file=sys.stderr, flush=True)
        status = 1
    finally:
        try:
            serial.sock.close()
        except OSError:
            pass
    print(json.dumps(report, indent=2))
    return status


if __name__ == '__main__':
    sys.exit(main())