#!/bin/bash
# Website theme screenshots (website/assets/themes/theme-<id>.webp) from a live ISO.
#
# Boots the ISO headless the way release-shots.sh does (KVM, BIOS, VNC + QMP),
# sets a 1920x1080 desktop (saved scaled to the website's 1600x900), and for
# each theme id: switches the preset with spaced-switch-theme, opens Caja on
# the home folder beside one application chosen per theme (SHOT_APP; fastfetch
# in a terminal for Linux Light and Spaced Clear), opens the Brhysk menu for
# the Windows and Mint themes, and takes a QMP screendump, saved as WebP q85.
#
# Test a change on an existing ISO without rebuilding it:
#   SPACED_SHOTS_PUSH="local=guest ..."  copy files in first
#   SPACED_SHOTS_DEBS="a.deb ..."        install packages first
#   SPACED_SHOTS_SITE=dir                write the pictures there
#   SPACED_SHOTS_MENU=1                  only the open menu, no windows
#   SPACED_SHOTS_MENU_THEMES="id ..."    which themes show their menu
#   SPACED_SHOTS_DATE="2027-01-27 10:10"  the clock in the VM. Needed from late
#                                        December on: Cairo-Dock then shows a
#                                        "Happy new year" in every new dock
#   SPACED_SHOTS_DEBUG="command"         run as the user after each switch
set -euo pipefail

