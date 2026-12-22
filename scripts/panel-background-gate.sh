#!/bin/bash
# Issue #387 gate: with the panel background set to a picture or a colour,
# the Menu, clock/date, volume, window-list and notification-area applets
# must show that same background on a real mate-panel - for every theme the
# distribution ships. Before this gate existed the applets were only covered
# by unit tests, and the reporter still saw grey slabs on 12.26.2.
#
# Fast mode (default, run from scripts/check.sh): Spaced-Dark (the reported
# theme) and Spaced-Win11-Dark (the most divergent panel rules) x image and
# colour-alpha-0. PANEL_GATE_FULL=1 (release gate): every shipped Spaced
# theme x image / colour-alpha-0 / colour-alpha-128.
#
# Every run is hermetic: a private HOME/XDG tree, a private dbus session and
# a private Xvfb display allocated with -displayfd, all removed by the EXIT
# trap. The scratch environment MUST be exported before dbus-run-session:
# the dconf service is dbus-activated and inherits dbus-daemon's environment,
# so exporting inside the session is too late and leaks into the real dconf.
# In particular XDG_DATA_HOME is pointed at an empty scratch directory: GTK
# searches $XDG_DATA_HOME/themes before $XDG_DATA_DIRS, so a caller whose
# XDG_DATA_HOME holds a copy of the themes (dev shells do) would otherwise
# shadow the repository overlay under test.
set -euo pipefail

ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
cd "$ROOT"

FAST_THEMES=(Spaced-Dark Spaced-Win11-Dark)
FAST_MODES=(image color0)
FULL_MODES=(image color0 color128)

if [[ "${PANEL_GATE_FULL:-0}" == "1" ]]; then
    mapfile -t THEMES < <(find overlays/usr/share/themes -maxdepth 1 -name 'Spaced-*' \
        -type d -printf '%f\n' | sort)
    MODES=("${FULL_MODES[@]}")
    echo "panel-background-gate: FULL matrix (${#THEMES[@]} themes x ${#MODES[@]} modes)"
else
    THEMES=("${FAST_THEMES[@]}")
    MODES=("${FAST_MODES[@]}")
    echo "panel-background-gate: fast mode (${#THEMES[@]} themes x ${#MODES[@]} modes; PANEL_GATE_FULL=1 for the full matrix)"
fi

if [[ ! -d overlays/usr/share/themes/Spaced-Dark/gtk-3.0 ]]; then
    echo "overlays/usr/share/themes is missing; run from the repository root." >&2
    exit 1
fi
# A build host without MATE (the CI runner) has no panel to test. The release
# gate runs the full matrix, and there a missing panel is a failure.
if ! command -v mate-panel >/dev/null 2>&1; then
    echo "SKIP: panel-background-gate needs mate-panel." >&2
    [[ "${PANEL_GATE_FULL:-0}" != "1" ]]
    exit
fi
for tool in Xvfb xdpyinfo dbus-run-session xwininfo python3; do
    command -v "$tool" >/dev/null 2>&1 || { echo "$tool is missing (apt install xvfb dbus-x11 x11-utils)." >&2; exit 1; }
done
python3 -c 'import PIL' >/dev/null 2>&1 || { echo "python3-pil is missing (apt install python3-pil)." >&2; exit 1; }

SCRATCH=$(mktemp -d "${TMPDIR:-/tmp}/spaced-panel-gate.XXXXXX")
chmod 700 "$SCRATCH"
if mkdir -p "$ROOT/build/s1228v/panel-gate" 2>/dev/null; then
    EVID="$ROOT/build/s1228v/panel-gate"
else
    EVID="$SCRATCH/evidence"
    mkdir -p "$EVID"
fi
TABLE="$SCRATCH/table.txt"
: >"$TABLE"

XVFB_PIDS=()
cleanup() {
    local pid
    for pid in "${XVFB_PIDS[@]:-}"; do
        kill "$pid" 2>/dev/null || true
    done
    if [[ -f "$SCRATCH/panel.pid" ]]; then
        kill "$(cat "$SCRATCH/panel.pid")" 2>/dev/null || true
    fi
    rm -rf "$SCRATCH"
}
trap cleanup EXIT

