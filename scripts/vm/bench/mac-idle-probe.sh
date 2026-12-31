#!/bin/bash
# Spaced Linux benchmark probe for macOS (any version): the same idle numbers
# the website shows for Linux systems, read from a Mac.
#
# How to run it, so the numbers match the others:
#   1. Restart the Mac and sign in. Open nothing else.
#   2. Open Terminal (the "one terminal open" every other system also has) and
#      run:  bash mac-idle-probe.sh
#   It waits until the Mac has been up for 5 minutes, then reads:
#     desktop_s     power-on to the Dock running (kern.boottime -> Dock start)
#     ram_mib       Activity Monitor's "Memory Used": app + wired + compressed
#     processes     ps -A
#     idle_cpu_pct  100 - idle, averaged over 60 seconds (top)
#   macOS has no system-wide context-switch counter like Linux's /proc/stat, so
#   there is no ctxt_per_s for it.
# It changes nothing on the Mac and needs no administrator password.
set -u

boot=$(sysctl -n kern.boottime | sed -E 's/.*sec = ([0-9]+).*/\1/')
while [ $(( $(date +%s) - boot )) -lt 300 ]; do sleep 5; done

dock_pid=$(pgrep -x Dock | head -n1)
dock_start=$(ps -o lstart= -p "$dock_pid" 2>/dev/null)
dock_epoch=$(date -j -f '%a %b %e %T %Y' "$dock_start" +%s 2>/dev/null || echo "$boot")

page=$(sysctl -n hw.pagesize)
vm=$(vm_stat)
pages() { printf '%s\n' "$vm" | awk -v k="$1" -F: '$1 == k {gsub(/[^0-9]/, "", $2); print $2}'; }
used=$(( ($(pages 'Anonymous pages') - $(pages 'Pages purgeable') + $(pages 'Pages wired down') + $(pages 'Pages occupied by compressor')) * page / 1048576 ))

# top's first sample covers the time since boot; the next 12 cover 60 seconds.
idle=$(top -l 13 -s 5 -n 0 | awk '/CPU usage/ {gsub(/%/, ""); n++; if (n > 1) {s += $7; c++}} END {printf "%.2f", s / c}')

echo "macOS $(sw_vers -productVersion) on $(sysctl -n hw.model), $(( $(sysctl -n hw.memsize) / 1073741824 )) GB"
echo "desktop_s=$(( dock_epoch - boot ))"
echo "ram_mib=$used"
echo "processes=$(ps -A | tail -n +2 | wc -l | tr -d ' ')"
echo "idle_cpu_pct=$(awk -v i="$idle" 'BEGIN {printf "%.2f", 100 - i}')"
