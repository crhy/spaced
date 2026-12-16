#!/usr/bin/env python3
"""Drive the footprint guest's serial console and capture one measurement.

The installed rig boots with a serial getty (the measurement console, the same
channel ErdOS's own rig samples over). This connects to QEMU's serial socket,
signs in, confirms the idle desktop is up, runs the measurement script and
captures its JSON between the FOOTPRINT-JSON markers, then powers the guest
off. Everything is printed to stdout; the JSON is also written to --json-out.

Usage:
  serial-console.py --serial PATH --user USER --password PASS
                    --measure-cmd COMMAND [--json-out PATH]
                    [--boot-timeout S] [--desktop-timeout S]
                    [--measure-timeout S] [--no-poweroff]

Exit codes: 0 the JSON was captured and is valid; 1 a step timed out or the
JSON is invalid (the captured tail goes to stderr for diagnosis).
"""
import argparse
import json
import re
import socket
import sys
import time


class Serial:
    def __init__(self, path, timeout):
        self.buf = bytearray()
        self.mark = 0
        deadline = time.time() + timeout
        self.sock = None
        while time.time() < deadline:
            try:
                self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                self.sock.settimeout(1.0)
                self.sock.connect(path)
                return
            except OSError:
                time.sleep(0.5)
        raise SystemExit('cannot connect to the serial socket: %s' % path)

    def send(self, text):
        self.sock.sendall(text.encode())

    def pump(self):
        # Drain whatever the guest sent into the buffer without blocking long.
        self.sock.settimeout(0.5)
        try:
            while True:
                chunk = self.sock.recv(65536)
                if not chunk:
                    return False
                self.buf.extend(chunk)
        except socket.timeout:
            return True
        except OSError:
            return False

    def wait_for(self, pattern, timeout, description):
        # Wait for a regex in bytes arriving on the socket. The pattern is
        # searched only in bytes received after the call started, so echoed
        # command text can never satisfy it.
        deadline = time.time() + timeout
        regex = re.compile(pattern) if isinstance(pattern, str) else pattern
        socket_gone = 0
        while time.time() < deadline:
            self.pump()
            match = regex.search(bytes(self.buf[self.mark:]))
            if match:
                self.mark = len(self.buf)
                return match
            if not self.pump():
                # The socket went away: the guest is gone. A few seconds of
                # retries covers a poweroff mid-transmission; after that the
                # wait is over and the timeout message carries the tail.
                socket_gone += 1
                if socket_gone > 6:
                    break
            time.sleep(0.2)
        raise TimeoutError('timed out waiting for %s; last output:\n%s'
                           % (description, self.tail(2000)))

    def tail(self, count):
        return bytes(self.buf[-count:]).decode('utf-8', 'replace')


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--serial', required=True)
    parser.add_argument('--user', required=True)
    parser.add_argument('--password', required=True)
    parser.add_argument('--measure-cmd', required=True)
    parser.add_argument('--json-out', default='')
    parser.add_argument('--boot-timeout', type=float, default=300)
    parser.add_argument('--desktop-timeout', type=float, default=180)
    parser.add_argument('--measure-timeout', type=float, default=420)
    parser.add_argument('--no-poweroff', action='store_true')
    args = parser.parse_args()

    serial = Serial(args.serial, 60)
    try:
        # The getty prints the issue banner then "login:"; nudge it until one
        # appears (a slow boot or a finished boot both land here).
        prompt_deadline = time.time() + args.boot_timeout
        logged_in = False
        while time.time() < prompt_deadline:
            serial.pump()
            if re.search(rb'[Ll]ogin:', bytes(serial.buf[serial.mark:])):
                serial.send('%s\n' % args.user)
                serial.wait_for(rb'Password:', 20, 'the password prompt')
                serial.send('%s\n' % args.password)
                serial.wait_for(rb'[$#] ', 30, 'the shell prompt after login')
                logged_in = True
                break
            serial.send('\n')
            time.sleep(4)
        if not logged_in:
            raise TimeoutError('no login prompt within %ss; tail:\n%s'
                               % (args.boot_timeout, serial.tail(2000)))

        # Echo is off from here on: the command text the console repeats back
        # contains the very markers this driver waits for, and only real guest
        # output may satisfy them.
        serial.send('stty -echo\n')
        serial.send("PS1='SB2>'; export PS1\n")
        serial.wait_for(rb'SB2>', 20, 'a controllable shell')

        # The methodology measures a signed-in, idle desktop: confirm the
        # session is really up before the sampler starts its two-minute settle.
        desktop_deadline = time.time() + args.desktop_timeout
        while True:
            serial.send('pgrep -x mate-session >/dev/null 2>&1 '
                        '&& echo SB2-DESKTOP-OK || echo SB2-DESKTOP-MISSING\n')
            match = serial.wait_for(rb'SB2-DESKTOP-(OK|MISSING)', 30,
                                    'the desktop check')
            if match.group(1) == b'OK':
                break
            if time.time() > desktop_deadline:
                raise TimeoutError('the desktop never came up within %ss'
                                   % args.desktop_timeout)
            time.sleep(10)
        print('SERIAL: desktop session is up', flush=True)

        serial.send(args.measure_cmd + '\n')
        serial.wait_for(rb'SB2-MEASURE-DONE', args.measure_timeout,
                        'the measurement to finish')
        begin = bytes(serial.buf).find(b'FOOTPRINT-JSON-BEGIN')
        end = bytes(serial.buf).find(b'FOOTPRINT-JSON-END')
        if begin < 0 or end < begin:
            raise SystemExit('the measurement output has no JSON markers; tail:\n%s'
                             % serial.tail(3000))
        body = bytes(serial.buf[begin:end]).decode('utf-8', 'replace')
        body = body[body.find('{'):]
        report = json.loads(body[:body.rfind('}') + 1])
        print('SERIAL: captured a valid footprint JSON (%d samples)'
              % len(report.get('ram_samples', [])), flush=True)
        if args.json_out:
            with open(args.json_out, 'w', encoding='utf-8') as handle:
                json.dump(report, handle, indent=2)
                handle.write('\n')
            print('WROTE: %s' % args.json_out, flush=True)

        if not args.no_poweroff:
            # The installed root is locked; the benchmark account is in sudo.
            serial.send("printf '%s\\n' '%s' | sudo -S -p '' poweroff\n"
                        % (args.password, args.password))
            # The guest's shutdown output ends when the socket closes.
            deadline = time.time() + 25
            while time.time() < deadline and serial.pump():
                time.sleep(0.5)
    except TimeoutError as error:
        print('SERIAL: FAILED %s' % error, file=sys.stderr, flush=True)
        return 1
    finally:
        try:
            serial.sock.close()
        except OSError:
            pass
    return 0


if __name__ == '__main__':
    sys.exit(main())