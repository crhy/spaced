#!/bin/bash
# Task rel3 gate (repaired by rel3b): every Spaced GUI app (config/gui-apps.txt)
# must fit a MATE-like desktop at 1366x768@1, 1920x1080@1 and 3840x2160@2: real
# Compiz with gtk-window-decorator and a 30 px bottom mate-panel strut, per app
# per size. Asserted: the main window inside the monitor workarea (issue #494),
# the server-side frame inside the workarea too, primary action buttons inside
# the window and visible (issues #493/#478), each app's always-visible labels
# (config/gui-apps.txt field 5) existing, mapped, inside the window and not in a
# scrolled area, and the titlebar button size within 0.75-1.5x of the expected
# scale (the base is the size measured on the first 1366x768@1 run, times the
# screen scale). A missing or full-screen _NET_WORKAREA, a missing bottom panel
# and a headerbar app without titlebar button height are failures, not skips.
# A screenshot per app per size lands in build/screen-fit/ for review.
#
# GTK apps are built in-process by scripts/tests/screen-fit-probe.py (same
# construction as their __main__), which reports button allocations through
# GTK introspection. Zenity apps run as real subprocesses with stub commands on
# PATH where the real ones would start a service (install-spaced-linux's "already
# running" dialog needs a stub pgrep; spaced-window-manager's notice needs a stub
# glxinfo; spaced-print-stall needs a stub cups module). For zenity dialogs the
# gate checks window in workarea, minimum size and the screenshot bottom row,
# and says button positions are not checked.
set -uo pipefail

ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
cd "$ROOT" || exit 1

APPS="$ROOT/config/gui-apps.txt"
EVID="$ROOT/build/screen-fit"
mkdir -p "$EVID"

for tool in Xvfb xdotool xwininfo xprop import python3 compiz gtk-window-decorator \
            mate-panel dbus-run-session dconf gsettings; do
    command -v "$tool" >/dev/null 2>&1 || {
        echo "$tool is missing (apt install xvfb x11-utils xdotool compiz gtk-window-decorator mate-panel dbus-x11 dconf-tools)." >&2
        exit 1
    }
done

