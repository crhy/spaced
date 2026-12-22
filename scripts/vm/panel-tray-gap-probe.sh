#!/usr/bin/env bash
# panel-tray-gap-probe.sh — measure the gap between the volume applet and the
# notification-area (tray) on a headless mate-panel for a Spaced layout.
#
# Usage: panel-tray-gap-probe.sh <layout-name>
#
# Starts Xvfb, a private D-Bus session, a private PulseAudio with a null sink
# and an isolated dconf database, loads the named Spaced layout into a fresh
# mate-panel profile, registers one tray icon in the notification area, then
# prints the end-group slot geometry and the gaps between the icons:
#
#   SLOT volume x=<x> w=<w>
#   SLOT tray x=<x> w=<w>
#   SLOT clock x=<x> w=<w>          (when the slot is found)
#   SLOT show-desktop x=<x> w=<w>   (when the slot is found)
#   GAP <n>      (horizontal distance between the volume and tray slot icons,
#                 whichever order they sit in; 0 means the icons are flush)
#   GAP_END <n>  (the widest gap between two neighbouring end-group icons;
#                 pairs more than 40 px apart are not neighbours - a centred
#                 clock leaves the end group - and are skipped; 0 means every
#                 neighbouring pair is flush)
#
# The layout file is taken from overlays/usr/share/mate-panel/layouts when it
# exists there, otherwise from /usr/share/mate-panel/layouts. The probe never
# touches the user's real dconf database or X session: everything runs under
# Xvfb with XDG_CONFIG_HOME pointing at a throwaway directory.
#
# Exit status: 0 on a measurement, 2 with a SKIP line when the probe cannot
# run (missing Xvfb, mate-panel, xwininfo, dbus-run-session, gsettings, python3-gi or
# pulseaudio), 1 when the panel came up but the slots could not be found.
# Set PANEL_TRAY_GAP_DEBUG=1 to keep the throwaway work directory and logs.
set -u

layout_name=${1:-}
if [ -z "$layout_name" ]; then
    echo "usage: ${0##*/} <layout-name>" >&2
    exit 2
fi

repo_root=$(CDPATH='' cd -- "$(dirname -- "$0")/../.." && pwd)

layout_file="$repo_root/overlays/usr/share/mate-panel/layouts/$layout_name.layout"
if [ ! -f "$layout_file" ]; then
    layout_file="/usr/share/mate-panel/layouts/$layout_name.layout"
fi
if [ ! -f "$layout_file" ]; then
    echo "SKIP: no layout file for '$layout_name'"
    exit 2
fi

for tool in Xvfb mate-panel xwininfo dbus-run-session gsettings python3 pulseaudio; do
    command -v "$tool" >/dev/null 2>&1 || { echo "SKIP: $tool is not installed"; exit 2; }
done
if ! python3 -c 'import gi' >/dev/null 2>&1; then
    echo "SKIP: python3-gi is not installed"
    exit 2
fi

work=$(mktemp -d) || { echo "SKIP: cannot create a work directory"; exit 2; }

