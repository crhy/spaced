#!/bin/bash
# x-errors.sh N COMPIZ WINDOWS LOG: start COMPIZ on the private display :N (never :0) with bigboy's profile, create and
# destroy WINDOWS windows faster than it can follow them, and keep its log in LOG. With the X error logging patch, the
# log has one line per kind of error and a line at 10, 100, 1000, ... errors of a kind, instead of nothing.
N=$1 CZ=$2 WINDOWS=$3 LOG=$4; [ "$N" = 0 ] && { echo "never on :0" >&2; exit 2; }
B=$(cd "$(dirname "$0")" && pwd); P=$B/../panel-race/compiz-profile
W=${WORK:-$B/../../../build/compiz-errors}; mkdir -p "$W"; H=$(mktemp -d "$W/home.XXXX")
mkdir -p "$H/run" "$H/.config/compiz/compizconfig"; chmod 700 "$H/run"
cp "$P/Default.ini" "$P/config" "$H/.config/compiz/compizconfig/"
DISPLAY=:$N xprop -root -remove AT_SPI_BUS 2>/dev/null
# shellcheck disable=SC2016  # the inner shell expands these, not this one
env -i DISPLAY=":$N" HOME="$H" XDG_CONFIG_HOME="$H/.config" XDG_RUNTIME_DIR="$H/run" PATH=/usr/bin:/bin CZ="$CZ" bash -c '
  eval "$(dbus-launch --sh-syntax)"; echo $DBUS_SESSION_BUS_PID > "$HOME/bus.pid"; exec "$CZ" ccp --replace' > "$LOG" 2>&1 &
pid=$!; sleep 4
python3 -I "$B/x-error-storm.py" ":$N" "$WINDOWS"
sleep 2; kill "$pid"; wait "$pid" 2>/dev/null; kill "$(cat "$H/bus.pid")" 2>/dev/null
rm -rf "$H"
echo "$(grep -c 'X error' "$LOG") X error lines in $LOG"
