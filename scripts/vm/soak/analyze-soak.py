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
                  the budget table below.
  memory budgets  a process whose peak RSS exceeded its entry in
                  config/memory-budgets.txt,
  dead services   an /etc/init.d service that was running when the soak started
                  and was not running when it ended (config/soak-service-
                  lifecycle.txt lists the ones that are meant to exit),
  duplicates      a singleton from config/singleton-processes.txt running more
                  than once in any sample, judged by scripts/vm/qemu/
                  duplicates-check.py itself, unmodified,
  kernel trouble  an oops or an OOM kill in the guest's dmesg.

Every sample is also recorded under --report so a FAIL can be read back: the
growth and budget series, the service table, and duplicates-check.py's own
output per sample. --out receives the summary, which is never empty.

Usage:
  analyze-soak.py --guest DIR --budgets FILE --singletons FILE
                  --report DIR --out FILE [--soak-minutes N] [--workload FILE]

--workload FILE (config/soak-workload.txt): the soak ran under a desktop load.
Its third-party processes are listed but kept out of the growth verdict, and
the soak fails unless workload.log proves every required action ran.

Exit codes: 0 the soak passed; 1 at least one check failed; 2 bad input.
"""
import argparse
import fnmatch
import os
import re
import subprocess
import sys

GROWTH_LIMIT_KB = 20 * 1024
GROWTH_WINDOW_S = 30 * 60
WARMUP_S = 120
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


def load_workload(path):
    """(process patterns, {action: minimum}) from config/soak-workload.txt.

    "require-if TRIGGER ACTION MIN" applies only when the guest logged TRIGGER
    (e.g. the host found a real printer); it is stored as "TRIGGER?ACTION"."""
    patterns, required = [], {}
    if not path:
        return patterns, required
    with open(path, encoding='utf-8') as handle:
        for raw in handle:
            parts = raw.split('#', 1)[0].split()
            if len(parts) == 2 and parts[0] == 'process':
                patterns.append(parts[1])
            elif len(parts) == 3 and parts[0] == 'require' and parts[2].isdigit():
                required[parts[1]] = int(parts[2])
            elif len(parts) == 4 and parts[0] == 'require-if' and parts[3].isdigit():
                required['%s?%s' % (parts[1], parts[2])] = int(parts[3])
            elif len(parts) == 3 and parts[0] == 'growth-limit' and parts[2].isdigit():
                required['growth-limit:%s' % parts[1]] = int(parts[2])
    return patterns, required


def is_workload(name, patterns):
    return any(fnmatch.fnmatchcase(name, pattern) for pattern in patterns)


def workload_checks(guest_dir, required):
    """The desktop load really ran: enough proof lines of every kind."""
    failures = []
    lines = ['== desktop load (config/soak-workload.txt)']
    counts = {}
    path = os.path.join(guest_dir, 'workload.log')
    if os.path.isfile(path):
        with open(path, encoding='utf-8', errors='replace') as handle:
            for raw in handle:
                parts = raw.split()
                if len(parts) < 2:
                    continue
                key = parts[1]
                # Regression checks count per check: "regress-ok:panel-applets".
                if key in ('regress-ok', 'regress-FAIL') and len(parts) >= 3:
                    key = '%s:%s' % (key, parts[2])
                    if parts[1] == 'regress-FAIL':
                        failures.append('regression check %s failed: %s'
                                        % (parts[2], ' '.join(parts[3:]) or 'no detail'))
                counts[key] = counts.get(key, 0) + 1
    else:
        failures.append('the desktop load left no workload.log')
    for action, minimum in sorted(required.items()):
        if action.startswith('growth-limit:'):
            continue
        if '?' in action:
            trigger, action = action.split('?', 1)
            if not counts.get(trigger):
                lines.append('%-14s (not applicable: no %s)' % (action, trigger))
                continue
        got = counts.get(action, 0)
        lines.append('%-14s %4d (need %d) %s' % (action, got, minimum,
                                                  'ok' if got >= minimum else 'TOO FEW'))
        if got < minimum:
            failures.append('desktop load: only %d "%s" (need %d)' % (got, action, minimum))
    for action in sorted(set(counts) - set(required)):
        lines.append('%-14s %4d' % (action, counts[action]))
    return failures, lines


def soak_report(guest_dir, samples, series, names, required):
    """The detailed human report of a soak under load (report.md)."""
    import statistics
    log = []
    path = os.path.join(guest_dir, 'workload.log')
    if os.path.isfile(path):
        with open(path, encoding='utf-8', errors='replace') as handle:
            log = [raw.rstrip('\n') for raw in handle if raw.strip()]
    out = ['# Spaced Linux soak report', '']
    if not log:
        return out + ['The desktop load left no workload.log: the soak ran idle.']

    def lines_of(action):
        return [line for line in log if len(line.split()) > 1 and line.split()[1] == action]

    rounds = lines_of('round-start')
    out += ['## Overview', '',
            '| | |', '|---|---|',
            '| load started | %s |' % (lines_of('load')[0].split()[0] if lines_of('load') else '?'),
            '| last action | %s |' % log[-1].split()[0],
            '| rounds completed | %d |' % len(rounds),
            '| samples | %d over %.1f minutes |' % (len(samples), (samples[-1][0] - samples[0][0]) / 60.0),
            '']

    # Per round: start, length, the system state and the screenshot.
    out += ['## Rounds', '', '| round | start | length | load1 | free MB | swap MB | disk % | processes | screen |',
            '|---|---|---|---|---|---|---|---|---|']
    def clock(line):
        h, m, sec = (int(x) for x in line.split()[0].split(':'))
        return h * 3600 + m * 60 + sec
    systems = {}
    for line in lines_of('system'):
        fields = dict(part.split('=', 1) for part in line.split()[2:] if '=' in part)
        systems[fields.get('round')] = fields
    shots = {line.split()[2].split('-')[-1].split('.')[0]: line.split()[2] for line in lines_of('screenshot')}
    for index, line in enumerate(rounds):
        number = line.split()[2]
        length = (clock(rounds[index + 1]) - clock(line)) % 86400 if index + 1 < len(rounds) else None
        sysf = systems.get(number, {})
        out.append('| %s | %s | %s | %s | %s | %s | %s | %s | %s |' % (
            number, line.split()[0], '%d s' % length if length is not None else 'last',
            sysf.get('load1', '?'), sysf.get('mem_avail_mb', '?'), sysf.get('swap_used_mb', '?'),
            sysf.get('root_used_pct', '?'), sysf.get('procs', '?'),
            '[%s](guest/%s)' % (shots[number], shots[number]) if number in shots else '-'))
    out.append('')

    # Every action, required or not, failures included.
    counts = {}
    for line in log:
        parts = line.split()
        if len(parts) > 1 and not parts[1].startswith('regress-'):
            counts[parts[1]] = counts.get(parts[1], 0) + 1
    out += ['## Actions', '', '| action | count | required | |', '|---|---|---|---|']
    for action in sorted(counts):
        need = required.get(action)
        flag = '' if need is None else ('ok' if counts[action] >= need else '**TOO FEW**')
        if any(word in action for word in ('failed', 'missing', 'bad')):
            flag = '**problem**'
        out.append('| %s | %d | %s | %s |' % (action, counts[action], need if need is not None else '', flag))
    out.append('')

    # Regression checks: passes, failures and the last detail of each.
    checks = {}
    for line in log:
        parts = line.split()
        if len(parts) > 2 and parts[1] in ('regress-ok', 'regress-FAIL'):
            entry = checks.setdefault(parts[2], {'ok': 0, 'fail': 0, 'detail': '', 'fail_detail': ''})
            entry['ok' if parts[1] == 'regress-ok' else 'fail'] += 1
            entry['detail'] = ' '.join(parts[3:])
            if parts[1] == 'regress-FAIL':
                entry['fail_detail'] = ' '.join(parts[3:])
    out += ['## Regression checks (bugs that shipped before)', '',
            '| check | passed | failed | last detail | a failure said |', '|---|---|---|---|---|']
    for name in sorted(checks):
        entry = checks[name]
        out.append('| %s | %d | %s | %s | %s |' % (name, entry['ok'],
                   '**%d**' % entry['fail'] if entry['fail'] else '0',
                   entry['detail'].replace('|', '/'), entry['fail_detail'].replace('|', '/')))
    out.append('')

    # Websites: each URL, how often its page loaded, and the title it showed.
    sites = {}
    for line in lines_of('site-ok') + lines_of('site-bad'):
        rest = line.split(None, 2)[2]
        url, _sep, title = rest.partition(' | ')
        entry = sites.setdefault(url, {'ok': 0, 'bad': 0, 'title': ''})
        entry['ok' if line.split()[1] == 'site-ok' else 'bad'] += 1
        entry['title'] = title or entry['title']
    if sites:
        out += ['## Websites in Brave', '', '| site | loaded | failed | last title |', '|---|---|---|---|']
        for url in sorted(sites):
            entry = sites[url]
            out.append('| %s | %d | %s | %s |' % (url, entry['ok'], '**%d**' % entry['bad'] if entry['bad'] else '0',
                                                   entry['title'].replace('|', '/')))
        out.append('')

    # The real network and the throughput.
    found = lines_of('real-printer-found') + lines_of('real-samba-found') + lines_of('real-network')
    if found:
        out += ['## Real network', ''] + ['- %s' % ' '.join(line.split()[1:]) for line in found] + ['']
    speeds = []
    for line in lines_of('samba-copied'):
        parts = line.split()
        try:
            speeds.append(float(parts[parts.index('MB/s') - 1]))
        except (ValueError, IndexError):
            pass
    out += ['## Throughput and long jobs', '']
    if speeds:
        out.append('- Samba copy (80 MB there and back): min %.1f, median %.1f, max %.1f MB/s over %d rounds'
                   % (min(speeds), statistics.median(speeds), max(speeds), len(speeds)))
    for action in ('timeshift-snapshot', 'timeshift-deleted', 'timeshift-failed', 'update-checked',
                   'update-check-failed', 'chess-game', 'pluma-saved', 'terminal-ran'):
        for line in lines_of(action)[-1:]:
            out.append('- %s: %s' % (action, ' '.join(line.split()[2:]) or 'yes'))
    out.append('')

    # Memory at the end: the largest processes, load processes marked.
    last_rss = {}
    with open(samples[-1][2], encoding='utf-8', errors='replace') as handle:
        for raw in handle:
            parts = raw.split()
            if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit():
                last_rss[parts[0]] = int(parts[1])
    out += ['## Largest processes at the end', '', '| process | pid | RSS MB |', '|---|---|---|']
    for pid, rss in sorted(last_rss.items(), key=lambda item: -item[1])[:20]:
        out.append('| %s | %s | %.1f |' % (names.get(pid, '?'), pid, rss / 1024.0))
    out.append('')

    # What went wrong inside the actions (stderr), last 40 lines.
    errors = os.path.join(guest_dir, 'actions.log')
    if os.path.isfile(errors):
        with open(errors, encoding='utf-8', errors='replace') as handle:
            tail = [raw.rstrip('\n') for raw in handle][-40:]
        if tail:
            out += ['## Errors the actions printed (last 40 lines)', '', '```'] + tail + ['```', '']
    failures_log = os.path.join(guest_dir, 'timeshift-failures.log')
    if os.path.isfile(failures_log):
        with open(failures_log, encoding='utf-8', errors='replace') as handle:
            tail = [raw.rstrip('\n') for raw in handle][-60:]
        out += ['## Timeshift tries that failed (last 60 lines)', '', '```'] + tail + ['```', '']
    out += ['## Full timeline', '', 'guest/workload.log (%d lines); screenshots in guest/screens/.' % len(log)]
    return out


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
    for name, limit in sorted(report_dir.get('growth_limits', {}).items()):
        lines.append('limit for %s under the desktop load: %.0f MB (config/soak-workload.txt)'
                     % (name, limit / 1024.0))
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
        workload = is_workload(names.get(pid, '?'), report_dir.get('workload', []))
        growth_rows.append((pid, names.get(pid, '?') + (' (load)' if workload else ''),
                            slope, recent_slope, peak, pid in alive_at_end))
        limit_kb = report_dir.get('growth_limits', {}).get(names.get(pid, '?'), GROWTH_LIMIT_KB)
        if slope > limit_kb and recent_slope > limit_kb \
                and pid in alive_at_end and not workload:
            failures.append('memory growth: %s (pid %s) gained %.1f MB over '
                            '%s, above the %.0f MB limit'
                            % (names.get(pid, '?'), pid, slope / 1024.0, window,
                               limit_kb / 1024.0))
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


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--guest', required=True)
    parser.add_argument('--budgets', required=True)
    parser.add_argument('--singletons', required=True)
    parser.add_argument('--lifecycle', default='')
    parser.add_argument('--report', required=True)
    parser.add_argument('--out', required=True)
    parser.add_argument('--soak-minutes', default='')
    parser.add_argument('--workload', default='')
    args = parser.parse_args()

    for path in (args.budgets, args.singletons):
        if not os.path.isfile(path):
            sys.exit('missing %s' % path)
    os.makedirs(args.report, exist_ok=True)
    patterns, required = load_workload(args.workload)
    growth_limits = {key.split(':', 1)[1]: value * 1024 for key, value in required.items()
                     if key.startswith('growth-limit:')}
    report_dir = {'budgets': args.budgets, 'lifecycle': args.lifecycle,
                  'report': args.report, 'workload': patterns, 'growth_limits': growth_limits}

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
                  lambda: workload_checks(args.guest, required) if args.workload
                  else ([], [])):
        check_failures, check_lines = check()
        failures.extend(check_failures)
        lines.extend(check_lines)
        lines.append('')

    if len(samples) < 4:
        failures.append('only %d samples were taken; the soak did not run long '
                        'enough to judge anything' % len(samples))
    if not os.path.isfile(os.path.join(args.guest, 'DONE')):
        failures.append('the guest never finished its soak window (no DONE marker)')

    if args.workload:
        _patterns, required_for_report = load_workload(args.workload)
        report = soak_report(args.guest, samples, series, names, required_for_report)
        report_md = '\n'.join(report) + '\n'
        with open(os.path.join(args.report, 'report.md'), 'w', encoding='utf-8') as handle:
            handle.write(report_md)
        lines.append('== soak report (also %s)' % os.path.join(args.report, 'report.md'))
        lines.extend(report)
        lines.append('')

    lines.append('== verdict')
    if failures:
        lines.append('FAIL: %d problem(s)' % len(failures))
        for failure in failures:
            lines.append('  - %s' % failure)
    else:
        lines.append('PASS: no memory growth, no budget overrun, no dead '
                     'service, no duplicate singleton, no kernel oops or OOM')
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