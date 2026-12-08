#!/bin/bash
# Glass theme screenshot for issue #445 (docs/design/glass/glass-desktop.png).
#
# Boot the live ISO headless in KVM, inject the working tree's Glass theme
# files, switch the live session to Glass, open MATE Terminal over the violet
# wallpaper, and take one QMP screendump. The session environment is taken from
# the running mate-session, because this ISO has no logind and the session bus
# does not live at /run/user/1000/bus; a wrong address makes every gsettings
# write fail silently and the desktop keeps the ISO's own wallpaper and panel.
#
# The shot is then measured, not trusted: the wallpaper and panel are read back
# from the live session, the compiz opacity and blur rules are read back, the
# violet of the wallpaper is measured on the frame, the terminal is located by
# the pixels it changes between a frame before it and the shot, and its text is
# measured with tests/glass_contrast.py so the shot proves the text stays
# readable through the frosted glass. A 224x168 crop of the frame becomes the
# theme's preview.png.
#
# Output: one PASS:/FAIL:/INFO: line per check and a final
# "RESULT: PASS|FAIL passed=<n> failed=<n>".
set -euo pipefail

usage() {
    cat >&2 <<'USAGE'
Usage: glass-shot.sh ISO

Boot the live ISO headless in QEMU (KVM, BIOS, -boot order=d, -display none,
VNC + QMP only), set the guest desktop to 1920x1080 with xrandr, inject the
working tree's Glass theme files, run spaced-switch-theme glass as the live
user, open MATE Terminal, and capture the desktop with QMP screendump:

  docs/design/glass/glass-desktop.png   Glass desktop with a terminal window

The shot is validated with PIL (exact size, std-dev > 10, < 30 % pure black),
the terminal text is measured with tests/glass_contrast.py (WCAG >= 4.5), the
compiz obs/blur/animation state is read back through compizconfig, and a
224x168 crop of the frame is written to
overlays/usr/share/themes/Spaced-Glass/preview.png.

Evidence (window list, compiz state, contrast output) lands in
build/vm-tests/glass/<iso-name>/.

Exit codes: 0 = PASS, 1 = FAIL, 2 = could not run.
USAGE
}

ISO=${1:-}
if [ -z "$ISO" ]; then
    usage
    exit 2
fi
if [ ! -f "$ISO" ]; then
    echo "ISO not found: $ISO" >&2
    exit 2
fi

