#!/usr/bin/env python3
"""Aggregate the cold-boot runs into the published boot.json (issue #490).

Reads scripts/vm/boot/run-boot.sh's per-run reports (boot-run<N>.json) and
their timestamped serial captures, lays the host clock over the guest's boot
output, and writes one schema-1 report: the median of the raw
power-on-to-signed-in-idle-desktop samples, the per-run raw samples, the
bootchart-style milestone timeline of the median boot, and the top five
slowest stages. The raw serial streams stay in the work directory; their
sha256 is recorded here, and the report embeds what the published numbers
are derived from.

Usage:
  aggregate-boot.py --work-dir DIR --git-rev REV --out PATH
                    [--iso-sha256 HEX] [--iso-bytes N] [--runs 5]

Exit codes: 0 ok; 1 a run report is missing or a run did not measure.
"""
import argparse
import datetime
import hashlib
import json
import os
import re
import subprocess
import sys

# The bootchart-style milestones, in the order they appear on the serial
# console of the rig's instrumented boot. The label names the stage in the
# published timeline; the pattern is matched against one stripped raw line.
MILESTONES = [
    ('kernel start', re.compile(rb'^\[\s*0\.000000\] Linux version')),
    # The kernel prints this one with its own timestamp prefix.
    ('initramfs runs',
     re.compile(rb'^(?:\[\s*[0-9.]+\]\s*)?Run /init as init process')),
    ('runlevel S concurrent boot',
     re.compile(rb'^Using makefile-style concurrent boot in runlevel S')),
    ('initramfs switch to real root',
     re.compile(rb'^Begin: Running /scripts/init-bottom')),
    ('INIT entering runlevel 2', re.compile(rb'^INIT:\s+Entering runlevel:\s+2')),
    ('runlevel 2 concurrent boot',
     re.compile(rb'^Using makefile-style concurrent boot in runlevel 2')),
]
# Every sysvinit service start is a milestone too; the labels come from the
# log itself ("Starting <description>: <script>."). The rcS/rc2 steps that
# report "<step>...done." are milestones as well; lines interleaved with
# kernel output never match the anchored patterns and are skipped.
SERVICE_RE = re.compile(rb'^Starting [^\r\n:]+:\s+\S+\.\s*$')
DONE_STEP_RE = re.compile(rb'^(.{3,100}?)\.\.\.done\.\s*$')
MARKER_RE = re.compile(rb'SPACED-BOOT-MARKER[^\r\n]*')
KERNEL_TS_RE = re.compile(rb'^\[\s*([0-9]+\.[0-9]+)\]')


def epoch_at(arrivals, offset):
    # The host arrival epoch of the serial chunk that carried the byte at
    # offset; arrivals is the per-run chunk table from boot-console.py.
    for end, epoch in arrivals:
        if end > offset:
            return epoch
    return arrivals[-1][1] if arrivals else 0.0


def timeline(raw, arrivals, poweron_epoch):
    # One milestone per interesting serial line, each with its host arrival
    # epoch; the guest's own kernel timestamps ride along where present.
    # The synthetic first milestone is the host power-on epoch, so the
    # firmware and GRUB menu stage is part of the published breakdown; the
    # timeline stops at the desktop-ready marker (shutdown output is not a
    # boot stage).
    out = [{
        'milestone': 'power on (host epoch)',
        'host_epoch': round(poweron_epoch, 6),
        'guest_kernel_seconds': None,
        'line': '',
    }]
    offset_cursor = 0
    for piece in raw.split(b'\n'):
        end = offset_cursor + len(piece) + 1
        offset_cursor = end
        clean = piece.strip()
        if not clean:
            continue
        label = None
        for name, pattern in MILESTONES:
            if pattern.match(clean):
                label = name
                break
        if label is None and SERVICE_RE.match(clean):
            label = 'service: ' + clean.decode('utf-8', 'replace')[9:-1]
        if label is None:
            m = DONE_STEP_RE.match(clean)
            if m:
                label = 'rc step: ' + m.group(1).decode('utf-8', 'replace')
        if label is None and MARKER_RE.search(piece):
            label = 'desktop session up (marker)'
        if label is None:
            continue
        kernel_seconds = None
        m = KERNEL_TS_RE.match(piece)
        if m:
            kernel_seconds = float(m.group(1))
        out.append({
            'milestone': label,
            # end - 1 is the line's own newline: the chunk that carried it
            # completed the line. end would fall into the next chunk when
            # the newline ended its chunk (the marker did), misdating the
            # milestone by the following quiet period.
            'host_epoch': round(epoch_at(arrivals, end - 1), 6),
            'guest_kernel_seconds': kernel_seconds,
            'line': clean.decode('utf-8', 'replace')[:160],
        })
        if label == 'desktop session up (marker)':
            break
    return out


