#!/usr/bin/env bash
# Photograph a theme's window frame as users see it: real Compiz and gtk-window-decorator on a virtual screen, over the
# theme's own wallpaper, at 1x or HiDPI 2x. Never touches the real desktop. See docs/THEME-POLISH.md.
# Usage: scripts/render-frame-live.sh THEME OUT.png [1|2]
#   ACTIVE=0.64 INACTIVE=0.40   frame opacity; the values each theme gets are in spaced-theme-opacity
#   HOVER="X Y"                 put the pointer there first, for the hover state of a button
set -euo pipefail
export THEME=${1:?theme name} OUT=${2:?output file} SCALE=${3:-1} ACTIVE=${ACTIVE:-0.64} INACTIVE=${INACTIVE:-0.40} HOVER=${HOVER:-}
repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export SHARE="$repo_root/overlays/usr/share" W=$((960 * SCALE)) H=$((420 * SCALE))
WALLPAPER="$SHARE/$(python3 -c '
import json, sys
print(next(t["wallpaper"] for t in json.load(open(sys.argv[1]))["themes"] if t["gtk_theme"] == sys.argv[2]).split("/share/")[1])
' "$SHARE/spaced-themes/themes.json" "$THEME")"
export WALLPAPER
HOME="$(mktemp -d "${TMPDIR:-/tmp}/spaced-frame-live.XXXXXX")"
export HOME XDG_RUNTIME_DIR="$HOME/run" XDG_DATA_DIRS="$SHARE:/usr/local/share:/usr/share" GSETTINGS_BACKEND=keyfile \
    LIBGL_ALWAYS_SOFTWARE=1 GDK_BACKEND=x11 NO_AT_BRIDGE=1
unset DBUS_SESSION_BUS_ADDRESS XDG_CONFIG_HOME XDG_DATA_HOME WAYLAND_DISPLAY
trap 'rm -rf "$HOME"' EXIT
mkdir -m 700 "$XDG_RUNTIME_DIR"
mkdir -p "$HOME/.themes"
cp -r "$SHARE/themes/." "$HOME/.themes/"
if [ "$SCALE" -ge 2 ]; then
    rm -rf "$HOME/.themes"
    python3 -B "$repo_root/overlays/usr/lib/spaced-linux/spaced-window-frame-scale" --scale "$SCALE" \
        --themes "$SHARE/themes" --assets "$SHARE/spaced-themes/hidpi-2x" --home "$HOME" --export-root "$HOME/none"
fi
cat > "$HOME/windows.py" <<'PY'
import gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk
def window(title, x, y):
    w = Gtk.Window(title=title); w.set_default_size(400, 250); box = Gtk.Box(orientation=1); menu = Gtk.MenuBar()
    for label in ("File", "Edit", "View", "Go", "Help"): menu.append(Gtk.MenuItem(label=label))
    bar = Gtk.Toolbar()
    for icon in ("go-previous", "go-next", "go-up", "view-refresh", "go-home"): bar.insert(Gtk.ToolButton(icon_name=icon), -1)
    text = Gtk.TextView(); text.get_buffer().set_text("\n   " + title)
    box.pack_start(menu, 0, 0, 0); box.pack_start(bar, 0, 0, 0); box.pack_start(text, 1, 1, 0)
    w.add(box); w.move(x, y); w.show_all(); return w
window("Inactive window", 36, 70); window("Active window", 510, 70).present(); Gtk.main()
PY
cat > "$HOME/wallpaper.py" <<'PY'
import os, gi
gi.require_version("Gtk", "3.0"); gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, Gtk
w = Gtk.Window(); w.set_type_hint(Gdk.WindowTypeHint.DESKTOP); w.set_decorated(False); w.move(0, 0)
w.set_default_size(int(os.environ["W"]), int(os.environ["H"]))
w.add(Gtk.Image.new_from_file(os.environ["HOME"] + "/wallpaper.png")); w.show_all(); Gtk.main()
PY
cat > "$HOME/session.sh" <<'SH'
gsettings set org.mate.Marco.general theme "$THEME"
gsettings set org.mate.interface gtk-theme "$THEME"
gsettings set org.compiz-0.gwd use-marco-theme true
gsettings set org.compiz-0.gwd marco-theme-active-opacity "$ACTIVE"
gsettings set org.compiz-0.gwd marco-theme-opacity "$INACTIVE"
gsettings set org.compiz-0.gwd marco-theme-active-shade-opacity true
gsettings set org.compiz-0.gwd marco-theme-shade-opacity true
convert "$WALLPAPER" -resize "${W}x${H}^" -gravity center -extent "${W}x${H}" "$HOME/wallpaper.png"
python3 "$HOME/wallpaper.py" &
compiz --replace composite opengl decoration resize move place blur &
sleep 3
GDK_DPI_SCALE=$SCALE gtk-window-decorator --replace &
sleep 2
GTK_THEME=$THEME GDK_SCALE=$SCALE python3 "$HOME/windows.py" &
sleep 4
if [ -n "$HOVER" ]; then xdotool mousemove $HOVER; sleep 1; fi
import -window root "$OUT"
kill $(jobs -p)
SH
timeout 90 xvfb-run -a -s "-screen 0 ${W}x${H}x24 +extension GLX +extension Composite" \
    dbus-run-session -- bash "$HOME/session.sh" > "$HOME/log" 2>&1 || true
[ -z "${DEBUG:-}" ] || cat "$HOME/log" >&2
[ -s "$OUT" ] || { tail -20 "$HOME/log" >&2; exit 1; }
echo "wrote $OUT"