SCRIPT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
PROJECT_ROOT=$(cd "$SCRIPT_DIR/../../.." && pwd)
SSH_PORT=${SPACED_VM_SSH_PORT:-2233}
VNC_DISPLAY=${SPACED_QEMU_VNC_DISPLAY:-44}
RAM=${SPACED_QEMU_RAM:-4096}
CPUS=${SPACED_QEMU_CPUS:-4}
XRES=${SPACED_SHOTS_XRES:-1920}
YRES=${SPACED_SHOTS_YRES:-1080}
ROOT_PASSWORD=${SPACED_LIVE_ROOT_PASSWORD:-spaced}
BOOT_TIMEOUT=${SPACED_ISO_BOOT_TIMEOUT:-300}
DESKTOP_TIMEOUT=${SPACED_DESKTOP_TIMEOUT:-180}
POLL=${SPACED_VM_POLL:-5}
ISO_NAME=${ISO##*/}
ISO_NAME=${ISO_NAME%.iso}
OUT=${SPACED_GLASS_SHOTS_DIR:-$PROJECT_ROOT/build/vm-tests/glass/$ISO_NAME}
DOCS_DIR=$PROJECT_ROOT/docs/design/glass
PREVIEW=$PROJECT_ROOT/overlays/usr/share/themes/Spaced-Glass/preview.png

for value in "$SSH_PORT" "$VNC_DISPLAY" "$RAM" "$CPUS" "$XRES" "$YRES" \
             "$BOOT_TIMEOUT" "$DESKTOP_TIMEOUT"; do
    [[ "$value" =~ ^[0-9]+$ ]] || { echo "Invalid numeric VM setting: $value" >&2; exit 2; }
done
for tool in qemu-system-x86_64 sshpass ssh python3 pnmtopng; do
    command -v "$tool" >/dev/null || { echo "$tool is required for the Glass shot" >&2; exit 2; }
done
if ! python3 -c 'from PIL import Image' >/dev/null 2>&1; then
    echo "python3 Pillow (PIL) is required to measure the shot" >&2
    exit 2
fi
if [ ! -e /dev/kvm ]; then
    echo "The Glass shot needs KVM (/dev/kvm): a real live desktop must be photographed" >&2
    exit 2
fi

mkdir -p "$OUT"
OUT=$(cd "$OUT" && pwd)
QMP_SOCKET="$OUT/qmp.sock"
rm -f "$OUT"/qemu.log "$OUT"/qemu-serial.log "$OUT"/glass*.ppm "$OUT"/glass*.png \
      "$OUT"/baseline.ppm "$OUT"/baseline.png "$OUT"/windows.txt "$OUT"/windows-x.txt \
      "$OUT"/compiz-state.json "$OUT"/compiz-state.err "$OUT"/panel-state.json \
      "$OUT"/panel-state.err "$OUT"/contrast.txt "$OUT"/qmp.sock

QEMU_PID=''
PASSED=0
FAILED=0

# shellcheck disable=SC2329  # invoked by the EXIT trap
cleanup() {
    # QEMU is our own direct child; it is killed by that recorded PID only.
    if [ -n "$QEMU_PID" ] && kill -0 "$QEMU_PID" 2>/dev/null; then
        kill "$QEMU_PID" 2>/dev/null || true
        for _ in {1..20}; do
            kill -0 "$QEMU_PID" 2>/dev/null || break
            sleep 0.2
        done
        kill -KILL "$QEMU_PID" 2>/dev/null || true
    fi
    [ -z "$QEMU_PID" ] || wait "$QEMU_PID" 2>/dev/null || true
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

pass() { echo "PASS: $1"; PASSED=$((PASSED + 1)); }
fail() { echo "FAIL: $1"; FAILED=$((FAILED + 1)); }
info() { echo "INFO: $1"; }

# Root shell in the guest; the script comes from stdin.
guest_root() {
    SSHPASS="$ROOT_PASSWORD" sshpass -e ssh -p "$SSH_PORT" -o ConnectTimeout=10 \
        -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null \
        root@127.0.0.1 'bash -s'
}

# One-line root command (stdin closed so ssh can never wait on the caller).
root_cmd() {
    SSHPASS="$ROOT_PASSWORD" sshpass -e ssh -p "$SSH_PORT" -o ConnectTimeout=10 \
        -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null \
        root@127.0.0.1 "$1" < /dev/null
}

# The live session's own environment. This ISO runs sysvinit with elogind, so
# the session bus is not guaranteed to sit at /run/user/1000/bus: a wrong
# address makes every gsettings call in spaced-switch-theme fail silently and
# the desktop keeps the ISO's own wallpaper and panel. The address is read from
# the running mate-session instead, as the other live gates do.
SESSION_DISPLAY=:0
SESSION_XAUTHORITY=/home/user/.Xauthority
SESSION_BUS=''
SESSION_RUNTIME=/run/user/1000

discover_session_env() {
    guest_root <<'EOS'
pid=$(pgrep -o -u user mate-session || pgrep -o -u user mate-panel)
tr '\0' '\n' < "/proc/$pid/environ" \
    | sed -n '/^\(DISPLAY\|XAUTHORITY\|DBUS_SESSION_BUS_ADDRESS\|XDG_RUNTIME_DIR\)=/p'
EOS
}

# GUI programs of the live session.
guest_gui() {
    SSHPASS="$ROOT_PASSWORD" sshpass -e ssh -p "$SSH_PORT" -o ConnectTimeout=10 \
        -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null \
        root@127.0.0.1 "su - user -c 'DISPLAY=$SESSION_DISPLAY XAUTHORITY=$SESSION_XAUTHORITY bash -s'"
}

# The live session's own environment, so gsettings and compizconfig talk to
# the running session's dconf and compiz profiles instead of a fresh one.
guest_session() {
    SSHPASS="$ROOT_PASSWORD" sshpass -e ssh -p "$SSH_PORT" -o ConnectTimeout=10 \
        -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null \
        root@127.0.0.1 "su - user -c 'DISPLAY=$SESSION_DISPLAY XAUTHORITY=$SESSION_XAUTHORITY DBUS_SESSION_BUS_ADDRESS=$SESSION_BUS XDG_RUNTIME_DIR=$SESSION_RUNTIME bash -s'"
}

ssh_is_ready() {
    local banner=
    if ! exec 3<>"/dev/tcp/127.0.0.1/$SSH_PORT" 2>/dev/null; then
        return 1
    fi
    IFS= read -r -t 2 banner <&3 || true
    exec 3<&-
    exec 3>&-
    [[ "$banner" == SSH-* ]]
}

capture_screen() {
    python3 - "$QMP_SOCKET" "$1" <<'PY'
import json
import socket
import sys
with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
    sock.settimeout(10)
    sock.connect(sys.argv[1])
    stream = sock.makefile('rwb')
    json.loads(stream.readline())
    for request in ({'execute': 'qmp_capabilities'},
                    {'execute': 'screendump', 'arguments': {'filename': sys.argv[2]}}):
        stream.write(json.dumps(request).encode() + b'\n')
        stream.flush()
        while True:
            result = json.loads(stream.readline())
            if 'error' in result:
                raise SystemExit(str(result['error']))
            if 'return' in result:
                break
PY
}

# One frame of the live desktop as a PNG, for the shot and for the diff that
# locates the terminal inside it.
capture_png() {
    capture_screen "$2" && pnmtopng "$2" > "$1"
}

# Measure the shot: exact size, not black, not one flat colour.
validate_shot() {
    python3 - "$1" "$XRES" "$YRES" <<'PY'
import sys
from PIL import Image, ImageStat
im = Image.open(sys.argv[1]).convert('RGB')
w, h = im.size
if (w, h) != (int(sys.argv[2]), int(sys.argv[3])):
    print(f'size is {w}x{h}, expected {sys.argv[2]}x{sys.argv[3]}')
    raise SystemExit(1)
std = ImageStat.Stat(im.convert('L')).stddev[0]
raw = im.tobytes()
data = [tuple(raw[i:i + 3]) for i in range(0, len(raw), 3)]
black = sum(1 for p in data if p == (0, 0, 0)) / len(data)
print(f'{w}x{h} stddev={std:.1f} pure_black={black * 100:.1f}% colours={len(set(data))}')
if std <= 10.0:
    raise SystemExit(1)
if black >= 0.30:
    raise SystemExit(1)
PY
}

# The client window's own box on screen. X reports it; the window list does not
# always agree with it, and the screenshot is taken from the same X server.
window_geom() {
    local geom=''
    geom=$(guest_gui <<EOS
xwininfo -id $1 2>/dev/null | sed -n 's/.*Absolute upper-left X: //p;s/.*Absolute upper-left Y: //p;s/.*Width: //p;s/.*Height: //p' | tr '\n' ' '
EOS
    )
    printf '%s\n' "$geom" | tr -s ' ' | sed 's/^ //;s/ $//'
}

move_window() {
    gui_cmd "wmctrl -i -r $1 -e 0,$2,$3,$4,$5" >/dev/null || true
    sleep 1
}

gui_cmd() {
    SSHPASS="$ROOT_PASSWORD" sshpass -e ssh -p "$SSH_PORT" -o ConnectTimeout=10 \
        -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null \
        root@127.0.0.1 \
        "su - user -c 'DISPLAY=$SESSION_DISPLAY XAUTHORITY=$SESSION_XAUTHORITY $1'" < /dev/null
}

echo "Starting the Glass shot on $ISO ($RAM MiB, $CPUS CPUs, KVM/BIOS, SSH 127.0.0.1:$SSH_PORT)"
qemu-system-x86_64 -enable-kvm -cpu host -m "$RAM" -smp "$CPUS" \
    -device qemu-xhci,id=xhci \
    -device usb-kbd,bus=xhci.0 -device usb-tablet,bus=xhci.0 \
    -nic "user,model=virtio-net-pci,hostfwd=tcp:127.0.0.1:$SSH_PORT-:22" \
    -rtc base=utc -vga virtio \
    -display none -vnc "127.0.0.1:$VNC_DISPLAY" \
    -serial "file:$OUT/qemu-serial.log" \
    -qmp "unix:$QMP_SOCKET,server=on,wait=off" \
    -cdrom "$ISO" -boot order=d > "$OUT/qemu.log" 2>&1 &
QEMU_PID=$!
printf '%s\n' "$QEMU_PID" > "$OUT/qemu.pid"
echo "QEMU PID $QEMU_PID (log: $OUT/qemu.log)"

started=$SECONDS
while (( SECONDS - started < BOOT_TIMEOUT )); do
    if ! kill -0 "$QEMU_PID" 2>/dev/null; then
        echo "The VM exited early; see $OUT/qemu.log" >&2
        exit 2
    fi
    if ssh_is_ready 2>/dev/null && [ "$(root_cmd 'printf ok')" = ok ]; then
        break
    fi
    echo "Waiting for live SSH ($((SECONDS - started))s/${BOOT_TIMEOUT}s)"
    sleep "$POLL"
done
if ! ssh_is_ready 2>/dev/null; then
    echo "The live ISO never offered SSH on port $SSH_PORT within ${BOOT_TIMEOUT}s" >&2
    exit 2
fi
info "live_ssh_seconds=$((SECONDS - started))"

started=$SECONDS
while (( SECONDS - started < DESKTOP_TIMEOUT )); do
    if root_cmd 'pgrep -x mate-panel >/dev/null && pgrep -x caja >/dev/null && pgrep -x compiz >/dev/null'; then
        break
    fi
    echo "Waiting for the live desktop ($((SECONDS - started))s/${DESKTOP_TIMEOUT}s)"
    sleep "$POLL"
done
if ! root_cmd 'pgrep -x mate-panel >/dev/null && pgrep -x caja >/dev/null && pgrep -x compiz >/dev/null'; then
    echo "mate-panel, caja and compiz never all ran; the desktop cannot be photographed" >&2
    exit 2
fi
info "desktop_ready_uptime=$(root_cmd 'cut -d. -f1 /proc/uptime')"

# Take the session environment from the running desktop, or every gsettings
# write below would go to a bus that does not exist and be silently dropped.
SESSION_ENV=$(discover_session_env)
session_value() { printf '%s\n' "$SESSION_ENV" | sed -n "s/^$1=//p" | head -n 1; }
for key in DISPLAY XAUTHORITY DBUS_SESSION_BUS_ADDRESS XDG_RUNTIME_DIR; do
    value=$(session_value "$key")
    [ -n "$value" ] || continue
    case "$key" in
        DISPLAY) SESSION_DISPLAY=$value ;;
        XAUTHORITY) SESSION_XAUTHORITY=$value ;;
        DBUS_SESSION_BUS_ADDRESS) SESSION_BUS=$value ;;
        XDG_RUNTIME_DIR) SESSION_RUNTIME=$value ;;
    esac
