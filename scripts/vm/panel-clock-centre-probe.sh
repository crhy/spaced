#!/usr/bin/env bash
# panel-clock-centre-probe.sh — measure how far the Hyprland theme's clock
# sits from the centre of the panel at a given screen width (#473).
#
# Usage: panel-clock-centre-probe.sh [width]
#
# Starts Xvfb at the requested width (1920 by default), a private D-Bus
# session and an isolated dconf database, loads the Hyprland layout into a
# fresh mate-panel profile, then prints where the clock landed relative to
# the panel centre:
#
#   PANEL  x=<x> w=<w>
#   CLOCK  x=<x> w=<w>
#   CENTER_OFFSET <n>   (clock centre minus panel centre in px; 0 means the
#                        clock is centred, negative left of centre)
#
# The probe never touches the user's real dconf database or X session:
# everything runs under Xvfb with XDG_CONFIG_HOME pointing at a throwaway
# directory. Exit status: 0 on a measurement, 2 with a SKIP line when the
# probe cannot run, 1 when the panel or clock could not be found.
# Set PANEL_CLOCK_DEBUG=1 to keep the throwaway work directory and logs.
set -u

width=${1:-1920}
case "$width" in
    ''|*[!0-9]*) echo "usage: ${0##*/} [width]" >&2; exit 2 ;;
esac

repo_root=$(CDPATH='' cd -- "$(dirname -- "$0")/../.." && pwd)
layout_file="$repo_root/overlays/usr/share/mate-panel/layouts/spaced-hyprland.layout"
if [ ! -f "$layout_file" ]; then
    echo "SKIP: no Hyprland layout file"
    exit 2
fi

for tool in Xvfb mate-panel xwininfo dbus-run-session gsettings; do
    command -v "$tool" >/dev/null 2>&1 || { echo "SKIP: $tool is not installed"; exit 2; }
done

work=$(mktemp -d) || { echo "SKIP: cannot create a work directory"; exit 2; }

cleanup() {
    [ -n "${panel_pid:-}" ] && kill "$panel_pid" 2>/dev/null
    [ -n "${xvfb_pid:-}" ] && kill "$xvfb_pid" 2>/dev/null
    if [ "${PANEL_CLOCK_DEBUG:-0}" != 1 ]; then
        rm -rf "$work"
    else
        echo "debug work dir kept: $work" >&2
    fi
}
trap cleanup EXIT

export XDG_CONFIG_HOME="$work/config"
mkdir -p "$XDG_CONFIG_HOME"

display=
for n in 95 96 97 98 99; do
    if ! xwininfo -display ":$n" -root >/dev/null 2>&1; then
        display=":$n"
        break
    fi
done
if [ -z "$display" ]; then
    echo "SKIP: no free X display (tried :95-:99)"
    exit 2
fi
export DISPLAY="$display"

Xvfb "$display" -screen 0 "${width}x1080x24" -nolisten tcp >"$work/xvfb.log" 2>&1 &
xvfb_pid=$!

dbus-run-session -- bash -s "$layout_file" "$work" <<'INNER'
set -u
layout_file=$1
work=$2

inner_cleanup() {
    [ -n "${panel_pid:-}" ] && kill "$panel_pid" 2>/dev/null
}
trap inner_cleanup EXIT

get_tree() { xwininfo -root -tree 2>/dev/null; }

# Only the descendants of the panel window: applet placeholder windows float
# at 10x10+10+10 outside the panel and would poison a whole-tree match.
panel_descendants() {
    awk '
        {
            line = $0
            match(line, /^ */); indent = RLENGTH
            if (line ~ /"(Top|Bottom|Left|Right) Panel"/) { in_panel = 1; panel_indent = indent; next }
            if (in_panel) {
                if (indent > panel_indent) print
                else in_panel = 0
            }
        }
    ' <<<"$(get_tree)"
}

# "<abs-x> <width>" of the first window whose quoted name matches, searched
# where $2 points: the panel descendants or the whole tree.
win_geom() {
    local name=$1 source=$2
    grep "\"$name\"" <<<"$source" | head -1 | awk '{
        for (i = 1; i <= NF; i++) {
            if ($i ~ /^[0-9]+x[0-9]+\+[0-9]+\+[0-9]+$/) {
                split($i, g, /[x+]/); w = g[1]
            }
            if ($i ~ /^\+[0-9]+\+[0-9]+$/) {
                split($i, p, /[+]/); x = p[2]
            }
        }
        print x, w
    }'
}

# A fresh profile is built from the layout when the dconf database is empty.
gsettings set org.mate.panel default-layout "$layout_file"

mate-panel >"$work/mate-panel.log" 2>&1 &
panel_pid=$!

for _ in $(seq 1 60); do
    tree=$(get_tree)
    descendants=$(panel_descendants)
    if grep -qE '"(Top|Bottom|Left|Right) Panel"' <<<"$tree" &&
       grep -q 'clock-applet' <<<"$descendants"; then
        break
    fi
    sleep 0.5
done
sleep 2

panel_geom=$(win_geom "Top Panel" "$(get_tree)")
[ -z "$(awk '{print $1}' <<<"$panel_geom")" ] &&
    panel_geom=$(win_geom "Bottom Panel" "$(get_tree)")
clock_geom=$(win_geom "clock-applet" "$descendants")
[ -z "$clock_geom" ] && clock_geom=$(win_geom "Clock-applet" "$descendants")

if [ -z "$(awk '{print $1}' <<<"$panel_geom")" ] ||
   [ -z "$(awk '{print $1}' <<<"$clock_geom")" ]; then
    echo "ERROR: panel or clock window not found"
    get_tree
    cat "$work/mate-panel.log" 2>/dev/null
    exit 1
fi

read -r panel_x panel_w <<<"$panel_geom"
read -r clock_x clock_w <<<"$clock_geom"

offset=$((clock_x + clock_w / 2 - panel_x - panel_w / 2))

echo "PANEL x=$panel_x w=$panel_w"
echo "CLOCK x=$clock_x w=$clock_w"
echo "CENTER_OFFSET $offset"

kill "$panel_pid" 2>/dev/null
INNER