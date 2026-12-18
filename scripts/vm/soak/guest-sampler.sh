#!/bin/bash
# Guest-side soak sampler, deployed into the installed Spaced guest by
# scripts/vm/soak-gate.sh over the serial console and run as root for
# SOAK_MINUTES minutes. Every 30 seconds it records into /var/tmp/spaced-soak:
#
#   samples/<epoch>.ps    ps -eo pid=,ppid=,user=,comm=,args=  - the exact
#                         snapshot format scripts/vm/qemu/duplicates-check.py
#                         reads, so the singleton check runs unmodified.
#   samples/<epoch>.rss   ps -eo pid=,rss=  (pid, resident set size in KB) -
#                         the memory-growth and budget series, keyed by pid and
#                         joined back to the .ps comm for naming.
#   services.tsv          one line per /etc/init.d service per sample:
#                         epoch<TAB>service<TAB>exit-code<TAB>first status line
#                         (LSB exit codes: 0 running, 3 stopped, others errored)
#
# and touches DONE when the soak window is over. The host pulls the whole
# directory back over serial at the end; the analysis (memory growth, budgets,
# dead services, singleton duplicates) runs on the host, not here.
#
# Usage (guest, root): guest-sampler.sh <minutes>
set -u

DIR=/var/tmp/spaced-soak
MINUTES=${1:-60}
case "$MINUTES" in (''|*[!0-9]*) echo "soak sampler: minutes must be a number" >&2; exit 2 ;; esac

END=$(( $(date +%s) + MINUTES * 60 ))
mkdir -p "$DIR/samples"
: > "$DIR/services.tsv"
echo "soak sampler: sampling for $MINUTES minutes until epoch $END"

while :; do
    now=$(date +%s)
    [ "$now" -ge "$END" ] && break
    ps -eo pid=,ppid=,user=,comm=,args= > "$DIR/samples/$now.ps" 2>/dev/null
    ps -eo pid=,rss= > "$DIR/samples/$now.rss" 2>/dev/null
    for svc in /etc/init.d/*; do
        [ -f "$svc" ] || continue
        name=${svc##*/}
        case "$name" in *.sh|*.dpkg-*|*.save|*.dist) continue ;; esac
        if [ -x "$svc" ]; then
            out=$(timeout 5 "$svc" status 2>&1)
            rc=$?
        else
            out="not executable"
            rc=255
        fi
        line=$(printf '%s\n' "$out" | head -1 | cut -c1-120 | tr '\t' ' ')
        printf '%s\t%s\t%s\t%s\n' "$now" "$name" "$rc" "$line" >> "$DIR/services.tsv"
    done
    next=$(( now + 30 ))
    left=$(( next - $(date +%s) ))
    [ "$left" -gt 0 ] && sleep "$left"
done

touch "$DIR/DONE"
echo "soak sampler: done at epoch $(date +%s)"