done
if [ -z "$SESSION_BUS" ]; then
    echo "The live session exposes no D-Bus address; gsettings would not reach it" >&2
    exit 2
fi
info "session bus $SESSION_BUS on DISPLAY $SESSION_DISPLAY"

# Full HD: virtio-gpu offers 1920x1080 in its EDID, xrandr switches to it.
OUTPUT=$(guest_gui <<'EOS'
xrandr | awk '/ connected primary/ {print $1; exit}'
EOS
)
OUTPUT=$(printf '%s' "$OUTPUT" | tr -dc 'A-Za-z0-9-')
if [ -z "$OUTPUT" ]; then
    echo "No connected X output found; cannot set ${XRES}x${YRES}" >&2
    exit 2
fi
gui_cmd "xrandr --output $OUTPUT --mode ${XRES}x${YRES} --rate 60 || xrandr --output $OUTPUT --mode ${XRES}x${YRES}" >/dev/null
sleep 3
GEOM=$(gui_cmd 'xdotool getdisplaygeometry' | tr -d '\r')
if [ "$(printf '%s' "$GEOM" | tr -s ' ')" != "$XRES $YRES" ]; then
    echo "The guest desktop is '$GEOM', not ${XRES}x${YRES}" >&2
    exit 2
fi
pass "live desktop runs at ${XRES}x${YRES} on output $OUTPUT"