# The test picture: 1920x48 semi-transparent blue gradient with a highlight
# band (alpha 153 ~ 0.6), generated here so the gate never needs a download.
# The measurement below reads this exact file, so the expectation stays in
# sync with what the panel is asked to paint.
TEST_IMAGE="$SCRATCH/panel-test.png"
python3 - "$TEST_IMAGE" <<'PY'
import sys
from PIL import Image

path = sys.argv[1]
w, h = 1920, 48
img = Image.new("RGBA", (w, h))
px = img.load()
for x in range(w):
    t = x / (w - 1)
    for y in range(h):
        band = 1.0 - abs(y - h / 2) / (h / 2)  # 0 at the edges, 1 in the middle
        r = min(255, int(18 + 40 * t + 30 * band))
        g = min(255, int(60 + 80 * t + 60 * band))
        b = min(255, int(140 + 90 * t + 70 * band))
        px[x, y] = (r, g, b, 153)
img.save(path)
PY

measure() {
    # measure <run dir> <mode>: prints one PASS/FAIL line per applet rect and
    # appends the same rows to the table. Exits non-zero when a rect fails.
    local run_dir=$1 mode=$2
    python3 - "$run_dir" "$mode" "$TEST_IMAGE" <<'PY'
import re
import sys
from collections import Counter
from pathlib import Path

from PIL import Image

run_dir = Path(sys.argv[1])
mode = sys.argv[2]
ipx = Image.open(sys.argv[3]).convert("RGBA").load()
png = next(run_dir.glob("panel-*.png"))
px = Image.open(png).convert("RGB").load()
wtree = (run_dir / "wtree.txt").read_text()

APPLET_NAMES = ("brisk-menu", "clock-applet", "mate-volume-control-applet",
                "wnck-applet", "notification-area-applet")

def expected(x, y):
    # The panel stretches the 1920x48 picture over its 1920x30 surface and
    # composites it over the (black, non-composited) screen with the image's
    # own alpha; the applet plug must show the same picture at the same spot.
    iy = min(47, round(y * 48 / 30))
    r, g, b, a = ipx[min(1919, x), iy]
    return (round(r * a / 255), round(g * a / 255), round(b * a / 255))

rects = {}
for line in wtree.splitlines():
    m = re.search(r'"([a-z-]+)":.*?\)  (\d+)x(\d+)\+(\d+)\+(\d+)\s+\+(-?\d+)\+(-?\d+)',
                  line)
    if not m:
        continue
    name, w, h = m.group(1), int(m.group(2)), int(m.group(3))
    ax, ay = int(m.group(6)), int(m.group(7))
    if ay < 1050 or name not in APPLET_NAMES or (name, ax) in rects:
        continue
    rects[(name, ax)] = (w, h, ax, ay)

if not any(name == "brisk-menu" for name, _ in rects):
    sys.exit(f"panel did not come up: no brisk-menu plug in {run_dir / 'wtree.txt'}")

failures = 0
# Bare-panel reference for colour modes: a strip far from every applet.
strip = Counter(px[x, y] for x in range(400, 1500, 4) for y in range(1055, 1076, 2))
ref = strip.most_common(1)[0][0]

if mode == "image":
    # Harness self-check: the expectation model must reproduce what the panel
    # itself paints on bare ground, otherwise the picture comparison below is
    # meaningless (wrong composite model, wrong screenshot, wrong display).
    worst = 0
    for x in range(200, 1700, 150):
        for y in (5, 15, 25):
            got = px[x, 1050 + y]
            want = expected(x, y)
            worst = max(worst, max(abs(got[i] - want[i]) for i in range(3)))
    if worst > 12:
        sys.exit(f"harness model mismatch: bare panel differs from the "
                 f"expected picture by up to {worst} per channel")

for (name, ax), (w, h, ax, ay) in sorted(rects.items()):
    # mate-panel's plug windows may overlap: the 1px notification-area plug
    # sometimes lands inside the volume applet's window. Those pixels belong
    # to the covering applet and are measured with it, so exclude them here.
    others = [rect for key, rect in rects.items() if key != (name, ax)]

    def covered(x, y):
        return any(ox <= ax + x < ox + ow and oy <= ay + y < oy + oh
                   for ow, oh, ox, oy in others)

    if mode == "image":
        matched = total = 0
        for y in range(h):
            for x in range(w):
                if covered(x, y):
                    continue
                total += 1
                got = px[ax + x, ay + y]
                want = expected(ax + x, y)
                if all(abs(got[i] - want[i]) <= 12 for i in range(3)):
                    matched += 1
        if total == 0:
            print(f"  SKIP {name} {w}x{h}+{ax}+{ay}: covered by a neighbour")
            continue
        frac = matched / total
        ok = frac >= 0.45
        detail = f"picture match {matched}/{total} ({frac:.0%})"
    else:
        got = Counter(px[ax + x, ay + y]
                      for y in range(h) for x in range(w) if not covered(x, y))
        if not got:
            print(f"  SKIP {name} {w}x{h}+{ax}+{ay}: covered by a neighbour")
            continue
        dom, n = got.most_common(1)[0]
        total = sum(got.values())
        frac = n / total
        delta = max(abs(dom[i] - ref[i]) for i in range(3))
        # A 1px plug is mostly edge pixels of its neighbours, so the coverage
        # bar is lower there; the dominant colour is the signal that counts.
        bar = 0.2 if w < 8 else 0.4
        ok = delta <= 12 and frac >= bar
        detail = f"dominant {dom} vs panel {ref} (delta {delta}, coverage {frac:.0%})"
    verdict = "PASS" if ok else "FAIL"
    failures += 0 if ok else 1
    print(f"  {verdict} {name} {w}x{h}+{ax}+{ay}: {detail}")
    sys.stdout.flush()

sys.exit(1 if failures else 0)
PY
}

