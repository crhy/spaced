#!/usr/bin/env python3
"""The release announcement's comparison chart: the new release against the
previous one, from installed-bench.sh's summary.txt (medians of the paired runs).

Usage: release-compare-chart.py SUMMARY NEW OLD OUT_PREFIX
Writes OUT_PREFIX-light.svg and OUT_PREFIX-dark.svg (render PNGs with
rsvg-convert). Colours: the data-viz reference palette's slots 1 and 2 (blue,
orange), checked for colour-blind separation and contrast on both GitHub
surfaces; every bar also carries its release name and value as text.
"""
import re
import sys
from xml.sax.saxutils import escape

summary, new, old, prefix = sys.argv[1:5]

med = {}
starts = {}
label = None
for line in open(summary):
    m = re.match(r'== (\S+)', line)
    if m:
        label = m.group(1)
        continue
    m = re.match(r'\s+(\w+)\s+n=\s*(\d+)\s+median=([\d.]+)', line)
    if m and label:
        med[(label, m.group(1))] = float(m.group(3))
        starts[label] = int(m.group(2))

# (key, title, unit, decimals): every one is lower-is-better.
METRICS = [
    ('ready_s', 'Desktop ready after the VM starts', ' s', 1),
    ('used_mib', 'Memory in use at idle', ' MiB', 0),
    ('pids', 'Processes running', '', 0),
    ('ctxt_s', 'Background activity (context switches/s)', '', 0),
    ('terminal_s', 'A terminal opens in', ' s', 2),
]

THEMES = {
    'light': dict(bg='#ffffff', panel='#f6f8fa', line='#d8dee4', text='#1f2328', muted='#59636e',
                  new='#2a78d6', old='#eb6834', track='#eaeef2'),
    'dark': dict(bg='#0d1117', panel='#151b23', line='#30363d', text='#f0f6fc', muted='#9198a1',
                 new='#3987e5', old='#d95926', track='#212830'),
}

W, PAD = 1200, 48
ROW_H, BAR_H, GAP = 118, 26, 6
LABEL_W, VALUE_W = 92, 128
TOP = 150
H = TOP + ROW_H * len(METRICS) + 40


def fmt(v, d):
    s = f'{v:,.{d}f}'
    return s


def svg(t):
    c = THEMES[t]
    o = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" '
         f'font-family="DejaVu Sans, Inter, Helvetica, Arial, sans-serif">',
         f'<rect width="{W}" height="{H}" rx="18" fill="{c["bg"]}"/>',
         f'<text x="{PAD}" y="66" font-size="34" font-weight="700" fill="{c["text"]}">'
         f'Spaced {escape(new)} against {escape(old)}</text>',
         f'<text x="{PAD}" y="100" font-size="18" fill="{c["muted"]}">'
         f'Installed on the same computer, median of {min(starts[new], starts[old])} starts each. Shorter bars are better.</text>']
    # Legend (two series: always present, and every bar is labelled too).
    lx = W - PAD - 300
    for i, (name, col) in enumerate(((new, c['new']), (old, c['old']))):
        x = lx + i * 150
        o.append(f'<rect x="{x}" y="52" width="18" height="18" rx="4" fill="{col}"/>')
        o.append(f'<text x="{x + 26}" y="67" font-size="17" fill="{c["text"]}">Spaced {escape(name)}</text>')
    bar_x = PAD + LABEL_W
    bar_max = W - PAD - VALUE_W - bar_x - 220
    for r, (key, title, unit, d) in enumerate(METRICS):
        a, b = med[(new, key)], med[(old, key)]
        y = TOP + r * ROW_H
        o.append(f'<line x1="{PAD}" x2="{W - PAD}" y1="{y - 18}" y2="{y - 18}" stroke="{c["line"]}"/>')
        o.append(f'<text x="{PAD}" y="{y + 10}" font-size="20" font-weight="600" fill="{c["text"]}">{escape(title)}</text>')
        top = max(a, b)
        for i, (name, v, col) in enumerate(((new, a, c['new']), (old, b, c['old']))):
            by = y + 26 + i * (BAR_H + GAP)
            w = max(8, bar_max * v / top)
            o.append(f'<text x="{PAD}" y="{by + 19}" font-size="16" fill="{c["muted"]}">{escape(name)}</text>')
            o.append(f'<rect x="{bar_x}" y="{by}" width="{bar_max}" height="{BAR_H}" rx="4" fill="{c["track"]}"/>')
            o.append(f'<rect x="{bar_x}" y="{by}" width="{w:.1f}" height="{BAR_H}" rx="4" fill="{col}"/>')
            o.append(f'<text x="{bar_x + w + 10:.1f}" y="{by + 19}" font-size="17" font-weight="600" '
                     f'fill="{c["text"]}">{fmt(v, d)}{unit}</text>')
        # The headline per row: how much better the new release is.
        if a < b:
            head = {
                'ready_s': f'{b - a:.1f} s sooner',
                'used_mib': f'{b - a:,.0f} MiB less',
                'pids': f'{b - a:.0f} fewer',
                'ctxt_s': f'{b / a:.1f}× quieter',
                'terminal_s': f'{(1 - a / b) * 100:.0f}% faster',
            }[key]
            o.append(f'<text x="{W - PAD}" y="{y + 62}" text-anchor="end" font-size="26" font-weight="700" '
                     f'fill="{c["text"]}">{escape(head)}</text>')
    o.append(f'<text x="{PAD}" y="{H - 30}" font-size="14" fill="{c["muted"]}">QEMU/KVM, 4 vCPUs, 8 GiB; '
             f'scripts/vm/bench/installed-bench.sh; raw runs in docs/releases/{escape(new)}/bench/</text>')
    o.append('</svg>')
    return '\n'.join(o)


for t in THEMES:
    open(f'{prefix}-{t}.svg', 'w').write(svg(t))