# A mode switch can leave a black framebuffer for a few seconds; wait until the
# desktop has really painted before photographing anything.
PAINTED=no
for _ in {1..20}; do
    if capture_screen "$OUT/paint.ppm" && pnmtopng "$OUT/paint.ppm" > "$OUT/paint.png" 2>/dev/null &&
        validate_shot "$OUT/paint.png" > /dev/null 2>&1; then
        PAINTED=yes
        break
    fi
    sleep 3
done
rm -f "$OUT"/paint.ppm "$OUT"/paint.png
if [ "$PAINTED" != yes ]; then
    echo "The live desktop never painted a frame at ${XRES}x${YRES}" >&2
    exit 2
fi
info 'the desktop finished painting after the mode switch'

# ------------------------------------------------- inject the Glass theme
INJECT_PATHS=(
    usr/share/themes/Spaced-Glass
    usr/share/icons/Spaced-Icons-Glass
    usr/share/backgrounds/spaced/glass.jpg
    usr/share/mate-background-properties/spaced-linux.xml
    usr/share/mate-panel/layouts/spaced-macos.layout
    usr/share/spaced-themes/themes.json
    usr/local/bin/spaced-theme-opacity
    usr/local/bin/spaced-switch-theme
)
for path in "${INJECT_PATHS[@]}"; do
    [ -e "$PROJECT_ROOT/overlays/$path" ] || { echo "missing $path in the working tree" >&2; exit 2; }
