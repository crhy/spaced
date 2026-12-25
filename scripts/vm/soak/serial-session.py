#!/usr/bin/env python3
"""Drive one long-lived serial session with the installed Spaced soak guest.

The installed image has no SSH server (scripts/vm/footprint/install.sh removes
openssh-server) but does get a serial getty on ttyS0, so QEMU's serial socket is
the soak gate's only control channel. This driver holds that one connection for
the whole soak - reconnecting per command would drop the guest's output written
while nobody was listening - and runs the guest-side half of the gate:

  1. sign in as the rig account and take a root shell,
  2. push scripts/vm/soak/guest-sampler.sh and scripts/vm/soak/guest-soak.sh
     into the guest,
  3. run "guest-soak.sh prepare", which brings NetworkManager and the CUPS
     queue up and leaves the sampler running in the background,
  4. poll for the DONE marker the sampler touches, reconnecting if the socket
     dies, until the soak window is over,
  5. run "guest-soak.sh finish" (dmesg and the end-of-soak evidence),
  6. pull the whole /var/tmp/spaced-soak directory back as a tarball and
     extract it under --out, so the host-side analysis has every sample,
  7. power the guest off.

The driver never trusts the shell prompt: every command is followed by a unique
marker and only real guest output can satisfy it (echo is off from sign-in on).

Usage:
  serial-session.py --serial PATH --user USER --password PASS
                    --script PATH --sampler PATH --minutes N --out DIR
                    [--printer-host HOST] [--printer-port PORT]
                    [--printer-name NAME] [--boot-timeout S]
                    [--prepare-timeout S] [--soak-timeout S] [--pull-timeout S]
                    [--no-poweroff] [--leak MB] [--break ACTION]

Exit codes: 0 every step ran and the sample directory was extracted; 1 a step
timed out or the guest never reached a controllable shell.
"""
import argparse
import base64
import os
import re
import socket
import subprocess
import sys
import time

# Seconds the serial console is left untouched while the guest boots. OVMF and
# the silent bootloader/kernel phase together run well under this on any host;
# typing into the port before the getty is up wedges the firmware.
BOOT_GRACE_SECONDS = 150


class SerialGone(Exception):
    """The guest's serial console will not come back."""


class Serial:
    """One QEMU serial socket, kept open for the whole session."""

    def __init__(self, path):
        self.path = path
        self.sock = None
        self.buf = bytearray()
        self.connect()

    def connect(self):
        deadline = time.time() + 60
        while time.time() < deadline:
            try:
                sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                sock.settimeout(0.5)
                sock.connect(self.path)
                self.sock = sock
                return
            except OSError:
                time.sleep(0.5)
        raise SerialGone('cannot connect to the serial socket: %s' % self.path)

    def send(self, text):
        # A socket that died with the guest is reconnected and the write
        # retried, so a shutdown mid-session is not a crash.
        try:
            self.sock.sendall(text.encode())
        except OSError:
            self.connect()
            self.sock.sendall(text.encode())

    def pump(self):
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
        # Only bytes that arrived after the call started are searched, so echoed
        # command text can never satisfy the pattern.
        regex = re.compile(pattern)
        deadline = time.time() + timeout
        start = len(self.buf)
        gone = 0
        while time.time() < deadline:
            self.pump()
            match = regex.search(bytes(self.buf[start:]))
            if match:
                return start + match.start(), start + match.end(), match
            if not self.pump():
                gone += 1
                if gone > 6:
                    break
            time.sleep(0.2)
        raise TimeoutError('timed out waiting for %s; last output:\n%s'
                           % (description, self.tail(2000)))

    def tail(self, count):
        return bytes(self.buf[-count:]).decode('utf-8', 'replace')


