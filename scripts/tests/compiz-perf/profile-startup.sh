#!/bin/bash
# profile-startup.sh N COMPIZ TAG: profile one Compiz start on the private display :N (never :0) with bigboy's profile.
# Writes strace-TAG.out (every file opened, with times) and callgrind-TAG.out (instructions per function; read it with
# callgrind_annotate --inclusive=yes). Compiz is started once first so that its compizconfig cache is warm, as at a login.
# VALGRIND and STRACE pick other binaries than the ones in PATH.
N=$1 CZ=$2 TAG=$3; [ "$N" = 0 ] && { echo "never on :0" >&2; exit 2; }
B=$(cd "$(dirname "$0")" && pwd); P=$B/../panel-race/compiz-profile; OUT=$PWD
W=${WORK:-$B/../../../build/compiz-perf}; mkdir -p "$W"; H=$(mktemp -d "$W/home.XXXX"); mkdir -p "$H/run" "$H/.config/compiz/compizconfig"; chmod 700 "$H/run"
cp "$P/Default.ini" "$P/config" "$H/.config/compiz/compizconfig/"
DISPLAY=:$N xprop -root -remove AT_SPI_BUS 2>/dev/null
run() { # seconds command...: run in the private session, stop it by its PID after that many seconds
  local secs=$1; shift
  # shellcheck disable=SC2016  # the inner shell expands these, not this one
  env -i DISPLAY=":$N" HOME="$H" XDG_CONFIG_HOME="$H/.config" XDG_RUNTIME_DIR="$H/run" PATH=/usr/bin:/bin ${VALGRIND_LIB:+VALGRIND_LIB="$VALGRIND_LIB"} bash -c '
    eval "$(dbus-launch --sh-syntax)"; echo $DBUS_SESSION_BUS_PID > "$HOME/bus.pid"; exec "$@"' _ "$@" >> "$OUT/profile-$TAG.log" 2>&1 &
  local pid=$!; sleep "$secs"; kill -TERM "$pid" 2>/dev/null; sleep 3; kill -KILL "$pid" 2>/dev/null; wait "$pid" 2>/dev/null
  kill "$(cat "$H/bus.pid")" 2>/dev/null
}
run 12 "$CZ" ccp --replace
run 20 "${STRACE:-strace}" -f -tt -e trace=openat,execve -o "$OUT/strace-$TAG.out" "$CZ" ccp --replace
run 150 "${VALGRIND:-valgrind}" --tool=callgrind --callgrind-out-file="$OUT/callgrind-$TAG.out" "$CZ" ccp --replace
rm -rf "$H"
ls -la "$OUT/strace-$TAG.out" "$OUT/callgrind-$TAG.out"
