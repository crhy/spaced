#!/usr/bin/env python3
"""Text that goes stale or breaks unnoticed (issues #573, #587, #588, #589)."""
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
problems = []

files = subprocess.run(['git', '-C', str(ROOT), 'ls-files', '-z', '--cached', '--others',
                        '--exclude-standard'], capture_output=True, text=True,
                       check=True).stdout.split('\0')
for name in filter(None, files):
    path = ROOT / name
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 2_000_000:
        continue
    try:
        text = path.read_text(encoding='utf-8')
    except UnicodeDecodeError:
        continue
    for number, line in enumerate(text.splitlines(), 1):
        if re.match(r'(<{7}|\|{7}|>{7})( |$)', line):
            problems.append(f'{name}:{number}: leftover merge marker')
    # Links between the documents. docs/releases and docs/notes are records.
    if name.endswith('.md') and not name.startswith(('docs/releases/', 'docs/notes/')):
        for target in re.findall(r'\]\((?!https?:|mailto:|#)([^)#\s]+)', text):
            if not (path.parent / target).exists() and not (ROOT / target.lstrip('/')).exists():
                problems.append(f'{name}: dead link {target}')

themes = json.loads((ROOT / 'overlays/usr/share/spaced-themes/themes.json').read_text())['themes']
page = (ROOT / 'website/themes.html').read_text(encoding='utf-8')
cards = re.findall(r'<article class="theme-card">.*?<h3>([^<]+)</h3>', page, re.S)
if len(cards) != len(themes):
    problems.append(f'website/themes.html shows {len(cards)} themes, themes.json has {len(themes)}')
for image in re.findall(r'src="(/assets/[^"]+)"', page):
    if not (ROOT / 'website' / image.lstrip('/').split('?')[0]).exists():
        problems.append(f'website/themes.html: missing picture {image}')
home = (ROOT / 'website/index.html').read_text(encoding='utf-8')
titles = ''.join(re.findall(r'<title>.*?</title>|property="og:title"[^>]*', home))
for where, text in (('website/index.html title', titles), ('website/themes.html', page),
                    ('website/help.html', (ROOT / 'website/help.html').read_text(encoding='utf-8'))):
    for version in re.findall(r'\b(?:[1-9]|1[0-2])\.2[0-9]\.[0-9]+\b', text):
        problems.append(f'{where} names version {version}; it goes stale with the next release')
for program in (ROOT / 'overlays/usr/lib/spaced-linux').glob('spaced-*-manager.py'):
    for match in re.findall(r"""['"][^'"#]*Spaced \d+\.\d+[^'"]*""", program.read_text(encoding='utf-8')):
        problems.append(f'{program.name}: visible text names a version: {match[:60]}')

print('\n'.join(problems))
sys.exit(bool(problems))