done
if tar -C "$PROJECT_ROOT/overlays" -cf - "${INJECT_PATHS[@]}" |
    SSHPASS="$ROOT_PASSWORD" sshpass -e ssh -p "$SSH_PORT" -o ConnectTimeout=10 \
        -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null \
        root@127.0.0.1 'tar -xf - -C /'; then
    pass "Glass theme files injected into the live system"
else
    fail "Glass theme files injected into the live system"
    echo "RESULT: FAIL passed=$PASSED failed=$FAILED"
    exit 1
fi

# ------------------------------------------------- apply the Glass theme
if guest_session <<'EOS'
spaced-switch-theme glass
EOS
then
    pass "spaced-switch-theme glass ran in the live session"
else
    fail "spaced-switch-theme glass ran in the live session"
fi
sleep 6

# ------------------------------------------ read back the compiz state
guest_session <<'EOS' > "$OUT/compiz-state.json" 2>"$OUT/compiz-state.err" || true
python3 - <<'PY'
import json
import compizconfig
context = compizconfig.Context()
obs = context.Plugins["obs"].Screens[0]
state = {
    "rules": [list(pair) for pair in zip(obs["opacity_matches"].Value,
                                         obs["opacity_values"].Value)],
    "blur_enabled": bool(context.Plugins["blur"].Enabled),
    "animation_enabled": bool(context.Plugins["animation"].Enabled),
}
print(json.dumps(state))
PY
EOS
if [ -s "$OUT/compiz-state.json" ]; then
    info "compiz state: $(cat "$OUT/compiz-state.json")"
    if python3 - "$OUT/compiz-state.json" <<'PY'