cleanup() {
    [ -n "${icon_pid:-}" ] && kill "$icon_pid" 2>/dev/null
    [ -n "${panel_pid:-}" ] && kill "$panel_pid" 2>/dev/null
    [ -n "${xvfb_pid:-}" ] && kill "$xvfb_pid" 2>/dev/null
    if [ -n "${pa_pid:-}" ]; then
        kill "$pa_pid" 2>/dev/null
        kill -9 "$pa_pid" 2>/dev/null
    fi
    if [ "${PANEL_TRAY_GAP_DEBUG:-0}" != 1 ]; then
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

Xvfb "$display" -screen 0 1920x1080x24 -nolisten tcp >"$work/xvfb.log" 2>&1 &
xvfb_pid=$!

# The volume applet only renders at its real width when an audio server is
# reachable; without one it collapses to a 1 px stub and the panel shows a gap
# that is not the layout's fault. Give the probe a private PulseAudio with a
# null sink under a private XDG_RUNTIME_DIR - the recipe of
# tests/test_sound_manager_live.py - so the measurement reflects the shipped
# desktop (which always has a sound server) and never the host's session. The
# distro's default.pa loads module-native-protocol-unix too; the socket it
# binds there is the one connected to, and the duplicate --file load fails
# EADDRINUSE in the log, harmlessly.
mkdir -p "$work/run"
chmod 700 "$work/run"
cat >"$work/pulse.pa" <<'PA'
load-module module-native-protocol-unix
load-module module-null-sink sink_name=probe-speakers sink_properties=device.description=Probe-Speakers
PA
env -u DBUS_SESSION_BUS_ADDRESS XDG_RUNTIME_DIR="$work/run" pulseaudio \
    --file="$work/pulse.pa" --exit-idle-time=-1 --disallow-exit \
    --log-target=file:"$work/pulseaudio.log" --log-level=err \
    </dev/null >/dev/null 2>&1 &
pa_pid=$!
for _ in $(seq 1 60); do
    [ -S "$work/run/pulse/native" ] && break
    sleep 0.25
done
if [ ! -S "$work/run/pulse/native" ]; then
    echo "SKIP: the private PulseAudio did not come up"
    tail -5 "$work/pulseaudio.log" 2>/dev/null
    exit 2
fi
# The client cookie lives under XDG_CONFIG_HOME (already a throwaway directory
# here), so the applet and the private server agree on it without touching the
# host's $HOME.
export PULSE_SERVER="unix:$work/run/pulse/native"
export XDG_RUNTIME_DIR="$work/run"

cat >"$work/tray-icon.py" <<'PY'
import gi

gi.require_version("Gtk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import Gtk, GdkPixbuf

# A solid 24x24 item so the notification area owns one 24 px tray child.
w = h = 24
pixels = bytes([0x7F, 0x7F, 0x86, 0xFF]) * w * h
pixbuf = GdkPixbuf.Pixbuf.new_from_data(
    pixels, GdkPixbuf.Colorspace.RGB, True, 8, w, h, w * 4)

icon = Gtk.StatusIcon()
icon.set_from_pixbuf(pixbuf)
icon.set_tooltip_text("panel-tray-gap-probe")
icon.set_visible(True)
Gtk.main()
PY

dbus-run-session -- bash -s "$layout_file" "$work" <<'INNER'
set -u
layout_file=$1
work=$2

inner_cleanup() {
    [ -n "${icon_pid:-}" ] && kill "$icon_pid" 2>/dev/null
    [ -n "${panel_pid:-}" ] && kill "$panel_pid" 2>/dev/null
}
trap inner_cleanup EXIT

get_tree() { xwininfo -root -tree 2>/dev/null; }

# Capture only the descendants of the panel window. xwininfo indents every
# top-level window by 5 spaces, so the panel line is identified by name and
# its descendants are the following lines indented deeper than it. This
# excludes the small top-level applet placeholder windows.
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

# Print "<abs-x> <width>" for the first descendant window whose name matches.
slot_geom() {
    local name=$1
    grep "\"$name\"" <<<"$(panel_descendants)" | head -1 | awk '{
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

# Print "<abs-x> <width>" of the rightmost descendant window whose quoted name
# matches the extended regex.  The show-desktop slot needs this: the window
# list shares the Wnck name and sits at the other end of the panel.
slot_geom_rightmost() {
    local pattern=$1
    panel_descendants | grep -E "\"($pattern)\"" | awk '{
        x = ""; w = ""
        for (i = 1; i <= NF; i++) {
            if ($i ~ /^[0-9]+x[0-9]+\+[0-9]+\+[0-9]+$/) {
                split($i, g, /[x+]/); w = g[1]
            }
            if ($i ~ /^\+[0-9]+\+[0-9]+$/) {
                split($i, p, /[+]/); x = p[2]
            }
        }
        if (x != "" && (best == "" || x + 0 >= best + 0)) { best = x; bestw = w }
    } END { if (best != "") print best, bestw }'
}

# A fresh profile is built from the layout when the dconf database is empty.
gsettings set org.mate.panel default-layout "$layout_file"

mate-panel >"$work/mate-panel.log" 2>&1 &
panel_pid=$!

# Wait for the panel window and for both applets to be embedded in it.
for _ in $(seq 1 60); do
    tree=$(get_tree)
    if grep -qE '"(Top|Bottom|Left|Right) Panel"' <<<"$tree" &&
       grep -q 'mate-volume-control-applet' <<<"$(panel_descendants)" &&
       grep -q 'notification-area-applet' <<<"$(panel_descendants)"; then
        break
    fi
    sleep 0.5
done

# Register one tray icon so the notification area owns a real 24 px item.
python3 "$work/tray-icon.py" >"$work/tray-icon.log" 2>&1 &
icon_pid=$!

# Wait for the tray to actually show the icon (width grows past the 1 px empty
# slot), then let the panel settle.
for _ in $(seq 1 40); do
    tray_geom=$(slot_geom notification-area-applet)
    tray_w=$(awk '{print $2}' <<<"$tray_geom")
    if [ -n "$tray_w" ] && [ "$tray_w" -ge 20 ]; then
        break
    fi
    sleep 0.5
done
# The volume applet is still probing for an audio server and renders a
# different width depending on the result, and the panel can still be
# relaying out, so a fixed wait can measure an intermediate state. Sample the
# end-group geometry until it stops changing, so the measurement below is of
# the settled panel.
settle_prev=
for _ in $(seq 1 40); do
    sleep 0.5
    settle_now="$(slot_geom mate-volume-control-applet)|$(slot_geom notification-area-applet)|$(slot_geom_rightmost 'Clock-applet|clock-applet')|$(slot_geom_rightmost 'wnck-applet|Wnck-applet|show-desktop|ShowDesktop')"
    if [ "$settle_now" = "$settle_prev" ]; then
        break
    fi
    settle_prev=$settle_now
done

vol_geom=$(slot_geom mate-volume-control-applet)
tray_geom=$(slot_geom notification-area-applet)

if [ -z "$vol_geom" ] || [ -z "$tray_geom" ] ||
   [ -z "$(awk '{print $1}' <<<"$vol_geom")" ] ||
   [ -z "$(awk '{print $1}' <<<"$tray_geom")" ]; then
    echo "ERROR: volume or tray slot not found under the panel window"
    echo "--- xwininfo tree ---"
    get_tree
    echo "--- mate-panel.log ---"
    cat "$work/mate-panel.log" 2>/dev/null
    echo "--- tray-icon.log ---"
    cat "$work/tray-icon.log" 2>/dev/null
    exit 1
fi

read -r vol_x vol_w <<<"$vol_geom"
read -r tray_x tray_w <<<"$tray_geom"

# Distance between the two icons regardless of which sits left of the other;
# negative when the slots overlap. 0 means flush.
gap=$((tray_x - vol_x - vol_w))
if [ "$gap" -lt 0 ]; then
    gap=$((vol_x - tray_x - tray_w))
fi

clock_geom=$(slot_geom_rightmost 'Clock-applet|clock-applet')
show_geom=$(slot_geom_rightmost 'wnck-applet|Wnck-applet|show-desktop|ShowDesktop')

if [ "${PANEL_TRAY_GAP_DEBUG:-0}" = 1 ]; then
    echo "--- raw panel subtree (debug) ---" >&2
    panel_descendants >&2
    echo "--- all applet slots under the panel (debug) ---" >&2
    panel_descendants | grep -o '"[A-Za-z-]*applet"' | tr -d '"' | sort -u |
        while read -r name; do
            g=$(slot_geom "$name")
            [ -n "$(awk '{print $1}' <<<"$g")" ] && echo "  $name x=$(awk '{print $1}' <<<"$g") w=$(awk '{print $2}' <<<"$g")" >&2
        done
    echo "--- dconf object settings (debug) ---" >&2
    for obj in notification-area volume-control-applet clock show-desktop window-list brisk-menu; do
        path="org.mate.panel.object:/org/mate/panel/objects/$obj/"
        echo "  $obj position=$(gsettings get "$path" position 2>/dev/null) rel=$(gsettings get "$path" relative-to-edge 2>/dev/null) stick=$(gsettings get "$path" panel-right-stick 2>/dev/null)" >&2
    done
fi

# The widest gap between two neighbouring end-group icons.  Pairs further
# apart than 40 px are not neighbours (a centred clock leaves the end group)
# and are skipped, so GAP_END stays 0 while the clock is centred.
end_slots=""
for geom in "$vol_geom" "$tray_geom" "$clock_geom" "$show_geom"; do
    [ -n "$(awk '{print $1}' <<<"$geom")" ] && end_slots="${end_slots}${geom}
"
done
gap_end=$(sort -n <<<"$end_slots" | awk '
    {
        if (NR > 1) {
            g = $1 - (prev_x + prev_w)
            if (g >= 0 && g <= 40 && g > max) max = g
        }
        prev_x = $1; prev_w = $2
    }
    END { print max + 0 }')

echo "SLOT volume x=$vol_x w=$vol_w"
echo "SLOT tray x=$tray_x w=$tray_w"
[ -n "$(awk '{print $1}' <<<"$clock_geom")" ] && echo "SLOT clock x=$(awk '{print $1}' <<<"$clock_geom") w=$(awk '{print $2}' <<<"$clock_geom")"
[ -n "$(awk '{print $1}' <<<"$show_geom")" ] && echo "SLOT show-desktop x=$(awk '{print $1}' <<<"$show_geom") w=$(awk '{print $2}' <<<"$show_geom")"
echo "GAP $gap"
echo "GAP_END $gap_end"

kill "$icon_pid" 2>/dev/null
kill "$panel_pid" 2>/dev/null
INNER