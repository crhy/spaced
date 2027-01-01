#!/bin/sh
# battery-log.sh: the battery's own discharge figures, once a second (#598).
#
# The same script runs on Spaced and on Omarchy, both booted live from USB on
# the same laptop, so the comparison reads the hardware and not either system's
# tools. Plain POSIX sh with nothing but /sys, so it runs on any live system:
#
#   sh battery-log.sh <label> [seconds]      e.g.  sh battery-log.sh spaced-idle-on 1800
#
# Writes <label>-<date>.csv here: unix time, status, capacity %, power in
# watts (power_now, or current_now x voltage_now) and energy left in Wh, then
# prints the average draw. Unplug the charger first: a run that sees the
# charger stops with an error, because the battery then reports no draw. That
# includes "Not charging", which a full battery reports while plugged in.
# BATTERY_LOG_SYS (default /sys) is for the tests.
set -eu
sys=${BATTERY_LOG_SYS:-/sys}
label=${1:?usage: battery-log.sh <label> [seconds]}
seconds=${2:-1800}
bat=
for supply in "$sys"/class/power_supply/*; do
    [ "$(cat "$supply/type" 2>/dev/null)" = Battery ] || continue
    [ "$(cat "$supply/scope" 2>/dev/null)" = Device ] && continue
    bat=$supply
    break
done
[ -n "$bat" ] || { echo "no laptop battery found" >&2; exit 2; }
out="$label-$(date +%Y%m%d-%H%M%S).csv"
echo "time,status,capacity,watts,energy_wh" > "$out"
total=0
n=0
i=0
while [ "$i" -lt "$seconds" ]; do
    status=$(cat "$bat/status")
    case $status in
        Discharging|Unknown) ;;
        *) echo "on the charger ($status): unplug it and start again" >&2; exit 3 ;;
    esac
    if [ -r "$bat/power_now" ]; then
        uw=$(cat "$bat/power_now")
    else
        uw=$(awk -v c="$(cat "$bat/current_now")" -v v="$(cat "$bat/voltage_now")" \
             'BEGIN { printf "%d", c * v / 1e6 }')
    fi
    if [ -r "$bat/energy_now" ]; then
        wh=$(awk -v e="$(cat "$bat/energy_now")" 'BEGIN { printf "%.3f", e / 1e6 }')
    else
        wh=$(awk -v c="$(cat "$bat/charge_now")" -v v="$(cat "$bat/voltage_min_design")" \
             'BEGIN { printf "%.3f", c * v / 1e12 }')
    fi
    w=$(awk -v u="$uw" 'BEGIN { printf "%.3f", u / 1e6 }')
    echo "$(date +%s),$status,$(cat "$bat/capacity"),$w,$wh" >> "$out"
    total=$(awk -v t="$total" -v w="$w" 'BEGIN { print t + w }')
    n=$((n + 1))
    i=$((i + 1))
    sleep 1
done
echo "$out: $n samples, average $(awk -v t="$total" -v n="$n" 'BEGIN { printf "%.2f", t / n }') W"
