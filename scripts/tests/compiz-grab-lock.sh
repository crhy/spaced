#!/usr/bin/env bash
# Does the keyboard come back when a theme changes while the cube turns? Before patches/compiz/0010 Compiz reloaded
# its plugins in the middle of the turn and kept the keyboard and the mouse for ever. Runs on a virtual screen
# and never touches the real desktop. Exits 1 if the input stays locked or the change is lost.
# Usage: scripts/tests/compiz-grab-lock.sh [compiz binary]     (default: the installed one)
set -euo pipefail
repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
export COMPIZ="${1:-compiz}" WORK
WORK="$(mktemp -d /tmp/spaced-grab-lock.XXXXXX)"
trap 'rm -rf "$WORK"' EXIT
mkdir -p "$WORK/home/.config"
cp -r "$repo_root/overlays/etc/skel/.config/compiz" "$WORK/home/.config/"
sed -i -E 's/^(as_command) = spaced-window-decorator/\1 = true/' "$WORK/home/.config/compiz/compizconfig/Default.ini"

cat > "$WORK/input.py" <<'P'
"""Prints "free" when another program can take the keyboard and the pointer, otherwise "locked"."""
import ctypes as C
x = C.CDLL('libX11.so.6')
x.XOpenDisplay.restype = C.c_void_p
d = C.c_void_p(x.XOpenDisplay(None))
root, now = C.c_ulong(x.XDefaultRootWindow(d)), C.c_ulong(0)
keyboard = x.XGrabKeyboard(d, root, 0, 1, 1, now)
pointer = x.XGrabPointer(d, root, 0, 0, 1, 1, now, now, now)
x.XCloseDisplay(d)
print('locked' if keyboard or pointer else 'free')
P

cat > "$WORK/session.sh" <<'S'
turn() { xdotool mousemove 400 300 keydown ctrl keydown alt mousedown 1; sleep .4; xdotool mousemove 480 320; sleep 1; }
release() { xdotool mouseup 1 keyup alt keyup ctrl; sleep 3; }
failed=0
expect() {  # what, expected, found
    if [ "$2" = "$3" ]; then echo "ok    $1: $3"; else echo "FAIL  $1: $3, expected $2"; failed=1; fi
}
input() { python3 -I "$WORK/input.py"; }
blur() { if grep -q '/libblur\.so' "/proc/$compiz/maps"; then echo loaded; else echo absent; fi; }

"$COMPIZ" --replace ccp > "$WORK/compiz.log" 2>&1 & compiz=$!
sleep 7
expect "input at the start" free "$(input)"
expect "the blur plugin at the start" absent "$(blur)"
turn
expect "input while the cube turns" locked "$(input)"
python3 -c "
import compizconfig
context = compizconfig.Context()
context.Plugins['blur'].Enabled = True
context.Write()"
sleep 3
release
expect "input after letting go" free "$(input)"
expect "the blur plugin after letting go" loaded "$(blur)"
turn
expect "input while the cube turns again" locked "$(input)"
release
expect "input at the end" free "$(input)"
kill "$compiz"
exit "$failed"
S
env -u DBUS_SESSION_BUS_ADDRESS -u XDG_CONFIG_HOME -u SESSION_MANAGER HOME="$WORK/home" GSETTINGS_BACKEND=memory \
    LIBGL_ALWAYS_SOFTWARE=1 NO_AT_BRIDGE=1 timeout 60 xvfb-run -a -s "-screen 0 1000x700x24 +extension GLX +extension Composite" \
    dbus-run-session -- bash "$WORK/session.sh"