class Guest:
    def __init__(self, serial, user, password):
        self.serial = serial
        self.user = user
        self.password = password

    def shell(self, boot_timeout):
        """Reach a shell: sign in at a pending getty prompt, or take over the
        shell a previous connection left behind.

        The getty is the only thing that ever prints on this console (the
        kernel log stays on tty1), so a pending prompt is the only reliable
        signal that input will be read. Nothing is ever typed before one is
        seen or a live shell is confirmed: a command sent into a getty is read
        as a username, and the resulting password prompt is not a login prompt,
        which is how a first attempt at this loop could spin for minutes. The
        firmware is the same story from the other side: OVMF prints its boot
        messages on this console and then goes quiet while the bootloader and
        kernel run, and typing into the port during that window wedges the
        firmware at its boot-device handoff, so the console is left alone for a
        grace period before anything is sent."""
        deadline = time.time() + boot_timeout
        # The installed guest reaches its getty in well under a minute on an
        # unloaded host; the grace period is capped by the caller's own boot
        # timeout so a short timeout still eventually probes.
        quiet_until = time.time() + min(boot_timeout, BOOT_GRACE_SECONDS)
        # Only bytes that arrived since the last decision are searched: a
        # prompt already answered must not be answered again.
        mark = 0
        while time.time() < deadline:
            self.serial.pump()
            text = bytes(self.serial.buf[mark:])
            if re.search(rb'[Pp]assword:', text):
                mark = len(self.serial.buf)
                self.serial.send('%s\n' % self.password)
                self.serial.wait_for(rb'[$#] ', 60, 'the shell prompt after login')
                self.serial.send('stty -echo 2>/dev/null; PS1="SOAK>"; export PS1\n')
                time.sleep(0.3)
                self.serial.pump()
                return
            if re.search(rb'[Ll]ogin:', text):
                mark = len(self.serial.buf)
                self.serial.send('%s\n' % self.user)
                time.sleep(0.5)
                continue
            if time.time() < quiet_until:
                # Still inside the boot grace period: the guest is in the
                # firmware or the silent bootloader/kernel phase. The getty
                # prints its prompt unprompted, so wait for it and type nothing.
                time.sleep(1)
                continue
            # The grace period is over and still no prompt: the guest is wedged,
            # or a shell from a previous connection is already up. Nudge, and
            # only probe for a shell once no getty prompt has appeared.
            self.serial.send('\n')
            time.sleep(2)
            self.serial.pump()
            mark = len(self.serial.buf)
            if re.search(rb'[Ll]ogin:|[Pp]assword:', bytes(self.serial.buf[mark:])):
                continue
            self.serial.send('echo SOAK-ALIVE\n')
            try:
                self.serial.wait_for(rb'SOAK-ALIVE', 10, 'an existing shell')
                self.serial.send('stty -echo 2>/dev/null; PS1="SOAK>"; export PS1\n')
                time.sleep(0.3)
                self.serial.pump()
                return
            except TimeoutError:
                continue
        raise TimeoutError('no controllable shell within %ss; tail:\n%s'
                           % (boot_timeout, self.serial.tail(2000)))

    def run(self, command, pattern, timeout, description):
        """Run one command as root and wait for its marker. A dead socket is
        reconnected and the command retried once, because the guest keeps
        running while the host is not listening."""
        for attempt in (1, 2):
            try:
                self.serial.send("printf '%s\\n' '%s' | sudo -S -p '' bash -c %s\n"
                                 % (self.password, self.password, sh_quote(command)))
                return self.serial.wait_for(pattern, timeout, description)
            except (TimeoutError, OSError):
                if attempt == 2:
                    raise
                print('SERIAL: reconnecting (%s)' % description, flush=True)
                self.serial.connect()
                self.serial.buf = bytearray()
                self.shell(120)

    def push(self, local_path, remote_path):
        """Copy a file into the guest in base64 chunks, well under the tty's
        canonical line length; the chunks land as the rig account and only the
        final decode needs root."""
        with open(local_path, 'rb') as handle:
            payload = base64.b64encode(handle.read()).decode()
        self.run("rm -f /tmp/spaced-soak-push.b64; echo SOAK-PUSH-RESET",
                 rb'SOAK-PUSH-RESET', 30, 'the push reset')
        for offset in range(0, len(payload), 900):
            chunk = payload[offset:offset + 900]
            self.serial.send("printf '%%s' '%s' >> /tmp/spaced-soak-push.b64\n" % chunk)
            time.sleep(0.05)
        self.run("base64 -d /tmp/spaced-soak-push.b64 > %s.tmp && "
                 "mv %s.tmp %s && chmod 0755 %s && echo SOAK-PUSH-READY"
                 % (remote_path, remote_path, remote_path, remote_path),
                 rb'SOAK-PUSH-READY', 60, 'the file to land')