import json
import sys
state = json.load(open(sys.argv[1]))
rules = [tuple(rule) for rule in state["rules"]]
assert ("type=Normal", 84) in rules, "the glass Normal rule is missing"
assert ("type=Dialog", 88) in rules, "the glass Dialog rule is missing"
assert state["blur_enabled"], "the blur plugin is not enabled"
PY
    then
        pass "Glass obs rules and blur are live in the session"
    else
        fail "Glass obs rules and blur are live in the session"
    fi
    ANIM=$(python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))["animation_enabled"])' \
        "$OUT/compiz-state.json" 2>/dev/null) || ANIM='unknown'
    info "animation plugin enabled after the switch: $ANIM (the built-in fade plugin animates regardless)"
else
    fail "compiz state read back"
fi

# ------------------------------- read back what the switch owes the desktop
WALLPAPER=$(guest_session <<'EOS'
gsettings get org.mate.background picture-filename
EOS
)
WALLPAPER=$(printf '%s' "$WALLPAPER" | tr -d "''" | tr -d '\r')
if [ "$WALLPAPER" = '/usr/share/backgrounds/spaced/glass.jpg' ]; then
    pass "the live session draws the Glass wallpaper"
else
    fail "the live session draws the Glass wallpaper (picture-filename is '$WALLPAPER')"
fi

if guest_session <<'EOS' > "$OUT/panel-state.json" 2>"$OUT/panel-state.err"
python3 - <<'PY'
import ast
import json
import subprocess

def get(schema, key):
    done = subprocess.run(['gsettings', 'get', schema, key], capture_output=True, text=True)
    if done.returncode:
        return None
    return done.stdout.strip().strip("'")

panels = ast.literal_eval(get('org.mate.panel', 'toplevel-id-list') or '[]')
state = {}
for panel in panels:
    base = f'org.mate.panel.toplevel:/org/mate/panel/toplevels/{panel}/'
    background = f'org.mate.panel.toplevel.background:/org/mate/panel/toplevels/{panel}/background/'
    state[panel] = {'orientation': get(base, 'orientation'), 'size': get(base, 'size'),
                    'background_type': get(background, 'type'),
                    'background_color': get(background, 'color'),
                    'background_opacity': get(background, 'opacity')}
print(json.dumps(state))
PY
EOS
then
    if python3 - "$OUT/panel-state.json" <<'PY'
import json
import sys
state = json.load(open(sys.argv[1]))
assert len(state) == 1, f'expected one panel, found {state}'
panel = next(iter(state.values()))
assert panel['orientation'] == 'top', f"panel is {panel['orientation']}, not top"
assert str(panel['size']) == '30', f"panel size is {panel['size']}, not 30"
assert panel['background_type'] == 'color', f"panel background is {panel['background_type']}"
assert str(panel['background_color']).lower() == '#241a38', f"panel colour is {panel['background_color']}"
assert int(panel['background_opacity']) == 55000, f"panel opacity is {panel['background_opacity']}"
PY
    then
        pass "the live panel is the Glass top panel (30 px, #241a38 at 55 %)"
    else
        fail "the live panel is the Glass top panel ($(cat "$OUT/panel-state.json"))"
    fi
else
    fail "the live panel state could not be read"
fi

# ------------------------------------------------- open a terminal window
# A frame before the terminal, so the shot can be proved to contain it by the
# pixels its own box changes.
capture_png "$OUT/baseline.png" "$OUT/baseline.ppm" || true

