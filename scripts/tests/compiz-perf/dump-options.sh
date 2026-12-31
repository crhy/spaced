#!/bin/bash
# dump-options.sh N COMPIZ OUT: start COMPIZ on the private display :N (never :0) with bigboy's profile and write every
# option's value and metadata, as the dbus plugin reports them, to OUT. Two builds that set options up the same way give
# identical files.
N=$1 CZ=$2 OUT=$3; [ "$N" = 0 ] && { echo "never on :0" >&2; exit 2; }
B=$(cd "$(dirname "$0")" && pwd); P=$B/../panel-race/compiz-profile
W=${WORK:-$B/../../../build/compiz-perf}; mkdir -p "$W"; H=$(mktemp -d "$W/home.XXXX"); mkdir -p "$H/run" "$H/.config/compiz/compizconfig"; chmod 700 "$H/run"
cp "$P/Default.ini" "$P/config" "$H/.config/compiz/compizconfig/"
DISPLAY=:$N xprop -root -remove AT_SPI_BUS 2>/dev/null
# shellcheck disable=SC2016  # the inner shell expands these, not this one
env -i DISPLAY=":$N" HOME="$H" XDG_CONFIG_HOME="$H/.config" XDG_RUNTIME_DIR="$H/run" PATH=/usr/bin:/bin CZ="$CZ" OUT="$OUT" bash -c '
  eval "$(dbus-launch --sh-syntax)"
  "$CZ" ccp --replace > "$OUT.log" 2>&1 & pid=$!
  ds() { dbus-send --session --print-reply=literal --dest=org.freedesktop.compiz "$@" 2>&1; }
  for i in $(seq 100); do ds /org/freedesktop/compiz org.freedesktop.compiz.getPlugins >/dev/null && break; sleep 0.2; done
  : > "$OUT"
  for plugin in $(ds /org/freedesktop/compiz org.freedesktop.compiz.getPlugins | tr -s " ()" "\n" | grep -E "^[a-z0-9]+$" | sort -u); do
    for scope in allscreens screen0; do
      for opt in $(ds /org/freedesktop/compiz/$plugin/$scope org.freedesktop.compiz.list | tr -s " ()" "\n" | grep -E "^[a-z0-9_]+$" | sort); do
        echo "$plugin/$scope/$opt = $(ds /org/freedesktop/compiz/$plugin/$scope/$opt org.freedesktop.compiz.get | tr "\n" " ")" >> "$OUT"
        echo "$plugin/$scope/$opt meta $(ds /org/freedesktop/compiz/$plugin/$scope/$opt org.freedesktop.compiz.getMetadata | tr "\n" " ")" >> "$OUT"
      done
    done
  done
  kill $pid; wait $pid 2>/dev/null; kill $DBUS_SESSION_BUS_PID'
rm -rf "$H"
echo "$(grep -c " = " "$OUT") options from $(basename "$CZ")"
