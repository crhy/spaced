# open-summary.py STRACE: count the files a Compiz start opened, by kind, and list the repeats.
import re, sys, collections
ok = collections.Counter(); fail = collections.Counter(); first = last = None
for line in open(sys.argv[1]):
    m = re.search(r'(\d\d:\d\d:\d\d\.\d+) openat\(\S+, "([^"]+)".*\) = (-?\d+)', line)
    if not m: continue
    t, path, rc = m.groups(); first = first or t; last = t
    (fail if rc.startswith('-') else ok)[path] += 1
def kind(p):
    if p.endswith('.xml'): return 'metadata xml'
    if p.endswith('.pb'): return 'ccp cache (.pb)'
    if '/icons/' in p or 'cursor' in p.lower(): return 'icons/cursors'
    if p.endswith('.so') or '.so.' in p: return 'shared libs'
    if 'compizconfig' in p or p.endswith('.ini') or p.endswith('/config'): return 'ccp config'
    return 'other'
for name, c in (('opened', ok), ('failed', fail)):
    agg = collections.Counter()
    for p, n in c.items(): agg[kind(p)] += n
    print(f'{name}: {sum(c.values())}', dict(agg.most_common()))
x = [n for p, n in ok.items() if p.endswith('.xml')]
print(f'xml: {len(x)} files, {sum(x)} opens')
for p, n in ok.most_common(6): print(f'  {n:3d} {p}')
for p, n in fail.most_common(5): print(f'  {n:3d} (failed) {p}')
print('first open', first, 'last open', last)
