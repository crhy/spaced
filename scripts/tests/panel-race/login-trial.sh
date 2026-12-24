#!/bin/bash
# trial.sh N DELAY [COMPIZ=1] : one "login" on the private display :N.
# Starts a private session bus, Compiz, mate-settings-daemon and mate-panel on
# a 3840x2160 screen, switches to 1920x1080 DELAY seconds later (as bigboy's
# autostart does), waits for the applets, then prints each applet's real
# window width against its place in the panel.  Everything it starts is
# stopped at the end.  Never touches DISPLAY :0.
N=${1:-97}; DELAY=${2:-3}; COMPIZ=${COMPIZ:-1}; MSD=${MSD:-1}
D=$(cd "$(dirname "$0")" && pwd); R=${WORK:-$D/work}; mkdir -p "$R"
export DISPLAY=:$N
[ "$DISPLAY" = ":0" ] && exit 9
H=$R/home$N; RUN=$R/run$N
rm -rf "$H" "$RUN"; mkdir -p "$H/.config" "$H/.cache" "$H/.local/share" "$RUN"; chmod 700 "$RUN"
if [ "${PROFILE:-}" = bigboy ]; then
  mkdir -p "$H/.config/compiz/compizconfig"
  cp "${COMPIZ_PROFILE_DIR:?}/config" "${COMPIZ_PROFILE_DIR:?}/Default.ini" "$H/.config/compiz/compizconfig/"
fi
export HOME=$H XDG_CONFIG_HOME=$H/.config XDG_CACHE_HOME=$H/.cache XDG_DATA_HOME=$H/.local/share XDG_RUNTIME_DIR=$RUN
export XDG_CURRENT_DESKTOP=MATE XDG_SESSION_TYPE=x11 NO_AT_BRIDGE=${NO_AT_BRIDGE:-0}
unset SESSION_MANAGER DBUS_SESSION_BUS_ADDRESS XAUTHORITY

xrandr --output DUMMY0 --mode 3840x2160 2>/dev/null
xprop -root -remove AT_SPI_BUS 2>/dev/null
eval "$(dbus-launch --sh-syntax)"
pids=()
if [ "$COMPIZ" = 1 ]; then
  ${COMPIZ_BIN:-compiz} ccp --replace > "$R/compiz$N.log" 2>&1 & pids+=($!)
  for _ in $(seq 50); do xprop -root _NET_SUPPORTING_WM_CHECK 2>/dev/null | grep -q window && break; sleep 0.1; done
  if [ -n "${FREEZE:-}" ]; then   # Compiz busy at login, as on bigboy: stop it while the panel starts
    CZ=${pids[-1]}; kill -STOP "$CZ"; ( sleep "$FREEZE"; kill -CONT "$CZ" ) &
  fi
fi
if [ "$MSD" = 1 ]; then /usr/libexec/mate-settings-daemon > "$R/msd$N.log" 2>&1 & pids+=($!); fi
LD_LIBRARY_PATH=${PANEL_LIBS:-} mate-panel > "$R/panel$N.log" 2>&1 & pids+=($!)
( sleep "$DELAY"; xrandr --output DUMMY0 --mode 1920x1080 ) &
# wait for six applet windows
for _ in $(seq 120); do
  n=$(xwininfo -root -tree 2>/dev/null | grep -cE '"(brisk-menu|wnck-applet|clock-applet|notification-area-applet|mate-volume-control-applet)": \(.*\) +[0-9]+x(2[0-9]|3[0-9]|4[0-9])\+')
  [ "$n" -ge 6 ] && break; sleep 0.25
done
sleep "${SETTLE:-6}"
python3 -I "$D/applet-widths.py"
kill "${pids[@]}" 2>/dev/null
pkill -P "$DBUS_SESSION_BUS_PID" 2>/dev/null
kill "$DBUS_SESSION_BUS_PID" 2>/dev/null
for p in brisk-menu wnck-applet clock-applet notification-area-applet mate-volume-control-applet; do
  for pid in $(pgrep -x "${p:0:15}"); do
    grep -qz "^DISPLAY=:$N$" "/proc/$pid/environ" 2>/dev/null && kill "$pid"
  done
done
wait 2>/dev/null