# The dock and the panel are also windows, so the terminal is addressed by its
# WM_CLASS rather than by whatever the first non-panel window happens to be.
guest_session <<'EOS' || true
setsid mate-terminal --geometry 110x34 >/dev/null 2>&1 </dev/null &
EOS
TERM_ID=''
waited=0
while [ "$waited" -lt 40 ]; do
    TERM_ID=$(guest_session <<'EOS'
wmctrl -lx 2>/dev/null | awk '/mate-terminal\.Mate-terminal/ {print $1; exit}'
EOS
)
    TERM_ID=$(printf '%s' "$TERM_ID" | tr -dc 'x0-9a-fA-F')
    [ -n "$TERM_ID" ] && break
    sleep 2
    waited=$((waited + 2))
done
guest_session <<'EOS' > "$OUT/windows-x.txt" 2>/dev/null || true
wmctrl -lx
EOS
if [ -z "$TERM_ID" ]; then
    fail "MATE Terminal window appeared"
    echo "RESULT: FAIL passed=$PASSED failed=$FAILED"
    exit 1
fi
pass "MATE Terminal window appeared ($TERM_ID)"
move_window "$TERM_ID" 460 240 1000 620
sleep 3
# Real text on the glass, typed into the window so the shot shows what the
# theme does to readable content rather than an empty terminal. Enough lines
# that the text is a real share of the window, not a stray prompt.
guest_session <<EOS || true
xdotool windowactivate --sync "$TERM_ID" 2>/dev/null || true
for line in 'spaced@Glass  spaced-preset glass' \
            'Spaced Linux 11.26.4 - frosted violet glass over the Spaced Back' \
            'The quick brown fox jumps over the lazy dog' \
            'ABCDEFGHIJKLMN OPQRSTUVWXYZ 0123456789' \
            'opacity 84  blur 8  panel top 30  dock bottom' \
            'every window keeps its title, its border and its text'; do
    xdotool type --delay 8 "\$line" 2>/dev/null || true
    xdotool key --clearmodifiers Return 2>/dev/null || true
done
EOS
sleep 2
gui_cmd 'wmctrl -lpG' > "$OUT/windows.txt" 2>/dev/null || true

# ------------------------------------------------------------- the shot
PNG="$OUT/glass-desktop.png"
capture_png "$PNG" "$OUT/glass.ppm" || {
    fail "QMP screendump"
    echo "RESULT: FAIL passed=$PASSED failed=$FAILED"
    exit 1
}
STATS=$(validate_shot "$PNG") || { fail "image measurement (${STATS:-no measurement})"; echo "RESULT: FAIL passed=$PASSED failed=$FAILED"; exit 1; }
pass "Glass desktop captured ($STATS)"

# ------------------------- the terminal is really in the shot
# The blur plugin repaints the backdrop around a new window, so a whole-frame
# difference is polluted; the question is only whether the terminal's own box
# changed between the frame before it and this one.
TERM_GEOM=$(window_geom "$TERM_ID")
read -r TX TY TW TH <<< "$TERM_GEOM"
if [ -z "$TX" ] || [ "$TW" -lt 200 ] || [ "$TH" -lt 120 ]; then
    fail "the terminal has a usable box on screen ('$TERM_GEOM')"
    echo "RESULT: FAIL passed=$PASSED failed=$FAILED"
    exit 1
fi
info "terminal box on screen: $TERM_GEOM"
if python3 - "$PNG" "$OUT/baseline.png" "$TX" "$TY" "$TW" "$TH" <<'PY'
import sys
from PIL import Image, ImageChops
after = Image.open(sys.argv[1]).convert('RGB')
before = Image.open(sys.argv[2]).convert('RGB')
if before.size != after.size:
    raise SystemExit('the two frames differ in size')