# measure <run dir> <id> <kind> <W> <H> <SCALE> <labels>: asserts on the
# collected geometry, prints one line per check, exits non-zero when any fails.
# labels is the config's field 5 (';' separated). The titlebar base is the size
# measured on the first (1366x768@1) run; later sizes must scale it within
# 0.75-1.5x (#493/#478).
measure() {
    local run_dir=$1 id=$2 kind=$3 W=$4 H=$5 SCALE=$6 labels=$7
    local base_file="$EVID/$id-tb-base.txt"
    python3 - "$run_dir" "$id" "$kind" "$W" "$H" "$SCALE" "$base_file" "$labels" <<'PY'
import json
import re
import sys
from pathlib import Path

run = Path(sys.argv[1])
id_, kind = sys.argv[2], sys.argv[3]
W, H, scale = int(sys.argv[4]), int(sys.argv[5]), int(sys.argv[6])
base_file = Path(sys.argv[7])
labels = [x for x in sys.argv[8].split(';') if x] if len(sys.argv) > 8 else []

def parse_geo(text):
    x = re.search(r'Absolute upper-left X:\s+(-?\d+)', text)
    y = re.search(r'Absolute upper-left Y:\s+(-?\d+)', text)
    w = re.search(r'^\s*Width:\s+(\d+)', text, re.M)
    h = re.search(r'^\s*Height:\s+(\d+)', text, re.M)
    if not (x and y and w and h):
        return None
    return int(x.group(1)), int(y.group(1)), int(w.group(1)), int(h.group(1))

failures = []
def check(ok, msg):
    print(('  PASS ' if ok else '  FAIL ') + msg)
    if not ok:
        failures.append(msg)

geo = parse_geo((run / 'geo.txt').read_text())
if geo is None:
    sys.exit('no client geometry in geo.txt')
cx, cy, cw, ch = geo

# The workarea must be measured, not assumed: a missing property or one equal
# to the full screen means the panel strut was never registered.
wa = (run / 'workarea.txt').read_text()
m = re.search(r'=\s*(-?\d+),\s*(-?\d+),\s*(\d+),\s*(\d+)', wa)
if not m:
    check(False, '_NET_WORKAREA is missing from xprop -root output')
    workarea = (0, 0, W, H)
else:
    workarea = (int(m.group(1)), int(m.group(2)), int(m.group(3)), int(m.group(4)))
    if workarea[2] >= W and workarea[3] >= H:
        check(False, f'_NET_WORKAREA {workarea[2]}x{workarea[3]} equals the full screen')

# The panel strut: mate-panel's bottom window. Its top edge is the usable
# bottom of the workarea even when the WM does not shrink _NET_WORKAREA.
# No bottom panel in the tree is a failure: the session never came up.
panel_y = None
for line in (run / 'tree.txt').read_text().splitlines():
    # By its size, not its title: that is "bottom" or "Bottom Panel".
    if '("mate-panel"' in line:
        pm = re.search(r'(\d+)x(\d+)\+(-?\d+)\+(-?\d+)', line)
        if pm and int(pm.group(1)) == W and int(pm.group(4)) > H // 2:
            panel_y = int(pm.group(4))
check(panel_y is not None, 'bottom mate-panel panel found in the window tree')
workarea_h = workarea[3]
if panel_y is not None:
    workarea_h = min(workarea_h, panel_y)

check(cx >= workarea[0] and cy >= workarea[1]
      and cx + cw <= workarea[0] + workarea[2]
      and cy + ch <= workarea[1] + workarea_h,
      f'window {cw}x{ch}+{cx}+{cy} inside workarea '
      f'{workarea[2]}x{workarea_h} (panel strut y={panel_y})')

# Windows with a server-side frame: the frame (titlebar included), not only
# the client, must be inside the workarea.
frame = run / 'frame.txt'
if frame.exists():
    fg = parse_geo(frame.read_text())
    if fg:
        fx, fy, fw, fh = fg
        check(fx >= workarea[0] and fy >= workarea[1]
              and fx + fw <= workarea[0] + workarea[2]
              and fy + fh <= workarea[1] + workarea_h,
              f'frame {fw}x{fh}+{fx}+{fy} inside workarea (server-side decoration)')

probe = {}
if kind == 'gtk':
    for line in (run / 'probe.txt').read_text().splitlines():
        if line.startswith('PROBE_JSON='):
            probe = json.loads(line[len('PROBE_JSON='):])
            break
    if not probe:
        sys.exit('probe printed no PROBE_JSON')
    if probe.get('error'):
        sys.exit(f"probe: {probe['error']}")
    pw, ph = probe['win']['w'], probe['win']['h']
    visible = [b for b in probe['buttons'] if b['visible']]
    check(bool(visible), f'{len(visible)} visible action buttons')
    for b in visible:
        name = b['label'] or '<icon>'
        if b.get('scrolled'):
            # Scrolled page content may sit below the window fold by design
            # (issue #494 makes tall pages scroll inside the window).
            check(b['w'] >= 8 and b['h'] >= 8,
                  f"scrolled button '{name}' {b['w']}x{b['h']} reachable by scrolling")
            continue
        check(b['x'] >= 0 and b['y'] >= 0 and b['x'] + b['w'] <= pw and b['y'] + b['h'] <= ph
              and b['w'] >= 8 and b['h'] >= 8,
              f"button '{name}' {b['w']}x{b['h']}+{b['x']}+{b['y']} "
              f'inside window {pw}x{ph}')
    # The always-visible labels (config field 5): each must exist, be mapped,
    # lie inside the window and not be in a scrolled area. A missing label
    # fails: a window whose main buttons scroll out of sight must not pass.
    for want in labels:
        matches = [b for b in probe['buttons'] if b['label'] == want]
        if not matches:
            check(False, f"always-visible button '{want}' does not exist")
            continue
        b = max(matches, key=lambda x: x['w'] * x['h'])
        check(b['visible'] and not b['scrolled'] and b['w'] >= 8 and b['h'] >= 8
              and b['x'] >= 0 and b['y'] >= 0
              and b['x'] + b['w'] <= pw and b['y'] + b['h'] <= ph,
              f"always-visible button '{want}' mapped, inside window "
              f'{pw}x{ph}, not in a scrolled area')
    # The probe reports logical pixels; the gate compares device pixels.
    tb_h = probe['titlebar_button_h'] * scale
    tb_src = 'headerbar button'
    if probe.get('csd') and not tb_h:
        check(False, 'GTK app has a headerbar but no titlebar button height')
else:
    tb_h = None
    if frame.exists():
        fg = parse_geo(frame.read_text())
        gg = parse_geo((run / 'geo.txt').read_text())
        if fg and gg:
            tb_h = gg[1] - fg[1]
            tb_src = 'decorated titlebar'
    if tb_h is None:
        # Zenity dialogs are server-decorated and carry no headerbar buttons,
        # so the titlebar-button scaling check (#493/#478) does not apply.
        print('  SKIP no decoration frame (zenity dialog: titlebar scaling N/A)')
    check(cw >= 300 and ch >= 100, f'dialog {cw}x{ch} is a real dialog')
    # Zenity dialogs: the probe does not introspect them, so button positions
    # are not checked. What is checked: the window bottom and the screenshot's
    # bottom row must be inside the screen.
    print('  INFO zenity dialog: button positions are not checked')
    from PIL import Image
    with Image.open(run / 'shot.png') as img:
        sw, sh = img.size
    check(cy + ch <= H and sh <= H,
          f'screenshot bottom row inside the screen (window bottom {cy + ch} <= '
          f'{H}, shot {sw}x{sh})')

if tb_h:
    base = None
    if base_file.exists():
        base = int(base_file.read_text().strip())
    if scale == 1 and base is None:
        # First run: the size itself is the base; it must be usable.
        check(20 <= tb_h <= 64,
              f'titlebar button ({tb_src}) {tb_h}px at scale 1 is usable (20-64)')
        base_file.write_text(str(tb_h) + '\n')
        base = tb_h
    elif scale == 2:
        expected = base * 2
        ratio = tb_h / expected
        check(0.75 <= ratio <= 1.5,
              f'titlebar button ({tb_src}) {tb_h}px vs expected {expected}px '
              f'(scale 2, ratio {ratio:.2f})')
    else:
        # Same scale, different resolution: #493 was huge buttons after a
        # resolution change, #478 tiny ones at 4K.
        ratio = tb_h / base
        check(0.75 <= ratio <= 1.5,
              f'titlebar button ({tb_src}) {tb_h}px vs base {base}px '
              f'(scale 1, ratio {ratio:.2f})')

sys.exit(1 if failures else 0)
PY
}