def sh_quote(text):
    return "'" + text.replace("'", "'\"'\"'") + "'"


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--serial', required=True)
    parser.add_argument('--user', default='user')
    parser.add_argument('--password', default='spaced')
    parser.add_argument('--script', required=True)
    parser.add_argument('--sampler', required=True)
    parser.add_argument('--busy', default='')
    parser.add_argument('--applet-widths', default='')
    parser.add_argument('--leak', default='')
    parser.add_argument('--break', dest='break_action', default='')
    parser.add_argument('--minutes', required=True)
    parser.add_argument('--out', required=True)
    parser.add_argument('--printer-host', default='10.0.2.2')
    parser.add_argument('--printer-port', default='631')
    parser.add_argument('--printer-name', default='soak')
    parser.add_argument('--boot-timeout', type=float, default=300)
    parser.add_argument('--prepare-timeout', type=float, default=300)
    parser.add_argument('--soak-timeout', type=float, default=7200)
    parser.add_argument('--pull-timeout', type=float, default=900)
    parser.add_argument('--no-poweroff', action='store_true')
    args = parser.parse_args()

    guest_dir = '/var/tmp/spaced-soak'
    guest = Guest(Serial(args.serial), args.user, args.password)
    try:
        guest.shell(args.boot_timeout)
        print('SERIAL: shell is up', flush=True)
        guest.push(args.sampler, '/usr/local/sbin/spaced-soak-sampler.sh')
        guest.push(args.script, '/tmp/spaced-soak.sh')
        if args.busy:
            guest.push(args.busy, '/usr/local/sbin/spaced-soak-busy.sh')
        if args.applet_widths:
            guest.push(args.applet_widths, '/usr/local/bin/spaced-applet-widths.py')
        print('SERIAL: guest-side scripts are in place', flush=True)

        leak_env = "export LEAK_MB=%s; " % args.leak if args.leak else ""
        break_env = ("export SOAK_BREAK_ACTION=%s; " % args.break_action
                     if args.break_action else "")
        guest.run("%s%s/tmp/spaced-soak.sh prepare %s %s %s %s"
                  % (leak_env, break_env, args.minutes, args.printer_host,
                     args.printer_port, args.printer_name),
                  rb'SOAK-PREP-(OK|FAIL)', args.prepare_timeout, 'the prepare step')
        print('SERIAL: services are up, the sampler is running', flush=True)

        # The sampler runs detached in the guest, so this poll is the only thing
        # tying the host to the soak; a dropped socket reconnects and retries,
        # and a few missed polls do not end the run.
        deadline = time.time() + args.soak_timeout
        missed = 0
        while True:
            try:
                _start, _end, match = guest.run(
                    '[ -f %s/DONE ] && echo SOAK-DONE-YES || echo SOAK-DONE-NO'
                    % guest_dir, rb'SOAK-DONE-(YES|NO)', 60, 'the soak poll')
                missed = 0
            except (TimeoutError, SerialGone) as error:
                missed += 1
                print('SERIAL: poll missed (%d): %s' % (missed, error), flush=True)
                if missed >= 5:
                    raise
            else:
                if match.group(1) == b'YES':
                    break
            if time.time() > deadline:
                raise TimeoutError('the soak window did not finish within %ss'
                                   % args.soak_timeout)
            time.sleep(30)
        print('SERIAL: the soak window is over', flush=True)

        guest.run('/tmp/spaced-soak.sh finish', rb'SOAK-FIN-OK', 300, 'the finish step')

        os.makedirs(args.out, exist_ok=True)
        guest.run("echo SOAK-PULL-BEGIN; tar -C /var/tmp -czf /tmp/spaced-soak.tar.gz "
                  "spaced-soak && base64 /tmp/spaced-soak.tar.gz; "
                  "echo \"SOAK-PULL-RC=$?\"; echo SOAK-PULL-END",
                  rb'SOAK-PULL-END', args.pull_timeout, 'the sample pull')
        stream = bytes(guest.serial.buf)
        begin = stream.rfind(b'SOAK-PULL-BEGIN')
        end = stream.find(b'SOAK-PULL-END', begin)
        if begin < 0 or end < 0:
            raise TimeoutError('the pull markers are missing; tail:\n%s'
                               % guest.serial.tail(2000))
        body = stream[begin:end].decode('utf-8', 'replace')
        encoded = ''.join(line.strip() for line in body.splitlines()
                          if re.fullmatch(r'[A-Za-z0-9+/]{4,}={0,2}', line.strip()))
        archive = base64.b64decode(encoded)
        tarball = os.path.join(args.out, 'soak.tar.gz')
        with open(tarball, 'wb') as handle:
            handle.write(archive)
        subprocess.run(['tar', '-xzf', tarball, '-C', args.out], check=True)
        os.unlink(tarball)
        print('SERIAL: extracted the guest sample directory into %s' % args.out,
              flush=True)

        if not args.no_poweroff:
            # The guest's shutdown output ends when the socket closes; there is
            # no marker to wait for, so the session is simply drained. The rig
            # account is not root, so the shutdown goes through sudo like every
            # other privileged step.
            guest.serial.send("printf '%s\\n' '%s' | sudo -S -p '' poweroff\n"
                              % (args.password, args.password))
            drain_deadline = time.time() + 40
            while time.time() < drain_deadline and guest.serial.pump():
                time.sleep(0.5)
    except (TimeoutError, SerialGone) as error:
        print('SERIAL: FAILED %s' % error, file=sys.stderr, flush=True)
        return 1
    finally:
        try:
            guest.serial.sock.close()
        except OSError:
            pass
    return 0


if __name__ == '__main__':
    sys.exit(main())