run_case() {
    local theme=$1 mode=$2
    local run_dir="$EVID/$theme-$mode"
    local scratch_home="$SCRATCH/home" scratch_xdg="$SCRATCH/xdg"
    rm -rf "$scratch_home" "$scratch_xdg"
    mkdir -p "$scratch_home" "$scratch_xdg/config" "$scratch_xdg/cache" \
             "$scratch_xdg/run" "$scratch_xdg/data" "$run_dir"
    chmod 700 "$scratch_xdg/run"

    # Allocate a free display without racing anybody else's X server.
    local fd_file="$SCRATCH/displayfd"
    : >"$fd_file"
    Xvfb -displayfd 9 -screen 0 1920x1080x24 -nolisten tcp \
        >"$run_dir/xvfb.log" 2>&1 9>"$fd_file" &
    local xvfb_pid=$!
    XVFB_PIDS+=("$xvfb_pid")
    local display_num=""
    for _ in $(seq 1 100); do
        if [[ -s "$fd_file" ]]; then
            display_num=$(<"$fd_file")
            break
        fi
        sleep 0.1
    done
    if [[ -z "$display_num" ]]; then
        echo "  FAIL $theme/$mode: Xvfb did not allocate a display" | tee -a "$TABLE"
        return 1
    fi

    export HOME="$scratch_home"
    export XDG_CONFIG_HOME="$scratch_xdg/config"
    export XDG_CACHE_HOME="$scratch_xdg/cache"
    export XDG_RUNTIME_DIR="$scratch_xdg/run"
    export XDG_DATA_HOME="$scratch_xdg/data"
    # The volume applet would leave a sound server running after the gate.
    export PULSE_CLIENTCONFIG="$scratch_home/pulse-client.conf"
    echo "autospawn = no" > "$PULSE_CLIENTCONFIG"
    export XDG_DATA_DIRS="$ROOT/overlays/usr/share:/usr/local/share:/usr/share"
    export DISPLAY=":$display_num"
    export GTK_THEME="$theme"
    export GSETTINGS_BACKEND=dconf
    export PANEL_TEST_IMAGE="$TEST_IMAGE"
    export PANEL_MODE="$mode"
    export PANEL_RUN_DIR="$run_dir"

    local session_rc=0
    timeout 90 dbus-run-session -- bash -eu -s <<'INNER' || session_rc=$?
python3 - <<'PY'
import os, subprocess, time

mode = os.environ["PANEL_MODE"]

def dconf(*args):
    subprocess.run(["dconf"] + list(args), check=True)

# Same layout key the installed system gets (docs/dev/matepanel.md).
dconf("write", "/org/mate/panel/general/default-layout", "'spaced-linux'")
time.sleep(0.5)
base = "/org/mate/panel/toplevels/bottom/background"
if mode == "image":
    dconf("write", base + "/type", "'image'")
    dconf("write", base + "/image", repr(os.environ["PANEL_TEST_IMAGE"]))
    dconf("write", base + "/stretch", "true")
elif mode == "color0":
    dconf("write", base + "/type", "'color'")
    dconf("write", base + "/color", "'#000000'")
    dconf("write", base + "/opacity", "0")
elif mode == "color128":
    dconf("write", base + "/type", "'color'")
    dconf("write", base + "/color", "'#808080'")
    dconf("write", base + "/opacity", "32768")
else:
    raise SystemExit(f"bad mode {mode}")
PY

mate-panel >"$PANEL_RUN_DIR/panel.log" 2>&1 &
panel_pid=$!
echo "$panel_pid" >"$SCRATCH_PID_FILE"
sleep 12

if command -v import >/dev/null 2>&1; then
    import -window root "$PANEL_RUN_DIR/panel-$GTK_THEME-$PANEL_MODE.png" \
        2>"$PANEL_RUN_DIR/import.log" || true
fi
if ! ls "$PANEL_RUN_DIR"/panel-*.png >/dev/null 2>&1 && command -v xwd >/dev/null 2>&1; then
    xwd -root -out "$PANEL_RUN_DIR/panel-$GTK_THEME-$PANEL_MODE.xwd" \
        2>"$PANEL_RUN_DIR/xwd.log" || true
    if command -v convert >/dev/null 2>&1; then
        convert "$PANEL_RUN_DIR/panel-$GTK_THEME-$PANEL_MODE.xwd" \
            "$PANEL_RUN_DIR/panel-$GTK_THEME-$PANEL_MODE.png" 2>/dev/null || true
    fi
fi
xwininfo -tree -root >"$PANEL_RUN_DIR/wtree.txt" 2>&1

kill "$panel_pid" 2>/dev/null || true
wait "$panel_pid" 2>/dev/null || true
INNER
    local rc=$session_rc
    rm -f "$SCRATCH_PID_FILE"
    kill "$xvfb_pid" 2>/dev/null || true
    wait "$xvfb_pid" 2>/dev/null || true

    if [[ $rc -ne 0 ]]; then
        echo "  FAIL $theme/$mode: panel session exited with $rc" | tee -a "$TABLE"
        return 1
    fi
    if ! ls "$run_dir"/panel-*.png >/dev/null 2>&1; then
        echo "  FAIL $theme/$mode: no screenshot captured" | tee -a "$TABLE"
        return 1
    fi

    local measured
    if measured=$(measure "$run_dir" "$mode" 2>&1); then
        printf '%s/%s: PASS\n' "$theme" "$mode" >>"$TABLE"
        printf '%s\n' "$measured"
        return 0
    else
        printf '%s/%s: FAIL\n' "$theme" "$mode" >>"$TABLE"
        printf '%s\n' "$measured"
        return 1
    fi
}

export SCRATCH_PID_FILE="$SCRATCH/panel.pid"

failures=0
for theme in "${THEMES[@]}"; do
    for mode in "${MODES[@]}"; do
        echo "== $theme / $mode"
        if ! run_case "$theme" "$mode"; then
            failures=$((failures + 1))
        fi
    done
done

cp "$TABLE" "$EVID/table.txt"
echo
echo "panel-background-gate summary (table kept at $EVID/table.txt):"
cat "$TABLE"
if [[ $failures -gt 0 ]]; then
    echo "panel-background-gate: $failures theme/mode combination(s) failed" >&2
    exit 1
fi
echo "panel-background-gate: all combinations passed"