SIZES=("1366 768 1" "1920 1080 1" "3840 2160 2")

XVFB_PIDS=()
cleanup() {
    local pid
    for pid in "${XVFB_PIDS[@]:-}"; do
        kill "$pid" 2>/dev/null || true
    done
}
trap cleanup EXIT

TABLE="$EVID/table.txt"
: >"$TABLE"


run_case() {
    local id=$1 kind=$2 launch=$3 title=$4 labels=$5 W=$6 H=$7 SCALE=$8
    local run="$EVID/$id-${W}x${H}-s${SCALE}"
    rm -rf "$run"
    mkdir -p "$run/home/.run" "$run/home/.config/gtk-3.0"
    chmod 700 "$run/home/.run"
    local home="$run/home"

    export HOME="$home" XDG_RUNTIME_DIR="$home/.run"
    export XDG_DATA_DIRS="$ROOT/overlays/usr/share:/usr/local/share:/usr/share"
    export GSETTINGS_BACKEND=dconf LIBGL_ALWAYS_SOFTWARE=1 GDK_BACKEND=x11 NO_AT_BRIDGE=1
    # The probe imports the app sources in-process; keep their bytecode out of
    # the image tree (check.sh asserts no __pycache__ under overlays/).
    export PYTHONDONTWRITEBYTECODE=1
    export XDG_CURRENT_DESKTOP=MATE DESKTOP_SESSION=mate
    export PULSE_CLIENTCONFIG="$home/pulse-client.conf"
    echo 'autospawn = no' >"$PULSE_CLIENTCONFIG"
    export GTK_THEME=Spaced-Dark
    printf '[Settings]\ngtk-theme-name=Spaced-Dark\n' >"$home/.config/gtk-3.0/settings.ini"
    export GDK_SCALE=$SCALE
    export ROOT RUN="$run" ID="$id" KIND="$kind" LAUNCH="$launch" TITLE="$title" SCALE

    local fd_file="$run/disp"
    : >"$fd_file"
    Xvfb -displayfd 9 -screen 0 "${W}x${H}x24" +extension GLX +extension Composite \
        -nolisten tcp >"$run/xvfb.log" 2>&1 9>"$fd_file" &
    local xvfb_pid=$!
    XVFB_PIDS+=("$xvfb_pid")
    local display_num=""
    for _ in $(seq 1 100); do
        [[ -s "$fd_file" ]] && { display_num=$(<"$fd_file"); break; }
        sleep 0.1
    done
    [[ -n "$display_num" ]] || { echo "  FAIL $id: Xvfb gave no display"; return 1; }
    export DISPLAY=":$display_num"

    local session_rc=0
    timeout 150 dbus-run-session -- bash -eu -s <<'INNER' || session_rc=$?
dconf write /org/mate/panel/general/default-layout "'spaced-linux'"
gsettings set org.mate.Marco.general theme Spaced-Dark
gsettings set org.mate.interface window-scaling-factor "$SCALE"
sleep 0.5
GDK_SCALE=1 compiz --replace >"$RUN/compiz.log" 2>&1 &
sleep 4
GDK_SCALE=1 GTK_THEME= GDK_DPI_SCALE="$SCALE" gtk-window-decorator --replace >"$RUN/gwd.log" 2>&1 &
sleep 2
mate-panel >"$RUN/panel.log" 2>&1 &
sleep 5

    if [[ "$KIND" == zenity ]]; then
        # Stub commands for zenity apps whose real path would start a service
        # or probe the network: install-spaced-linux's "already running" dialog
        # needs a stub pgrep, spaced-window-manager's no-Compiz notice needs a
        # stub glxinfo, spaced-print-stall needs a stub cups module.
        mkdir -p "$RUN/stub"
        case "$ID" in
            install-spaced-linux)
                printf '#!/bin/bash\nexit 0\n' >"$RUN/stub/pgrep"
                chmod +x "$RUN/stub/pgrep"
                ;;
            spaced-window-manager)
                printf '#!/bin/bash\necho "direct rendering: No (screen-fit stub)"\n' >"$RUN/stub/glxinfo"
                chmod +x "$RUN/stub/glxinfo"
                ;;
            spaced-print-stall)
                cat >"$RUN/stub/cups.py" <<'STUB'
