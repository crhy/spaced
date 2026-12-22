#!/bin/bash
# Walk every website page for dead links, dead anchors and missing assets
# (docs/dev/ROADMAP.md a10-09). tests/test_website_assets.py budgets the built
# dist/ tree for three published pages; this checks the source pages directly,
# including the two draft pages, in-page anchors and cross-page anchors.
set -euo pipefail
ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
python3 - "$ROOT/website" <<'PY'
import re
import sys
from pathlib import Path

site = Path(sys.argv[1])
EXTERNAL = ("http://", "https://", "//", "data:", "mailto:", "bitcoin:",
            "tel:", "javascript:")

anchors = {}
for page in sorted(site.glob("*.html")):
    text = page.read_text(encoding="utf-8")
    anchors[page.name] = set(re.findall(r'\bid="([^"]+)"', text)) | \
        set(re.findall(r'\bname="([^"]+)"', text))

refs = []
for page in sorted(site.glob("*.html")):
    text = page.read_text(encoding="utf-8")
    for attr in ("href", "src", "data-image"):
        for match in re.finditer(rf'\b{attr}="([^"]*)"', text):
            refs.append((page.name, match.group(1)))
css = (site / "styles.css").read_text(encoding="utf-8")
for match in re.finditer(r"""\burl\(\s*['"]?([^'")]+)""", css):
    refs.append(("styles.css", match.group(1)))

problems = []
for source, value in refs:
    part = value.strip()
    if not part or part.lower().startswith(EXTERNAL):
        continue
    path, _, fragment = part.partition("#")
    path = path.split("?")[0].strip()
    fragment = fragment.split("?")[0].strip()
    if path == "/":
        # The site root is index.html; its fragments belong to that page.
        if fragment and fragment not in anchors.get("index.html", ()):
            problems.append(f"{source}: {value} refers to #{fragment}, "
                            f"which is not an anchor in index.html")
        continue
    if not path:
        if fragment and fragment not in anchors.get(source, ()):
            problems.append(f"{source}: {value} refers to #{fragment}, "
                            f"which is not an anchor in {source}")
        continue
    target = site / path.lstrip("/")
    if not target.is_file():
        problems.append(f"{source}: {value} refers to missing file {path}")
    elif fragment and target.suffix == ".html" \
            and fragment not in anchors.get(target.name, ()):
        problems.append(f"{source}: {value} refers to #{fragment}, "
                        f"which is not an anchor in {target.name}")

if problems:
    for problem in problems:
        print(problem, file=sys.stderr)
    sys.exit(1)
PY