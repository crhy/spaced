#!/usr/bin/env python3
"""#424 / task r1262d: fail a release when a singleton daemon runs twice.

Reads one guest ``ps -eo pid=,ppid=,user=,comm=,args=`` snapshot and the
singleton list (config/singleton-processes.txt) and reports every singleton
that runs more than once, naming the process, each PID and its parent chain.
Names outside the singleton list that repeat and are not on the allow list
are reported but never fail, so new duplicates get noticed.

Exit 0 = clean, 1 = a singleton ran more than once, 2 = bad input or data.
"""
import argparse
import fnmatch
import re
import sys

SINGLETON_RULES = ('comm', 'args', 'argsU', 'main')
ALL_RULES = SINGLETON_RULES + ('allow',)


def load_list(path):
    singletons = []
    allow = []
    with open(path, encoding='utf-8') as handle:
        for lineno, raw in enumerate(handle, 1):
            line = raw.rstrip('\n')
            if not line.strip() or line.lstrip().startswith('#'):
                continue
            fields = line.split('\t', 3)
            if len(fields) != 4:
                sys.exit('%s:%d: expected NAME<TAB>RULE<TAB>PATTERN<TAB>COMMENT'
                         % (path, lineno))
            name, rule, pattern, _comment = fields
            if rule not in ALL_RULES:
                sys.exit('%s:%d: unknown rule %r' % (path, lineno, rule))
            if rule == 'allow':
                allow.append((name, pattern))
            else:
                singletons.append({'name': name, 'rule': rule, 'pattern': pattern})
    if not singletons:
        sys.exit('%s: no singleton entries' % path)
    return singletons, allow


def load_ps(path):
    procs = []
    with open(path, encoding='utf-8', errors='replace') as handle:
        for raw in handle:
            parts = raw.rstrip('\n').split(None, 4)
            if len(parts) < 4 or not parts[0].isdigit():
                continue
            pid, ppid, user, comm = parts[:4]
            args = parts[4] if len(parts) > 4 else ''
            procs.append({'pid': pid, 'ppid': ppid, 'user': user,
                          'comm': comm, 'args': args})
    if not procs:
        sys.exit('%s: no processes in the snapshot' % path)
    return procs


def matches(entry, proc):
    if entry['rule'] in ('comm', 'main'):
        if proc['comm'] != entry['pattern']:
            return False
        return entry['rule'] == 'comm' or proc['ppid'] == '1'
    return re.search(entry['pattern'], proc['args']) is not None


def parent_chain(proc, by_pid, limit=8):
    chain = '%s [%s]' % (proc['pid'], proc['comm'])
    seen = {proc['pid']}
    cur = proc
    for _ in range(limit):
        if cur['ppid'] == '1':
            chain += ' <- 1 [init]'
            return chain
        parent = by_pid.get(cur['ppid'])
        if parent is None or parent['pid'] in seen:
            return chain
        chain += ' <- %s [%s]' % (parent['pid'], parent['comm'])
        seen.add(parent['pid'])
        cur = parent
    return chain


def shorten(text, width=140):
    return text if len(text) <= width else text[:width - 1] + '…'


def find_failures(singletons, procs):
    by_pid = {p['pid']: p for p in procs}
    failures = []
    for entry in singletons:
        matched = [p for p in procs if matches(entry, p)]
        if entry['rule'] == 'argsU':
            byuser = {}
            for proc in matched:
                byuser.setdefault(proc['user'], []).append(proc)
            for user in sorted(byuser):
                group = byuser[user]
                if len(group) > 1:
                    failures.append((entry, user, group))
        elif len(matched) > 1:
            failures.append((entry, None, matched))
    return failures, by_pid


def print_failures(failures, by_pid):
    for entry, user, group in failures:
        scope = (' for user %r (one allowed per session)' % user
                 if user is not None else '')
        print("FAIL: singleton %r (rule %s: %s) runs %d times%s:"
              % (entry['name'], entry['rule'], entry['pattern'],
                 len(group), scope))
        for proc in group:
            print('  pid %s: %s' % (proc['pid'], shorten(proc['args'])))
            print('    chain: %s' % parent_chain(proc, by_pid))


def find_other_repeats(procs, allow):
    bycomm = {}
    for proc in procs:
        bycomm.setdefault(proc['comm'], []).append(proc)
    repeats = []
    for comm in sorted(bycomm):
        group = bycomm[comm]
        if len(group) < 2:
            continue
        if any(fnmatch.fnmatch(comm, pattern) for _name, pattern in allow):
            continue
        repeats.append((comm, group))
    return repeats


def print_repeats(repeats):
    for comm, group in repeats:
        pids = ', '.join(proc['pid'] for proc in group)
        print('OTHER-DUP: %r runs %d times (pids: %s) - repeated name '
              'not on the allow list' % (comm, len(group), pids))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--ps', required=True,
                        help='a guest "ps -eo pid=,ppid=,user=,comm=,args=" snapshot')
    parser.add_argument('--singletons', required=True,
                        help='the singleton list data file')
    args = parser.parse_args(argv)
    singletons, allow = load_list(args.singletons)
    procs = load_ps(args.ps)
    failures, by_pid = find_failures(singletons, procs)
    if failures:
        print_failures(failures, by_pid)
    repeats = find_other_repeats(procs, allow)
    print_repeats(repeats)
    print('CHECK: %d singleton rules over %d processes: %d singleton '
          'duplicates; %d other repeated names reported'
          % (len(singletons), len(procs), len(failures), len(repeats)))
    return 1 if failures else 0


if __name__ == '__main__':
    sys.exit(main())