def setServer(host):
    pass


def setPort(port):
    pass


def setPasswordCB(cb):
    pass


class Connection:
    def getJobs(self, state='all'):
        return {'7': {}}

    def getJobAttributes(self, job_id):
        return {'job-state': 6, 'job-state-message': 'Stopped',
                'job-printer-uri': 'dnssd://stub.local/printers/testq',
                'time-at-creation': 1}

    def getPrinterAttributes(self, name):
        return {'device-uri': 'dnssd://stub.local/testq'}
STUB
                ;;
        esac
    fi

    if [[ "$KIND" == gtk ]]; then
        SCREEN_FIT_PROBE_TIMEOUT=45 python3 "$ROOT/scripts/tests/screen-fit-probe.py" "$ID" \
            >"$RUN/probe.txt" 2>"$RUN/probe.err" &
    for _ in $(seq 1 90); do
        grep -q PROBE_JSON "$RUN/probe.txt" && break
        sleep 0.5
    done
elif [[ "$ID" == spaced-wine-run ]]; then
    # No wine on PATH: the app's own GUI is its "Install Wine?" zenity prompt.
    # The launcher re-invokes bash and uses a few coreutils, so they must be
    # on the restricted PATH too.
    mkdir -p "$RUN/minbin"
    for tool in bash sh zenity basename sed date tee grep mkdir cat env; do
        ln -sf "$(command -v "$tool")" "$RUN/minbin/$tool"
    done
    touch "$RUN/dummy.exe"
    PATH="$RUN/minbin" bash -c "cd '$ROOT' && $LAUNCH '$RUN/dummy.exe'" \
        >"$RUN/app.log" 2>&1 &
else
    bash -c "cd '$ROOT' && $LAUNCH" >"$RUN/app.log" 2>&1 &
fi

