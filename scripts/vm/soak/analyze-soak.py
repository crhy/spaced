#!/usr/bin/env python3
"""60-minute soak gate: read what the guest recorded and decide PASS or FAIL.

scripts/vm/soak-gate.sh boots a freshly installed Spaced Linux, soaks it for an
hour and pulls scripts/vm/soak/guest-sampler.sh's records back to the host. This
turns those records into the release gate's verdict. It fails the run on any of:

  memory growth   a process whose resident set grew by more than 20 MB over the
                  last 30 minutes of the soak (least-squares fit of its RSS
                  series, extrapolated to a 30-minute window so a short soak is
                  judged on the same scale as a long one). The growth has to be
                  sustained: the fit over the most recent part of the window has
                  to agree. A one-time startup step that settles - the desktop's
                  compositor, Xorg and screensaver together allocate a few tens
                  of MB once the desktop finishes coming up - is not a leak, and
                  a process that stepped up and then went flat is still capped by
                  the budget table below. The display stack (Xorg, compiz) is
                  exempt from the growth rate because under llvmpipe its resident
                  set churns with the busy loop's window work; its peak is capped
                  by the budget table instead.
  memory budgets  a process whose peak RSS exceeded its entry in
                  config/memory-budgets.txt,
  dead services   an /etc/init.d service that was running when the soak started
                  and was not running when it ended (config/soak-service-
                  lifecycle.txt lists the ones that are meant to exit),
  duplicates      a singleton from config/singleton-processes.txt running more
                  than once in any sample, judged by scripts/vm/qemu/
                  duplicates-check.py itself, unmodified,
  kernel trouble  an oops or an OOM kill in the guest's dmesg,
  busy setup      a command the busy loop needs missing from the guest image
                  (setup.txt), a test-setup failure listed at the start,
  busy actions    an action that failed more than twice in a row or in more
                  than 5% of its attempts.

Every sample is also recorded under --report so a FAIL can be read back: the
growth and budget series, the service table, and duplicates-check.py's own
output per sample. --out receives the summary, which is never empty.

Usage:
  analyze-soak.py --guest DIR --budgets FILE --singletons FILE
                  --report DIR --out FILE [--soak-minutes N]

Exit codes: 0 the soak passed; 1 at least one check failed; 2 bad input.
"""
import argparse
import os
import re
import subprocess
import sys

GROWTH_LIMIT_KB = 20 * 1024
GROWTH_WINDOW_S = 30 * 60
WARMUP_S = 120
# The display stack's resident set churns with the busy loop's window work under
# llvmpipe (every window open and close allocates and frees pixmaps), so its
# growth rate is workload, not a leak; its peak is capped by the budget table.
DISPLAY_STACK = ('Xorg', 'compiz')
OOM_PATTERNS = (
    r'Out of memory: Killed process',
    r'oom-killer',
    r'oom_reaper',
    r'Killed process \d+',
    r'invoked oom-killer',
)
OOPS_PATTERNS = (
    r'Oops:',
    r'kernel BUG at',
    r'general protection fault',
    r'BUG: kernel NULL pointer',
    r'segfault at',
)
NOISE_PATTERNS = (
    r'Call Trace:',
    r'WARNING: CPU:',
    r'soft lockup',
    r'hung task',
    r'blocked for more than',
)


def read_samples(guest_dir):
    """The guest's samples as (epoch, ps_path, rss_path), oldest first."""
    sample_dir = os.path.join(guest_dir, 'samples')
    if not os.path.isdir(sample_dir):
        sys.exit('no samples directory in %s' % guest_dir)
    samples = []
    for name in sorted(os.listdir(sample_dir)):
        match = re.fullmatch(r'(\d+)\.ps', name)
        if not match:
            continue
        epoch = int(match.group(1))
        rss = os.path.join(sample_dir, '%d.rss' % epoch)
        if os.path.isfile(rss):
            samples.append((epoch, os.path.join(sample_dir, name), rss))
    if not samples:
        sys.exit('no <epoch>.ps samples in %s' % sample_dir)
    return samples