usage() {
    echo "Usage: website-theme-shots.sh ISO [theme-id ...]" >&2
    echo "Default ids: every theme in themes.json" >&2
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
shift
THEMES=("$@")
if [ ${#THEMES[@]} -eq 0 ]; then
    mapfile -t THEMES < <(python3 -c 'import json, sys; [print(t["id"]) for t in json.load(open(sys.argv[1]))["themes"]]' \
        "$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)/overlays/usr/share/spaced-themes/themes.json")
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
OUT=${SPACED_WEBSITE_SHOTS_DIR:-$PROJECT_ROOT/build/vm-tests/website-themes/$ISO_NAME}

for value in "$SSH_PORT" "$VNC_DISPLAY" "$RAM" "$CPUS" "$XRES" "$YRES" \
             "$BOOT_TIMEOUT" "$DESKTOP_TIMEOUT"; do
    [[ "$value" =~ ^[0-9]+$ ]] || { echo "Invalid numeric VM setting: $value" >&2; exit 2; }
done
for tool in qemu-system-x86_64 sshpass ssh python3 pnmtopng sha256sum; do
    command -v "$tool" >/dev/null || { echo "$tool is required for the release shots" >&2; exit 2; }
done
if ! python3 -c 'from PIL import Image' >/dev/null 2>&1; then
    echo "python3 Pillow (PIL) is required to measure and convert the shots" >&2
    exit 2
fi
if [ ! -e /dev/kvm ]; then
    echo "The release shots need KVM (/dev/kvm): a real live desktop must be photographed" >&2
    exit 2
fi
ISO_SHA256=$(sha256sum "$ISO" | cut -d' ' -f1)

mkdir -p "$OUT"
OUT=$(cd "$OUT" && pwd)
QMP_SOCKET="$OUT/qmp.sock"
# Remove evidence of a previous run so an old screenshot can never be mistaken
# for one taken from this ISO.
rm -f "$OUT"/qemu.log "$OUT"/qemu-serial.log "$OUT"/shot-*.png "$OUT"/shot-*.webp \
      "$OUT"/shot-*.ppm "$OUT"/shot-*.windows.txt "$OUT"/shot-*.ocr.txt \
      "$OUT"/README.md "$OUT"/qmp.sock

QEMU_PID=''
PASSED=0
FAILED=0

# shellcheck disable=SC2317,SC2329  # invoked by the EXIT trap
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

# GUI programs of the live session: X display :0 belongs to the live user.
guest_gui() {
    SSHPASS="$ROOT_PASSWORD" sshpass -e ssh -p "$SSH_PORT" -o ConnectTimeout=10 \
        -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null \
        root@127.0.0.1 "su - user -c 'DISPLAY=:0 XAUTHORITY=/home/user/.Xauthority bash -s'"
}

gui_cmd() {
    SSHPASS="$ROOT_PASSWORD" sshpass -e ssh -p "$SSH_PORT" -o ConnectTimeout=10 \
        -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null \
        root@127.0.0.1 \
        "su - user -c 'DISPLAY=:0 XAUTHORITY=/home/user/.Xauthority $1'" < /dev/null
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

# Measure the shot and write the WebP copy; a bad measurement is fatal for it.

# Close every application window; the panel and the desktop window stay.
close_windows() {
    guest_gui <<'EOS' || true
for w in $(wmctrl -l | grep -vE ' (Desktop|(Top|Bottom|Left|Right) Panel)$' | awk '{print $1}'); do
    xdotool windowclose "$w" 2>/dev/null
done
EOS
    sleep 2
}

# Wait until a window whose title matches $1 exists; print its id.
wait_window() {
    local pattern=$1 limit=$2 waited=0 id=''
    while [ "$waited" -lt "$limit" ]; do
        id=$(guest_gui <<EOS
wmctrl -l | grep -E '$pattern' | head -n 1 | awk '{print \$1}'
EOS
)
        id=$(printf '%s' "$id" | tr -dc 'x0-9a-fA-F')
        if [ -n "$id" ]; then
            printf '%s\n' "$id"
            return 0
        fi
        sleep 2
        waited=$((waited + 2))
    done
    return 1
}

# "x y w h" of a window as it is really mapped on screen.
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

launch_as_user() {
    local pid=''
    pid=$(guest_gui <<EOS
setsid $1 >/dev/null 2>&1 </dev/null &
echo \$!
EOS
)
    printf '%s' "$pid" | tr -dc '0-9'
}

# GParted escalates through polkit, which has no agent in an ssh-spawned shell;
# on the live stick the rule in etc/polkit-1/rules.d lets the session run it
# without a password, so start it as root on the live user's display instead.
launch_as_root() {
    local pid=''
    pid=$(guest_root <<EOS
DISPLAY=:0 XAUTHORITY=/home/user/.Xauthority setsid $1 >/dev/null 2>&1 </dev/null &
echo \$!
EOS
)
    printf '%s' "$pid" | tr -dc '0-9'
}


echo "Starting release shots on $ISO ($RAM MiB, $CPUS CPUs, KVM/BIOS, SSH 127.0.0.1:$SSH_PORT)"
echo "ISO sha256: $ISO_SHA256"
echo "Artifacts: $OUT"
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

validate_shot() {
    python3 - "$1" "$2" "$XRES" "$YRES" <<'PY'
import sys
from PIL import Image, ImageStat
png, webp = sys.argv[1], sys.argv[2]
im = Image.open(png).convert('RGB')
w, h = im.size
if (w, h) != (int(sys.argv[3]), int(sys.argv[4])):
    print(f'size is {w}x{h}, expected {sys.argv[3]}x{sys.argv[4]}')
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
im.save(webp, 'WEBP', quality=90, method=6)
PY
}

# A mode switch can leave a black framebuffer for a few seconds; wait until the
# desktop has really painted before photographing anything.
PAINTED=no
for _ in {1..20}; do
    if capture_screen "$OUT/paint.ppm" && pnmtopng "$OUT/paint.ppm" > "$OUT/paint.png" 2>/dev/null &&
        validate_shot "$OUT/paint.png" "$OUT/paint.webp" > /dev/null 2>&1; then
        PAINTED=yes
        break
    fi
    sleep 3
done
rm -f "$OUT"/paint.ppm "$OUT"/paint.png "$OUT"/paint.webp
if [ "$PAINTED" != yes ]; then
    echo "The live desktop never painted a frame at ${XRES}x${YRES}" >&2
    exit 2
fi
info 'the desktop finished painting after the mode switch'



# ------------------------------------------- push changed files into the guest
# SPACED_SHOTS_PUSH="local=guest ..." copies files in first; SPACED_SHOTS_DEBS
# installs .deb files: test a change on an existing ISO without rebuilding it.
for pair in ${SPACED_SHOTS_PUSH:-}; do
    SSHPASS="$ROOT_PASSWORD" sshpass -e scp -P "$SSH_PORT" -o StrictHostKeyChecking=no         -o UserKnownHostsFile=/dev/null "${pair%%=*}" "root@127.0.0.1:${pair#*=}" && info "pushed ${pair#*=}"
done
# A pushed schema override (default settings) takes effect once compiled.
if [[ " ${SPACED_SHOTS_PUSH:-} " == *.gschema.override* ]]; then
    root_cmd "glib-compile-schemas /usr/share/glib-2.0/schemas" >/dev/null 2>&1 && info "compiled pushed schema overrides"
fi
for deb in ${SPACED_SHOTS_DEBS:-}; do
    SSHPASS="$ROOT_PASSWORD" sshpass -e scp -P "$SSH_PORT" -o StrictHostKeyChecking=no         -o UserKnownHostsFile=/dev/null "$deb" "root@127.0.0.1:/tmp/" &&
        root_cmd "dpkg -i /tmp/${deb##*/}" >/dev/null 2>&1 && info "installed ${deb##*/}"
done
# A new menu applet only loads when the panel starts again. The session
# manager restarts its own panel; a panel started here (mate-panel --replace)
# would not be restarted when a theme switch restarts the panel.
if [[ " ${SPACED_SHOTS_DEBS:-} " == *mate-applet-brisk-menu* ]]; then
    gui_cmd "pkill -x mate-panel" >/dev/null 2>&1 || true
    sleep 15
fi
[ -z "${SPACED_SHOTS_SITE:-}" ] || SITE_OVERRIDE=$SPACED_SHOTS_SITE

# Open the Brhysk menu by its hot key (Super) and wait until it is shown;
# after a theme switch the panel may still be loading the applet.
open_menu() {
    local try
    # Already open (left from the previous theme): pressing would close it.
    gui_cmd "spaced-shot-menu-open" >/dev/null 2>&1 && return 0
    for try in 1 2 3 4 5; do
        gui_cmd "xdotool key super" >/dev/null 2>&1 || true
        sleep 3
        if gui_cmd "spaced-shot-menu-open" >/dev/null 2>&1; then
            return 0
        fi
        info "menu not open yet (try $try)"
    done
    return 1
}

# A window by its WM_CLASS: titles differ between versions (mate-terminal
# ignores --title), the class does not.
wait_class() {
    local class=$1 limit=$2 waited=0 id=''
    while [ "$waited" -lt "$limit" ]; do
        id=$(gui_cmd "wmctrl -lx" 2>/dev/null | awk -v c="$class" '$3 == c { print $1; exit }')
        if [ -n "$id" ]; then
            printf '%s\n' "$id"
            return 0
        fi
        sleep 2
        waited=$((waited + 2))
    done
    return 1
}

# A window that was not there before: any app, whatever its WM_CLASS.
wait_new_window() {
    local before=$1 limit=$2 waited=0 id=''
    while [ "$waited" -lt "$limit" ]; do
        id=$(gui_cmd "wmctrl -l" 2>/dev/null | awk '{print $1}' | grep -vxF -f <(printf '%s\n' "$before") | head -n1)
        if [ -n "$id" ]; then
            printf '%s
' "$id"
            return 0
        fi
        sleep 2
        waited=$((waited + 2))
    done
    return 1
}

# A different application in each shot (rhY); fastfetch only in one light
# theme (Linux Light) and one dark (Spaced Clear, the default).
declare -A SHOT_APP=(
    [linux-dark]="pluma /etc/os-release"
    [macos]="yelp"
    [win311]="mate-calc"
    [winxp]="eom /usr/share/backgrounds/spaced/solarsystem.jpg"
    [win7]="spaced-monitor"
    [win7-aero-dark]="atril /usr/share/spaced-linux/print-test/spaced-testpage-a4.pdf"
    [ubuntu]="mate-disk-usage-analyzer"
    [mint]="spaced-sound-manager"
    [win11-light]="spaced-update"
    [win11-dark]="mate-control-center"
    [geoworks]="mate-dictionary"
    [android]="mate-search-tool"
    [hyprland]="spaced-gpu-manager"
    [hyprspaced]="ccsm"
    [based-spaced]="mozo"
)

# Window places per theme, "Caja x y w h|app x y w h" (default: Caja 470 60
# 900 520, the app keeps its size at 820 300). XP shows more of its desktop
# around smaller windows, so the hills, sky and Start menu read as Windows XP.
declare -A SHOT_GEOM=(
    [winxp]="560 70 620 380|1240 330 600 420"
)

# ------------------------------------------------------------- theme shots
SITE="${SITE_OVERRIDE:-$PROJECT_ROOT/website/assets/themes}"
guest_root <<'EOS'
cat > /usr/local/bin/spaced-shot-fastfetch <<'EOT'
#!/bin/bash
clear
fastfetch
exec bash
EOT
chmod 755 /usr/local/bin/spaced-shot-fastfetch
# Switch as Appearance does: it sets the icons, the pointer, the window frames
# and the GTK theme that the theme's index.theme names; the theme monitor then
# applies the rest. With the GTK theme alone, every shot kept the icons and the
# frames of Spaced Clear.
cat > /usr/local/bin/spaced-shot-theme <<'EOT'
#!/bin/sh
gtk=$(python3 -c 'import json, sys; print(next(t["gtk_theme"] for t in json.load(open("/usr/share/spaced-themes/themes.json"))["themes"] if t["id"] == sys.argv[1]))' "$1") || exit 1
meta() { sed -n "s/^$1=//p" "/usr/share/themes/$gtk/index.theme" | head -n1; }
icons=$(meta IconTheme) && [ -d "/usr/share/icons/$icons" ] || exit 1
gsettings set org.mate.interface icon-theme "$icons"
gsettings set org.mate.peripherals-mouse cursor-theme "$(meta CursorTheme)"
gsettings set org.mate.Marco.general theme "$(meta MetacityTheme)"
gsettings set org.mate.interface gtk-theme "$gtk"
i=0
while [ $i -lt 30 ]; do
    [ "$(cat "$HOME/.config/spaced/applied-theme" 2>/dev/null)" = "$1" ] && exit 0
    sleep 1
    i=$((i + 1))
done
exec spaced-switch-theme "$1"
EOT
chmod 755 /usr/local/bin/spaced-shot-theme
# The menu is open when a Brisk window wider than the panel button is shown.
cat > /usr/local/bin/spaced-shot-menu-open <<'EOT'
#!/bin/sh
for w in $(xdotool search --onlyvisible --class Brisk-menu 2>/dev/null); do
    width=$(xdotool getwindowgeometry --shell "$w" | sed -n 's/^WIDTH=//p')
    [ "${width:-0}" -ge 300 ] && exit 0
done
exit 1
EOT
chmod 755 /usr/local/bin/spaced-shot-menu-open
# Screenshot VM only: admin tools (GPU Manager, Window Manager) open with
# their rights instead of a password prompt. The VM is discarded afterwards.
cat > /etc/polkit-1/rules.d/00-spaced-shots.rules <<'EOT'
polkit.addRule(function (action, subject) {
    if (subject.user == "user") return polkit.Result.YES;
});
EOT
EOS
if [ -n "${SPACED_SHOTS_DATE:-}" ]; then
    root_cmd "pkill chronyd; sleep 1; date -s '$SPACED_SHOTS_DATE'" >/dev/null && info "the VM's clock says $SPACED_SHOTS_DATE"
fi
for id in "${THEMES[@]}"; do
    close_windows
    # A menu left open by the previous theme would show in this shot.
    gui_cmd "spaced-shot-menu-open" >/dev/null 2>&1 && gui_cmd "xdotool key Escape" >/dev/null 2>&1
    gui_cmd "spaced-shot-theme $id" >/dev/null 2>&1 || { fail "$id: theme switch"; continue; }
    sleep 10
    [ -z "${SPACED_SHOTS_DEBUG:-}" ] || gui_cmd "$SPACED_SHOTS_DEBUG" 2>&1 | sed "s/^/DEBUG $id: /"
    if [ -n "${SPACED_SHOTS_MENU:-}" ]; then
        # The application menu, opened by its hot key (Super), over the desktop.
        open_menu || fail "$id: the menu opened"
    else
    launch_as_user "caja --no-desktop /home/user" >/dev/null
    CAJA_ID=$(wait_class caja.Caja 30) || CAJA_ID=''
    if [ -n "${SHOT_APP[$id]:-}" ]; then
        before=$(gui_cmd "wmctrl -l" 2>/dev/null | awk '{print $1}')
        launch_as_user "${SHOT_APP[$id]}" >/dev/null
        TERM_ID=$(wait_new_window "$before" 40) || TERM_ID=''
        app_name="${SHOT_APP[$id]%% *}"
    else
        launch_as_user "mate-terminal -e /usr/local/bin/spaced-shot-fastfetch" >/dev/null
        TERM_ID=$(wait_class mate-terminal.Mate-terminal 30) || TERM_ID=''
        app_name=terminal
    fi
    if [ -z "$CAJA_ID" ] || [ -z "$TERM_ID" ]; then
        fail "$id: Caja and $app_name opened"
        continue
    fi
    if [ -n "${SHOT_GEOM[$id]:-}" ]; then
        # shellcheck disable=SC2086  # four numbers each
        move_window "$CAJA_ID" ${SHOT_GEOM[$id]%%|*}
        # shellcheck disable=SC2086
        move_window "$TERM_ID" ${SHOT_GEOM[$id]#*|}
    else
    move_window "$CAJA_ID" 470 60 900 520
    if [ "$app_name" = terminal ]; then
        move_window "$TERM_ID" 700 350 860 500
    else
        move_window "$TERM_ID" 820 300 -1 -1  # the app keeps its own size
    fi
    fi
    gui_cmd "xdotool windowactivate --sync $TERM_ID" >/dev/null 2>&1 || true
    sleep 4
    # Windows and Mint themes are shown with their Brhysk menu open (rhY).
    case " ${SPACED_SHOTS_MENU_THEMES:-win311 winxp win7 win7-aero-dark win11-light win11-dark mint} " in
        *" $id "*) open_menu || fail "$id: the menu opened" ;;
    esac
    fi
    ppm="$OUT/theme-$id.ppm"
    capture_screen "$ppm"
    if python3 - "$ppm" "$SITE/theme-$id.webp" "$XRES" "$YRES" <<'PY'
import sys
from PIL import Image, ImageStat
src, dst, w, h = sys.argv[1], sys.argv[2], int(sys.argv[3]), int(sys.argv[4])
im = Image.open(src).convert('RGB')
assert im.size == (w, h), im.size
assert max(ImageStat.Stat(im).stddev) > 10, 'flat frame'
# The website shows every theme at 1600x900; the VM's screen has no such mode.
im.resize((1600, 900), Image.LANCZOS).save(dst, 'WEBP', quality=85, method=6)
im.save(dst[:-5] + '.png')
PY
    then
        pass "$id: website/assets/themes/theme-$id.webp"
    else
        fail "$id: screenshot"
    fi
    rm -f "$ppm"
done
echo "RESULT: $([ "$FAILED" -eq 0 ] && echo PASS || echo FAIL) passed=$PASSED failed=$FAILED"
[ "$FAILED" -eq 0 ]