# Find the main window: the largest visible window matching the title.
# Zenity apps map their dialog a moment after launch, so retry the search.
win_id=""
win_area=0
for _ in $(seq 1 40); do
    win_id=""
    win_area=0
    for wid in $(xdotool search --name "$TITLE" 2>/dev/null); do
        xwininfo -id "$wid" 2>/dev/null | grep -q 'IsViewable' || continue
        area=$(xwininfo -id "$wid" | awk '/Width:/{w=$2} /Height:/{h=$2} END{print (w?w:0)*(h?h:0)}')
        if (( area > win_area )); then
            win_area=$area
            win_id=$wid
        fi
    done
    [[ -n "$win_id" ]] && break
    sleep 0.5
done
if [[ -z "$win_id" ]]; then
    echo NOWINDOW >&2
    kill %1 %2 %3 %4 2>/dev/null || true
    exit 1
fi
    xwininfo -id "$win_id" >"$RUN/geo.txt"
    xprop -root _NET_WORKAREA >"$RUN/workarea.txt" 2>&1 || true
    xwininfo -root -tree >"$RUN/tree.txt" 2>&1
    # xwininfo -id does not report the parent; find the frame window above the
    # client in the tree by indentation. A direct child of root has no frame.
    parent=$(python3 - "$RUN/tree.txt" "$(printf '0x%x' "$win_id")" <<'PY'
import sys

lines = open(sys.argv[1]).read().splitlines()
target = sys.argv[2]


def indent(line):
    return len(line) - len(line.lstrip(' '))


pos = None
for i, line in enumerate(lines):
    if line.strip().split(None, 1)[:1] == [target]:
        pos = i
        break
if pos is None:
    sys.exit(0)
depth = indent(lines[pos])
for j in range(pos - 1, -1, -1):
    line = lines[j]
    if not line.strip() or indent(line) >= depth:
        continue
    tok = line.strip().split(None, 1)[0]
    if tok.startswith('0x') and tok != target:
        print(tok)
    break
PY
)
    if [[ -n "$parent" && "$parent" != "0x0" ]]; then
        xwininfo -id "$parent" >"$RUN/frame.txt" 2>/dev/null || true
    fi
import -window "$win_id" "$RUN/shot.png" 2>"$RUN/import.log" || \
    import -window root "$RUN/shot.png" 2>>"$RUN/import.log" || true

kill %1 %2 %3 %4 2>/dev/null || true
INNER
    local rc=$session_rc
    kill "$xvfb_pid" 2>/dev/null || true
    wait "$xvfb_pid" 2>/dev/null || true

    if [[ $rc -ne 0 ]]; then
        echo "  FAIL $id ${W}x${H}@${SCALE}: session failed (see $run)" | tee -a "$TABLE"
        return 1
    fi
    if ! ls "$run"/shot.png >/dev/null 2>&1; then
        echo "  FAIL $id ${W}x${H}@${SCALE}: no screenshot" | tee -a "$TABLE"
        return 1
    fi
    if measure "$run" "$id" "$kind" "$W" "$H" "$SCALE" "$labels"; then
        echo "  PASS $id ${W}x${H}@${SCALE} -> $run/shot.png" | tee -a "$TABLE"
        return 0
    fi
    echo "  FAIL $id ${W}x${H}@${SCALE} -> $run" | tee -a "$TABLE"
    return 1
}

failures=0
skips=0
while IFS='|' read -r id kind launch title labels || [[ -n "$id" ]]; do
    [[ "$id" =~ ^[[:space:]]*# ]] && continue
    [[ -z "$id" ]] && continue
    if [[ "$kind" == skip ]]; then
        echo "SKIP $id: not installed on this machine" | tee -a "$TABLE"
        skips=$((skips + 1))
        continue
    fi
    for size in "${SIZES[@]}"; do
        read -r W H SCALE <<<"$size"
        if ! run_case "$id" "$kind" "$launch" "$title" "$labels" "$W" "$H" "$SCALE"; then
            failures=$((failures + 1))
        fi
    done
done <"$APPS"

echo
echo "screen-fit-gate summary (table at $TABLE):"
cat "$TABLE"
if (( failures > 0 )); then
    echo "screen-fit-gate: $failures case(s) failed, $skips skipped" >&2
    exit 1
fi
echo "screen-fit-gate: all cases passed, $skips skipped"