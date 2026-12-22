#!/usr/bin/env bash
# Photograph a whole Spaced desktop with one theme: real Compiz with Spaced's own settings, the theme's panel, Caja in the
# background and Pluma in front, on a virtual screen of any size. Never touches the real desktop.
# Usage: scripts/render-desktop-live.sh THEME-ID OUT.png [WIDTH HEIGHT [SCALE]]     (default 1920 1080 1)
#   BLUR=0   as on weak built-in graphics, where Spaced leaves blur off
#   DEBUG=1  print the session's log
set -euo pipefail
export THEME_ID=${1:?theme id from themes.json} OUT=${2:?output file} W=${3:-1920} H=${4:-1080} SCALE=${5:-1} BLUR=${BLUR:-1}
repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export OVERLAY="$repo_root/overlays" SHARE="$repo_root/overlays/usr/share"
eval "$(python3 - "$SHARE" "$THEME_ID" <<'PY'
import json, re, shlex, sys
share, theme_id = sys.argv[1:]
theme = next(t for t in json.load(open(share + "/spaced-themes/themes.json"))["themes"] if t["id"] == theme_id)
meta = open(f"{share}/themes/{theme['gtk_theme']}/index.theme").read()
color = theme.get("panel_color", "#2f2f2f").lstrip("#")
rgb = ",".join(str(int(color[i:i + 2], 16)) for i in (0, 2, 4))
values = {"THEME": theme["gtk_theme"], "LAYOUT": theme["panel_layout"],
          "WALLPAPER": share + theme["wallpaper"].split("/usr/share")[1],
          "ICONS": re.search(r"^IconTheme=(.+)$", meta, re.M).group(1),
          "BUTTON_LAYOUT": theme.get("button_layout", "menu:minimize,maximize,close"),
          "PANEL_COLOR": f"rgba({rgb},{theme.get('panel_opacity', 65535) / 65535:.3f})" if "panel_color" in theme else ""}
for name, value in values.items():
    print(f"export {name}={shlex.quote(value)}")
PY
)"
SCRATCH="$(mktemp -d /tmp/spaced-desktop-live.XXXXXX)"
trap 'sleep 1; rm -rf "/tmp/spaced-desktop-live.${SCRATCH##*.}"' EXIT
HOME=$SCRATCH
export HOME XDG_RUNTIME_DIR="$HOME/.run" XDG_DATA_DIRS="$SHARE:/usr/local/share:/usr/share" GSETTINGS_BACKEND=keyfile \
    LIBGL_ALWAYS_SOFTWARE=1 GDK_BACKEND=x11 NO_AT_BRIDGE=1 XDG_CURRENT_DESKTOP=MATE DESKTOP_SESSION=mate GDK_SCALE=$SCALE
unset DBUS_SESSION_BUS_ADDRESS XDG_CONFIG_HOME XDG_DATA_HOME XDG_STATE_HOME XDG_CACHE_HOME WAYLAND_DISPLAY SESSION_MANAGER
mkdir -m 700 "$XDG_RUNTIME_DIR"
# The volume applet would leave a sound server running after the session.
export PULSE_CLIENTCONFIG="$HOME/.pulse-client.conf"
echo "autospawn = no" > "$PULSE_CLIENTCONFIG"
mkdir -p "$HOME/.themes" "$HOME/.config/gtk-3.0" "$HOME/.config/spaced" "$HOME/Documents" "$HOME/Music" "$HOME/Pictures" "$HOME/Videos"
if [ "$SCALE" -ge 2 ]; then
    python3 -B "$OVERLAY/usr/lib/spaced-linux/spaced-window-frame-scale" --scale "$SCALE" --themes "$SHARE/themes" \
        --assets "$SHARE/spaced-themes/hidpi-2x" --home "$HOME" --export-root "$HOME/none"
else
    cp -r "$SHARE/themes/." "$HOME/.themes/"