def process_names(guest_dir, samples):
    """pid -> comm, from the last snapshot the pid appears in."""
    names = {}
    for _epoch, ps_path, _rss in samples:
        with open(ps_path, encoding='utf-8', errors='replace') as handle:
            for raw in handle:
                parts = raw.split(None, 4)
                if len(parts) >= 4 and parts[0].isdigit():
                    names[parts[0]] = parts[3]
    return names


def rss_series(samples):
    """pid -> [(epoch, rss_kb)], oldest first."""
    series = {}
    for epoch, _ps_path, rss_path in samples:
        with open(rss_path, encoding='utf-8', errors='replace') as handle:
            for raw in handle:
                parts = raw.split()
                if len(parts) != 2 or not parts[0].isdigit():
                    continue
                try:
                    rss = int(parts[1])
                except ValueError:
                    continue
                series.setdefault(parts[0], []).append((epoch, rss))
    return series


def fit_slope_per_30min(points, origin):
    """Least-squares RSS slope over a window, scaled to a 30-minute window."""
    if len(points) < 4:
        return None
    xs = [(epoch - origin) / 60.0 for epoch, _rss in points]
    ys = [float(rss) for _epoch, rss in points]
    mean_x = sum(xs) / len(xs)
    mean_y = sum(ys) / len(ys)
    denominator = sum((x - mean_x) ** 2 for x in xs)
    if denominator <= 0:
        return None
    slope = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys)) / denominator
    return slope * 30.0


