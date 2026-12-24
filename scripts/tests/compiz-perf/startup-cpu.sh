#!/bin/bash
# startup-cpu.sh N ROUNDS COMPIZ...: start each Compiz build in turn on the private display :N (never :0) with bigboy's
# profile and report the CPU time it used until start-up was over (no CPU growth for 1.5 s) and the time it was last busy.
# The first start fills the compizconfig cache, as at any later login; leave round 1 out of comparisons.
N=$1 ROUNDS=$2; shift 2; [ "$N" = 0 ] && { echo "never on :0" >&2; exit 2; }
B=$(cd "$(dirname "$0")" && pwd); P=$B/../panel-race/compiz-profile
W=${WORK:-$B/../../../build/compiz-perf}; mkdir -p "$W"; H=$(mktemp -d "$W/home.XXXX"); mkdir -p "$H/run" "$H/.config/compiz/compizconfig"; chmod 700 "$H/run"
cp "$P/Default.ini" "$P/config" "$H/.config/compiz/compizconfig/"
DISPLAY=:$N xprop -root -remove AT_SPI_BUS 2>/dev/null
HZ=$(getconf CLK_TCK)
for round in $(seq "$ROUNDS"); do
  for cz in "$@"; do
    # shellcheck disable=SC2016  # the inner shell expands these, not this one
    env -i DISPLAY=":$N" HOME="$H" XDG_CONFIG_HOME="$H/.config" XDG_RUNTIME_DIR="$H/run" PATH=/usr/bin:/bin CZ="$cz" bash -c '
      eval "$(dbus-launch --sh-syntax)"; echo $DBUS_SESSION_BUS_PID > "$HOME/bus.pid"; exec "$CZ" ccp --replace' >/dev/null 2>&1 &
    pid=$! start=$(date +%s.%N) last=0 lastt=$start still=0
    while sleep 0.05; do
      t=$(awk '{print $14+$15}' /proc/$pid/stat 2>/dev/null) || break
      if [ "$t" != "$last" ]; then last=$t lastt=$(date +%s.%N) still=0; else still=$((still+1)); fi
      [ $still -ge 30 ] && [ "$last" -gt 0 ] && break
    done
    printf "%-16s round %d: %4d ms CPU, busy until %.2f s\n" "$(basename "$cz")" "$round" $((last*1000/HZ)) "$(echo "$lastt - $start" | bc)"
    kill "$pid"; wait "$pid" 2>/dev/null; kill "$(cat "$H/bus.pid")" 2>/dev/null; sleep 1
  done
done
rm -rf "$H"