fi
printf '[Settings]\ngtk-theme-name=%s\ngtk-icon-theme-name=%s\n' "$THEME" "$ICONS" > "$HOME/.config/gtk-3.0/settings.ini"
cp -r "$OVERLAY/etc/skel/.config/compiz" "$HOME/.config/"
# Spaced's own Compiz settings, less the cube (slow in software) and the installed decorator (this one runs its own).
sed -i -E '/^as_active_plugins/s/(cube|3d|rotate|firepaint|commands|ezoom);//g; s/^(as_command) = spaced-window-decorator/\1 = true/' \
    "$HOME/.config/compiz/compizconfig/Default.ini"
[ "$BLUR" = 0 ] || touch "$HOME/.config/spaced/hyprland-force-blur"
printf 'Spaced Linux\n\nEverything in its place.\n' > "$HOME/Documents/Welcome.txt"
cat > "$HOME/.wallpaper.py" <<'PY'
import os, gi
gi.require_version("Gtk", "3.0"); gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GdkPixbuf, Gtk
width, height, scale = (int(os.environ[name]) for name in ("W", "H", "SCALE"))
w = Gtk.Window(); w.set_type_hint(Gdk.WindowTypeHint.DESKTOP); w.set_decorated(False)
w.set_default_size(width // scale, height // scale); w.move(0, 0)
picture = GdkPixbuf.Pixbuf.new_from_file(os.environ["HOME"] + "/.wallpaper.png")
w.add(Gtk.Image.new_from_surface(Gdk.cairo_surface_create_from_pixbuf(picture, scale, None))); w.show_all(); Gtk.main()
PY
cat > "$HOME/.session.sh" <<'SH'
gsettings set org.mate.Marco.general theme "$THEME"
gsettings set org.mate.interface gtk-theme "$THEME"
gsettings set org.mate.interface icon-theme "$ICONS"
gsettings set org.mate.interface window-scaling-factor "$SCALE"
gsettings set org.mate.Marco.general button-layout "$BUTTON_LAYOUT"
gsettings set org.compiz-0.gwd use-marco-theme true
convert "$WALLPAPER" -resize "${W}x${H}^" -gravity center -extent "${W}x${H}" "$HOME/.wallpaper.png"
python3 -B "$OVERLAY/usr/local/bin/spaced-theme-opacity" "$THEME_ID"
export GTK_THEME=$THEME
python3 "$HOME/.wallpaper.py" &
GDK_SCALE=1 compiz --replace ccp &
sleep 4
GDK_SCALE=1 GTK_THEME= GDK_DPI_SCALE=$SCALE gtk-window-decorator --replace &
sleep 2
(mate-panel --layout "$LAYOUT" --reset; exec mate-panel --replace) &
sleep 9
for panel in $(gsettings get org.mate.panel toplevel-id-list | tr -d "[],'"); do
    schema="org.mate.panel.toplevel.background:/org/mate/panel/toplevels/$panel/background/"
    if [ -n "$PANEL_COLOR" ]; then
        gsettings set "$schema" type color
        gsettings set "$schema" color "$PANEL_COLOR"
    else
        gsettings set "$schema" type none
    fi
done
caja --no-desktop --geometry "$((W * 45 / 100 / SCALE))x$((H / 2 / SCALE))+$((W * 6 / 100 / SCALE))+$((H * 9 / 100 / SCALE))" "$HOME" &
sleep 4
pluma "$HOME/Documents/Welcome.txt" &
sleep 5
wmctrl -r Welcome -e "0,$((W * 46 / 100)),$((H * 30 / 100)),$((W * 45 / 100)),$((H / 2))"
sleep 4
import -window root "$OUT"
gsettings list-recursively org.compiz-0.gwd
kill $(jobs -p)
SH
timeout 120 xvfb-run -a -s "-screen 0 ${W}x${H}x24 +extension GLX +extension Composite" \
    dbus-run-session -- bash "$HOME/.session.sh" > "$HOME/.log" 2>&1 || true
[ -z "${DEBUG:-}" ] || cat "$HOME/.log" >&2
[ -s "$OUT" ] || { tail -20 "$HOME/.log" >&2; exit 1; }
echo "wrote $OUT"