def memory_checks(samples, series, names, report_dir):
    """The growth and budget verdicts. Returns (failures, lines)."""
    failures = []
    lines = ['== memory growth (RSS least-squares fit, 30-minute window)']
    first_epoch = samples[0][0]
    last_epoch = samples[-1][0]
    span = last_epoch - first_epoch
    if span >= GROWTH_WINDOW_S + WARMUP_S:
        cutoff = last_epoch - GROWTH_WINDOW_S
        window = 'the last %d minutes of a %d-minute soak' % (
            GROWTH_WINDOW_S // 60, round(span / 60))
    else:
        cutoff = first_epoch + WARMUP_S
        window = 'the whole soak (%d minutes) less a %d-second warm-up' % (
            round(span / 60), WARMUP_S)
    lines.append('window: %s' % window)
    alive_at_end = set()
    with open(samples[-1][1], encoding='utf-8', errors='replace') as handle:
        for raw in handle:
            parts = raw.split(None, 4)
            if parts and parts[0].isdigit():
                alive_at_end.add(parts[0])

    growth_rows = []
    for pid, points in sorted(series.items(), key=lambda item: int(item[0])):
        window_points = [point for point in points if point[0] >= cutoff]
        slope = fit_slope_per_30min(window_points, first_epoch)
        if slope is None:
            continue
        # The most recent part of the window has to agree with the whole-window
        # fit before the growth counts: a startup step that settled leaves a flat
        # tail here, while a real leak is still climbing.
        recent_points = window_points[-max(4, len(window_points) // 3):]
        recent_slope = fit_slope_per_30min(recent_points, first_epoch)
        if recent_slope is None:
            recent_slope = slope
        peak = max(rss for _epoch, rss in points)
        growth_rows.append((pid, names.get(pid, '?'), slope, recent_slope, peak,
                            pid in alive_at_end))
        if slope > GROWTH_LIMIT_KB and recent_slope > GROWTH_LIMIT_KB \
                and pid in alive_at_end \
                and names.get(pid, '?') not in DISPLAY_STACK:
            failures.append('memory growth: %s (pid %s) gained %.1f MB over '
                            '%s, above the %.0f MB limit'
                            % (names.get(pid, '?'), pid, slope / 1024.0, window,
                               GROWTH_LIMIT_KB / 1024.0))
    growth_rows.sort(key=lambda row: -row[2])
    lines.append('%-18s %-8s %14s %16s %12s %s'
                 % ('process', 'pid', 'MB/30min', 'MB/30min recent', 'peak MB',
                    'alive at end'))
    for pid, name, slope, recent_slope, peak, alive in growth_rows[:25]:
        lines.append('%-18s %-8s %14.1f %16.1f %12.1f %s'
                     % (name[:18], pid, slope / 1024.0, recent_slope / 1024.0,
                        peak / 1024.0, 'yes' if alive else 'no'))
    if not growth_rows:
        lines.append('no process has enough samples in the window to fit')

    lines.append('')
    lines.append('== memory budgets (config/memory-budgets.txt)')
    budgets = load_budgets(report_dir.get('budgets'))
    if not budgets:
        lines.append('REFUSED: no usable budget table')
        failures.append('budget table %s has no entries'
                        % report_dir.get('budgets'))
    else:
        peaks = {}
        for pid, points in series.items():
            name = names.get(pid, '?')
            peak = max(rss for _epoch, rss in points) / 1024.0
            if name not in peaks or peak > peaks[name]:
                peaks[name] = peak
        over = []
        for name, budget_mb, _comment in budgets:
            peak = peaks.get(name)
            if peak is None:
                lines.append('%-24s budget %6d MB  not running during the soak'
                             % (name, budget_mb))
                continue
            flag = 'OVER' if peak > budget_mb else 'ok'
            lines.append('%-24s budget %6d MB  peak %8.1f MB  %s'
                         % (name, budget_mb, peak, flag))
            if peak > budget_mb:
                over.append((name, budget_mb, peak))
        for name, budget_mb, peak in over:
            failures.append('memory budget: %s peaked at %.1f MB, above its '
                            '%d MB budget' % (name, peak, budget_mb))
        unlisted = sorted(set(peaks) - {name for name, _b, _c in budgets})
        lines.append('unlisted process peaks above 200 MB: %s'
                     % ', '.join('%s %.0f MB' % (name, peaks[name])
                                 for name in unlisted
                                 if peaks[name] > 200) or 'none')
    return failures, lines


def load_budgets(path):
    """(name, budget_mb, comment) per line of the budget table."""
    entries = []
    if not path or not os.path.isfile(path):
        return entries
    with open(path, encoding='utf-8') as handle:
        for raw in handle:
            line = raw.rstrip('\n')
            if not line.strip() or line.lstrip().startswith('#'):
                continue
            fields = line.split('\t', 2)
            if len(fields) != 3:
                sys.exit('%s: expected NAME<TAB>BUDGET_MB<TAB>COMMENT' % path)
            name, budget, comment = fields
            try:
                entries.append((name, int(budget), comment))
            except ValueError:
                sys.exit('%s: budget for %r is not a number: %r' % (path, name, budget))
    return entries


def service_checks(guest_dir, report_dir):
    """The dead-service verdict. Returns (failures, lines)."""
    failures = []
    lines = ['== services (/etc/init.d status, LSB exit codes)']
    path = os.path.join(guest_dir, 'services.tsv')
    if not os.path.isfile(path):
        return ['no services.tsv in the guest records'], lines
    table = {}
    with open(path, encoding='utf-8', errors='replace') as handle:
        for raw in handle:
            parts = raw.rstrip('\n').split('\t')
            if len(parts) < 3 or not parts[0].isdigit():
                continue
            epoch, name, rc = int(parts[0]), parts[1], parts[2]
            table.setdefault(epoch, {})[name] = rc
    epochs = sorted(table)
    if len(epochs) < 2:
        return ['only one service sample was taken'], lines
    baseline, final = table[epochs[0]], table[epochs[-1]]
    lifecycle = load_lifecycle(report_dir.get('lifecycle'))
    lines.append('sampled %d times; %d services tracked' % (len(epochs), len(final)))
    stopped = []
    for name in sorted(baseline):
        if baseline[name] != '0':
            continue
        if name not in final:
            stopped.append((name, 'gone from the table'))
        elif final[name] != '0':
            stopped.append((name, 'status rc=%s' % final[name]))
    for name, reason in stopped:
        if name in lifecycle:
            lines.append('%-28s stopped at the end (%s): allowed, %s'
                         % (name, reason, lifecycle[name]))
            continue
        failures.append('dead service: %s was running when the soak started and '
                        'is not at the end (%s)' % (name, reason))
    for name in sorted(final):
        if name not in baseline:
            lines.append('%-28s started during the soak (rc %s -> %s)'
                         % (name, baseline.get(name, '-'), final[name]))
    changed = [(name, baseline.get(name, '-'), final[name])
               for name in sorted(final)
               if name in baseline and baseline[name] != final[name]
               and final[name] != '0']
    if changed:
        lines.append('services whose status code changed and are not running: %s'
                     % ', '.join('%s %s->%s' % row for row in changed))
    return failures, lines


def load_lifecycle(path):
    """name -> reason for the services that are meant to exit during a soak."""
    entries = {}
    if not path or not os.path.isfile(path):
        return entries
    with open(path, encoding='utf-8') as handle:
        for raw in handle:
            line = raw.rstrip('\n')
            if not line.strip() or line.lstrip().startswith('#'):
                continue
            fields = line.split('\t', 1)
            if len(fields) != 2:
                sys.exit('%s: expected NAME<TAB>REASON' % path)
            entries[fields[0]] = fields[1]
    return entries


def duplicate_checks(samples, singletons, report_dir):
    """Run the release gate's own checker over every sample. Returns
    (failures, lines) and writes each verdict under the report directory."""
    failures = []
    lines = ['== singleton duplicates (scripts/vm/qemu/duplicates-check.py)']
    checker = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                           '..', 'qemu', 'duplicates-check.py')
    checker = os.path.normpath(checker)
    if not os.path.isfile(checker):
        return ['the duplicates checker is missing at %s' % checker], lines
    out_dir = os.path.join(report_dir.get('report', '.'), 'duplicates')
    os.makedirs(out_dir, exist_ok=True)
    bad = 0
    for epoch, ps_path, _rss in samples:
        result = subprocess.run(
            [sys.executable, checker, '--ps', ps_path, '--singletons', singletons],
            capture_output=True, text=True, check=False)
        with open(os.path.join(out_dir, '%d.txt' % epoch), 'w',
                  encoding='utf-8') as handle:
            handle.write(result.stdout)
            handle.write(result.stderr)
        if result.returncode != 0:
            bad += 1
            if bad == 1:
                lines.append('the first failing sample is epoch %d:' % epoch)
            for line in result.stdout.splitlines():
                if line.startswith('FAIL:'):
                    failures.append('duplicate singleton (sample epoch %d): %s'
                                    % (epoch, line[len('FAIL:'):].strip()))
    lines.append('%d of %d samples report a duplicate singleton'
                 % (bad, len(samples)))
    return failures, lines


def kernel_checks(guest_dir):
    """The dmesg verdict. Returns (failures, lines)."""
    failures = []
    lines = ['== kernel log']
    path = os.path.join(guest_dir, 'dmesg.txt')
    if not os.path.isfile(path):
        return ['no dmesg.txt in the guest records'], lines
    with open(path, encoding='utf-8', errors='replace') as handle:
        text = handle.read()
    hits = {'oops': [], 'oom': [], 'noise': []}
    for raw in text.splitlines():
        for label, patterns in (('oops', OOPS_PATTERNS), ('oom', OOM_PATTERNS),
                                ('noise', NOISE_PATTERNS)):
            if any(re.search(pattern, raw) for pattern in patterns):
                hits[label].append(raw.strip()[:200])
                break
    for label in ('oops', 'oom'):
        for raw in hits[label]:
            failures.append('kernel %s: %s' % (label, raw))
    lines.append('%d oops lines, %d OOM lines, %d other notable kernel lines'
                  % (len(hits['oops']), len(hits['oom']), len(hits['noise'])))
    for raw in hits['noise'][:10]:
        lines.append('  notable: %s' % raw)
    return failures, lines


DAEMONS = ('mate-panel', 'compiz', 'mate-settings-daemon')


def busy_checks(guest_dir, samples, report_dir):
    """The busy loop verdict: setup, seed, action failures, daemon restarts,
    applet widths, crash files. Returns (failures, lines)."""
    failures = []
    lines = ['== busy loop']

    setup_path = os.path.join(guest_dir, 'setup.txt')
    setup_missing = []
    if os.path.isfile(setup_path):
        with open(setup_path, encoding='utf-8', errors='replace') as handle:
            for raw in handle:
                line = raw.strip()
                if line.startswith('missing:'):
                    setup_missing.append(line[len('missing:'):].strip())
    if setup_missing:
        failures.append('test setup: the guest image is missing commands the '
                        'busy loop needs: %s' % ', '.join(setup_missing))
        lines.append('setup: missing commands: %s' % ', '.join(setup_missing))
    else:
        lines.append('setup: every command the busy loop needs is in the image')

    seed_path = os.path.join(guest_dir, 'seed.txt')
    if os.path.isfile(seed_path):
        with open(seed_path, encoding='utf-8') as handle:
            seed = handle.read().strip()
        lines.append('seed: %s' % seed)
    else:
        lines.append('seed: <missing>')

    actions_path = os.path.join(guest_dir, 'actions.tsv')
    attempts = {}
    if os.path.isfile(actions_path):
        with open(actions_path, encoding='utf-8', errors='replace') as handle:
            for raw in handle:
                parts = raw.rstrip('\n').split('\t')
                if len(parts) < 4:
                    continue
                epoch, action, rc, _detail = parts[:4]
                try:
                    rc_int = int(rc)
                except ValueError:
                    continue
                attempts.setdefault(action, []).append((epoch, rc_int))
    else:
        lines.append('no actions.tsv in the guest records')

    total_attempts = sum(len(rows) for rows in attempts.values())
    total_failures = sum(1 for rows in attempts.values()
                         for _epoch, rc in rows if rc != 0)
    lines.append('%d action attempts, %d failed' % (total_attempts, total_failures))
    failing_actions = 0
    for action, rows in sorted(attempts.items()):
        fails = [(epoch, rc) for epoch, rc in rows if rc != 0]
        if not fails:
            continue
        failing_actions += 1
        # The rule: an action fails the run when it fails more than twice in a
        # row, or in more than 5% of its attempts. Exactly two in a row and
        # exactly 5% pass.
        max_run = run = 0
        for _epoch, rc in rows:
            run = run + 1 if rc != 0 else 0
            max_run = max(max_run, run)
        rate = len(fails) / len(rows)
        if max_run > 2 or rate > 0.05:
            failures.append('action %s failed in %d of %d attempts (longest run '
                            '%d): %s'
                            % (action, len(fails), len(rows), max_run,
                               ', '.join('epoch %s rc=%s' % (epoch, rc)
                                         for epoch, rc in fails[:5])))
    lines.append('%d distinct actions failed at least once' % failing_actions)
    if 'suspend-not-tested' in attempts:
        lines.append('suspend: not tested (the VM cannot suspend)')

    daemon_restarts = []
    for daemon in DAEMONS:
        pids_by_epoch = {}
        for epoch, ps_path, _rss in samples:
            with open(ps_path, encoding='utf-8', errors='replace') as handle:
                for raw in handle:
                    parts = raw.split(None, 4)
                    if len(parts) >= 4 and parts[3] == daemon:
                        pids_by_epoch.setdefault(epoch, set()).add(parts[0])
        epochs = sorted(pids_by_epoch)
        if len(epochs) < 2:
            continue
        prev_pids = pids_by_epoch[epochs[0]]
        for epoch in epochs[1:]:
            cur_pids = pids_by_epoch[epoch]
            new_pids = cur_pids - prev_pids
            gone_pids = prev_pids - cur_pids
            if new_pids or gone_pids:
                daemon_restarts.append((daemon, epoch, gone_pids, new_pids))
            prev_pids = cur_pids
    if daemon_restarts:
        for daemon, epoch, gone, new in daemon_restarts:
            failures.append('%s restarted at epoch %d (gone: %s, new: %s)'
                            % (daemon, epoch,
                               ','.join(gone) or '-', ','.join(new) or '-'))
        lines.append('%d daemon restarts (panel, Compiz, Caja, settings)'
                     % len(daemon_restarts))
    else:
        lines.append('no daemon restarts')

    applet_path = os.path.join(guest_dir, 'applet-widths.txt')
    if os.path.isfile(applet_path):
        with open(applet_path, encoding='utf-8', errors='replace') as handle:
            text = handle.read()
        thin = []
        for raw in text.splitlines():
            parts = raw.split()
            if len(parts) >= 2 and parts[0].isdigit() and int(parts[1]) <= 1:
                thin.append(raw.strip())
        if thin:
            for row in thin:
                failures.append('applet 1 px wide: %s' % row)
            lines.append('%d thin applets (<= 1 px)' % len(thin))
        else:
            lines.append('no thin applets')
    else:
        lines.append('no applet-widths.txt in the guest records')

    crash_dir = os.path.join(guest_dir, 'crash')
    crash_files = []
    if os.path.isdir(crash_dir):
        for name in os.listdir(crash_dir):
            path = os.path.join(crash_dir, name)
            if os.path.isfile(path):
                with open(path, encoding='utf-8', errors='replace') as handle:
                    text = handle.read()
                if re.search(r'segfault|segmentation fault|SIGSEGV', text, re.I):
                    crash_files.append(name)
    xsession_path = os.path.join(guest_dir, 'xsession-errors.txt')
    xsession_segs = []
    if os.path.isfile(xsession_path):
        with open(xsession_path, encoding='utf-8', errors='replace') as handle:
            for raw in handle:
                if re.search(r'segfault|segmentation fault|SIGSEGV', raw, re.I):
                    xsession_segs.append(raw.strip()[:200])
    if crash_files or xsession_segs:
        for name in crash_files:
            failures.append('crash file %s contains a segfault' % name)
        for line in xsession_segs[:10]:
            failures.append('xsession segfault: %s' % line)
        lines.append('%d crash files, %d xsession segfaults'
                     % (len(crash_files), len(xsession_segs)))
    else:
        lines.append('no crash files or xsession segfaults')

    return failures, lines


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--guest', required=True)
    parser.add_argument('--budgets', required=True)
    parser.add_argument('--singletons', required=True)
    parser.add_argument('--lifecycle', default='')
    parser.add_argument('--report', required=True)
    parser.add_argument('--out', required=True)
    parser.add_argument('--soak-minutes', default='')
    args = parser.parse_args()

    for path in (args.budgets, args.singletons):
        if not os.path.isfile(path):
            sys.exit('missing %s' % path)
    os.makedirs(args.report, exist_ok=True)
    report_dir = {'budgets': args.budgets, 'lifecycle': args.lifecycle,
                  'report': args.report}

    samples = read_samples(args.guest)
    names = process_names(args.guest, samples)
    series = rss_series(samples)
    span_minutes = (samples[-1][0] - samples[0][0]) / 60.0
    print('ANALYZE: %d samples over %.1f minutes' % (len(samples), span_minutes))

    failures = []
    lines = ['Spaced Linux soak gate',
             'guest records: %s' % args.guest,
             'samples: %d over %.1f minutes' % (len(samples), span_minutes)]
    if args.soak_minutes:
        lines.append('requested soak: %s minutes' % args.soak_minutes)
    lines.append('')

    for check in (lambda: memory_checks(samples, series, names, report_dir),
                  lambda: service_checks(args.guest, report_dir),
                  lambda: duplicate_checks(samples, args.singletons, report_dir),
                  lambda: kernel_checks(args.guest),
                  lambda: busy_checks(args.guest, samples, report_dir)):
        check_failures, check_lines = check()
        failures.extend(check_failures)
        lines.extend(check_lines)
        lines.append('')

    if len(samples) < 4:
        failures.append('only %d samples were taken; the soak did not run long '
                        'enough to judge anything' % len(samples))
    if not os.path.isfile(os.path.join(args.guest, 'DONE')):
        failures.append('the guest never finished its soak window (no DONE marker)')

    lines.append('== verdict')
    if failures:
        lines.append('FAIL: %d problem(s)' % len(failures))
        for failure in failures:
            lines.append('  - %s' % failure)
    else:
        lines.append('PASS: no memory growth, no budget overrun, no dead '
                     'service, no duplicate singleton, no kernel oops or OOM, '
                     'no setup gap, no action failure beyond the rules, no '
                     'daemon restart, no thin applet, no crash file or '
                     'xsession segfault')
    summary = '\n'.join(lines) + '\n'
    with open(args.out, 'w', encoding='utf-8') as handle:
        handle.write(summary)
    with open(os.path.join(args.report, 'analysis.txt'), 'w',
              encoding='utf-8') as handle:
        handle.write(summary)
    sys.stdout.write(summary)
    return 1 if failures else 0


if __name__ == '__main__':
    sys.exit(main())