def median(sorted_values):
    n = len(sorted_values)
    if n % 2:
        return sorted_values[n // 2]
    return (sorted_values[n // 2 - 1] + sorted_values[n // 2]) / 2.0


def sha256_of(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as handle:
        for block in iter(lambda: handle.read(1 << 20), b''):
            digest.update(block)
    return digest.hexdigest()


def qemu_version():
    try:
        out = subprocess.run(['qemu-system-x86_64', '--version'],
                             capture_output=True, text=True, timeout=10)
        return out.stdout.splitlines()[0] if out.stdout else 'unknown'
    except Exception:
        return 'unknown'


def version_of():
    here = os.path.dirname(os.path.abspath(__file__))
    root = os.path.abspath(os.path.join(here, '..', '..', '..'))
    try:
        with open(os.path.join(root, 'VERSION'), encoding='utf-8') as handle:
            return handle.read().strip()
    except OSError:
        return 'unknown'


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--work-dir', required=True)
    parser.add_argument('--git-rev', required=True)
    parser.add_argument('--out', required=True)
    parser.add_argument('--iso-sha256', default='')
    parser.add_argument('--iso-bytes', type=int, default=0)
    parser.add_argument('--runs', type=int, default=5)
    args = parser.parse_args()

    runs = []
    for index in range(1, args.runs + 1):
        path = os.path.join(args.work_dir, 'run%d' % index,
                            'boot-run%d.json' % index)
        if not os.path.isfile(path):
            print('missing run report: %s' % path, file=sys.stderr)
            return 1
        with open(path, encoding='utf-8') as handle:
            report = json.load(handle)
        if 'TIMEOUT' in report.get('marker_line', ''):
            print('run %d: the desktop marker timed out' % index,
                  file=sys.stderr)
            return 1
        if 'host_poweron_to_desktop_seconds' not in report:
            print('run %d: no host timing in the report' % index,
                  file=sys.stderr)
            return 1
        raw_path = report.get('serial_raw_log', '')
        raw = b''
        arrivals = []
        if raw_path and os.path.isfile(raw_path):
            with open(raw_path, 'rb') as handle:
                raw = handle.read()
            arrivals = [(item['offset'], item['epoch'])
                        for item in report.get('serial_chunk_arrivals', [])]
            report['serial_raw_log_sha256'] = sha256_of(raw_path)
        report['stage_timeline'] = timeline(
            raw, arrivals, report.get('host_poweron_epoch', 0.0)) if raw else []
        runs.append(report)
        print('run %d: power-on to desktop %.3f s (guest uptime at the '
              'marker %.3f s)' % (
                  index,
                  report['host_poweron_to_desktop_seconds'],
                  report.get('guest_uptime_at_desktop_seconds', -1.0)),
              flush=True)

    host_samples = sorted(r['host_poweron_to_desktop_seconds'] for r in runs)
    guest_samples = sorted(r.get('guest_uptime_at_desktop_seconds', 0.0)
                           for r in runs)
    median_host = median(host_samples)
    median_guest = median(guest_samples)

    # The stage timeline of the run whose host total is closest to the
    # median, so the published breakdown belongs to a real boot.
    median_run = min(runs, key=lambda r: abs(
        r['host_poweron_to_desktop_seconds'] - median_host))
    timeline_points = median_run['stage_timeline']
    stages = []
    for i in range(1, len(timeline_points)):
        stages.append({
            'stage': '%s -> %s' % (timeline_points[i - 1]['milestone'],
                                   timeline_points[i]['milestone']),
            'seconds': round(timeline_points[i]['host_epoch']
                             - timeline_points[i - 1]['host_epoch'], 3),
        })
    slowest = sorted(stages, key=lambda s: s['seconds'], reverse=True)[:5]

    report = {
        'schema': 1,
        'measured_at': datetime.datetime.now(datetime.timezone.utc)
        .strftime('%Y-%m-%dT%H:%M:%SZ'),
        'issue': 490,
        'rig': {
            'same_as_footprint': True,
            'note': 'scripts/vm/footprint rig: fresh offline UEFI QEMU/KVM '
                    'installation of the tagged ISO, 2 vCPU, 2 GiB RAM, '
                    '24 GiB virtio disk, 1280x800 VirtIO display, no '
                    'network; the measured boots run from the installed '
                    'disk with the installation media detached.',
            'qemu': qemu_version(),
            'git_rev': args.git_rev,
        },
        'release': {
            'version': version_of(),
            'iso_sha256': args.iso_sha256 or None,
            'iso_bytes': args.iso_bytes or None,
        },
        'methodology': {
            'definition': 'Host epoch from just before QEMU starts (power '
                          'on, including the OVMF firmware and the shipped '
                          '5 s GRUB menu) to the arrival of the guest-side '
                          'desktop-ready marker: the autologin MATE session '
                          'is up, the signed-in idle desktop.',
            'marker': 'Rig-only inittab sysinit hook waits for the '
                      'autologin mate-session process and prints '
                      'SPACED-BOOT-MARKER uptime=<seconds since kernel '
                      'start> epoch=<guest wall clock> to the system '
                      'console; the host timestamps its arrival.',
            'instrumented_cmdline': 'loglevel=7 console=ttyS0,115200; the '
                                    'shipped quiet boot is replaced for the '
                                    'stage log (disclosed overhead).',
            'stage_timeline': 'Host clock laid over the raw serial capture '
                              'of the median boot; stage seconds are gaps '
                              'between consecutive milestones. The init '
                              'runlevels boot with startpar -p 4, so '
                              'service start lines interleave and the gaps '
                              'are the bootchart-style approximation.',
            'cold_boot': 'Each run is a full power cycle of the same '
                         'installed disk; QEMU is started fresh.',
            'first_boot_snapshot': 'The fresh-install Timeshift restore '
                                   'point stays pending; each measurement '
                                   'power-off lands well before the '
                                   'snapshot daemon 120 s settle, so no '
                                   'boot window overlaps it.',
        },
        'median_host_poweron_to_desktop_seconds': median_host,
        'median_host_range_seconds': [host_samples[0], host_samples[-1]],
        'median_guest_uptime_at_desktop_seconds': median_guest,
        'median_guest_uptime_range_seconds': [guest_samples[0],
                                              guest_samples[-1]],
        'median_run': next(i for i, r in enumerate(runs, 1)
                           if r is median_run),
        'runs': runs,
        'slowest_stages_median_boot': slowest,
    }
    with open(args.out, 'w', encoding='utf-8') as handle:
        json.dump(report, handle, indent=2)
        handle.write('\n')
    print('WROTE: %s' % args.out, flush=True)
    print('RESULT: runs=%d median_host=%.3fs median_guest_uptime=%.3fs'
          % (len(runs), median_host, median_guest), flush=True)
    return 0


if __name__ == '__main__':
    sys.exit(main())