x, y = int(sys.argv[3]), int(sys.argv[4])
width, height = int(sys.argv[5]), int(sys.argv[6])
box = (max(0, x), max(0, y), min(after.width, x + width), min(after.height, y + height))
diff = ImageChops.difference(before, after).convert('L').crop(box)
raw = diff.tobytes()
changed = sum(1 for value in raw if value > 24)
share = changed / (box[2] - box[0]) / (box[3] - box[1])
print(f'{share * 100:.1f}% of the terminal box changed')
assert share >= 0.05, 'the terminal box barely changed; it is not in the shot'
PY
then
    pass "the terminal is visible in the shot at $TX,$TY ${TW}x${TH}"
else
    fail "the terminal is visible in the shot at $TX,$TY ${TW}x${TH}"
fi

# --------------------------- the violet glass really reaches the screen
if python3 - "$PNG" <<'PY'
import sys
from PIL import Image, ImageStat
im = Image.open(sys.argv[1]).convert('RGB')
raw = im.tobytes()
total = len(raw) // 3
saturated = violet = 0
for i in range(0, len(raw), 3):
    red, green, blue = raw[i], raw[i + 1], raw[i + 2]
    if max(red, green, blue) - min(red, green, blue) >= 20:
        saturated += 1
        if blue >= red >= green:
            violet += 1
share = saturated / total
print(f'saturated={share * 100:.1f}% violet_share={violet / max(1, saturated) * 100:.1f}%')
assert share >= 0.10, 'the desktop is nearly colourless; the Glass wallpaper is not on screen'
assert violet / max(1, saturated) >= 0.60, 'the colour on screen is not violet'
# The wallpaper must read violet on its own, away from every window.
for name, box in (('top-left', (20, 60, 420, 200)),
                  ('top-right', (1500, 60, 1900, 200)),
                  ('mid-left', (20, 400, 300, 700))):
    red, green, blue = (round(value) for value in ImageStat.Stat(im.crop(box)).mean)
    print(f'{name} average #{red:02x}{green:02x}{blue:02x}')
    assert blue - green >= 6 and red - green >= 2, f'{name} is not violet'
PY
then
    pass "the violet Glass wallpaper and panel reach the screen"
else
    fail "the violet Glass wallpaper and panel reach the screen"
fi

# -------------------------------------- the text reads through the glass
# The box is the client window, so the decoration sits above it and the crop
# only has to stay inside the border.
CX=$((TX + 10)); CY=$((TY + 10)); CW=$((TW - 20)); CH=$((TH - 20))
if python3 "$PROJECT_ROOT/tests/glass_contrast.py" "$PNG" "$CX" "$CY" "$CW" "$CH" |
    tee "$OUT/contrast.txt"; then
    pass "terminal text reads through the glass (WCAG >= 4.5)"
else
    fail "terminal text reads through the glass"
fi

# --------------------------------------- publish the shot and the preview
mkdir -p "$DOCS_DIR"
rm -f "$DOCS_DIR"/glass-desktop.png
cp "$PNG" "$DOCS_DIR/glass-desktop.png"
pass "docs/design/glass/glass-desktop.png written"

if python3 - "$PNG" "$PREVIEW" <<'PY'
import sys
from PIL import Image
im = Image.open(sys.argv[1]).convert('RGB')
w, h = im.size
band_w = h * 4 // 3
band = im.crop(((w - band_w) // 2, 0, (w + band_w) // 2, h))
band = band.resize((224, 168), Image.LANCZOS)
band.save(sys.argv[2])
print(f'preview {band.width}x{band.height} cropped from {w}x{h}')
PY
then
    pass "Spaced-Glass preview.png refreshed from the shot"
else
    fail "Spaced-Glass preview.png refreshed from the shot"
fi

echo "Artifacts: $OUT"
if [ "$FAILED" -eq 0 ]; then
    echo "RESULT: PASS passed=$PASSED failed=$FAILED"
    exit 0
fi
echo "RESULT: FAIL passed=$PASSED failed=$FAILED"
exit 1