#!/bin/bash
# Guest-side half of the soak gate, pushed into the installed Spaced guest by
# scripts/vm/soak-gate.sh over the serial console and run there as root.
# scripts/vm/soak/serial-session.py drives it; nothing here talks to the host
# except through the CUPS queue it points at 10.0.2.2 (the QEMU SLIRP gateway,
# where the gate runs ippeveprinter).
#
# The soak is split in two so the serial connection never has to stay busy for
# an hour: "prepare" brings the desktop services up and leaves scripts/vm/soak/
# guest-sampler.sh sampling in the background, and "finish" adds the end-of-
# soak evidence (dmesg, the final service table) to the same directory. The
# host polls for the DONE marker the sampler touches and then calls "finish".
#
# Everything the soak records lands in one directory so the host can pull it
# back with a single tarball: /var/tmp/spaced-soak.
#
# Usage (guest, root): guest-soak.sh prepare <minutes> <printer-host> <printer-port> <printer-name>
#                      guest-soak.sh finish
set -u

DIR=/var/tmp/spaced-soak
LOG=$DIR/run.log

log() {
    printf '%s %s\n' "$(date -u +%H:%M:%S)" "$*" | tee -a "$LOG"
}

prepare() {
    local minutes=${1:-60} printer_host=${2:-10.0.2.2} printer_port=${3:-631}
    local printer_name=${4:-soak} nic

    mkdir -p "$DIR"
    : > "$LOG"
    rm -rf "$DIR/samples" "$DIR/services.tsv" "$DIR/DONE"
    log "soak prepare: ${minutes} minutes, printer $printer_name at $printer_host:$printer_port"

    # --- network: the gate attaches a SLIRP NIC; NetworkManager must own it --
    # The installed system has no stored profile for a rig NIC, so one is
    # created when NM does not already manage an ethernet device.
    if ! nmcli -t -f STATE general 2>/dev/null | grep -q running; then
        service network-manager start >/dev/null 2>&1 || true
        for _ in $(seq 1 30); do
            nmcli -t -f STATE general 2>/dev/null | grep -q running && break
            sleep 2
        done
    fi
    nic=$(nmcli -t -f DEVICE,TYPE,STATE device 2>/dev/null | awk -F: '$2=="ethernet"{print $1; exit}')
    if [ -z "$nic" ]; then
        nic=$(find /sys/class/net -mindepth 1 -maxdepth 1 ! -name lo -printf '%f\n' 2>/dev/null | head -1)
    fi
    log "soak prepare: network device ${nic:-<none>}"
    if [ -n "$nic" ]; then
        nmcli device set "$nic" managed yes >/dev/null 2>&1 || true
        if ! nmcli -t -f DEVICE,STATE device 2>/dev/null | grep -q "^$nic:connected"; then
            nmcli connection add type ethernet ifname "$nic" con-name soak-rig \
                >/dev/null 2>&1 || true
            nmcli connection up soak-rig >/dev/null 2>&1 || true
        fi
        for _ in $(seq 1 30); do
            nmcli -t -f DEVICE,STATE device 2>/dev/null | grep -q "^$nic:connected" && break
            sleep 2
        done
    fi
    ip -4 -o addr show 2>/dev/null | awk '{print "soak prepare: "$2" "$4}' | tee -a "$LOG"

    # --- printing: the queue the soak prints into ---------------------------
    # ippeveprinter runs on the host; SLIRP's gateway is 10.0.2.2. The queue is
    # created even when the host printer is not up yet, so a printer that joins
    # mid-soak is still exercised.
    service cups start >/dev/null 2>&1 || true
    for _ in $(seq 1 20); do
        lpstat -h "$printer_host:$printer_port" >/dev/null 2>&1 && break
        sleep 1
    done
    lpstat -p "$printer_name" >/dev/null 2>&1 || \
        lpadmin -p "$printer_name" -E -v "ipp://$printer_host:$printer_port/ipp/print" -m everywhere
    lpadmin -d "$printer_name" >/dev/null 2>&1 || true
    lpstat -p 2>&1 | tee -a "$LOG"

    # --- the print load -----------------------------------------------------
    # An idle cups does not exercise cups-filters or the discovery daemon, and
    # the leak this gate exists for (issue s1228s, 3.2 GB in cups-browsed) only
    # shows under a real print load. One job every five minutes, detached like
    # the sampler, with every attempt's exit code recorded.
    printf 'Spaced Linux soak print job %s\n' "$(date -u +%FT%TZ)" > /var/tmp/soak-page.txt
    # shellcheck disable=SC2016  # the guest script's own $(date) and $end stay unexpanded here
    setsid nohup /bin/bash -c '
        end=$(( $(date +%s) + '"$minutes"' * 60 ))
        while [ "$(date +%s)" -lt "$end" ]; do
            lp -d '"$printer_name"' /var/tmp/soak-page.txt \
                >> /var/tmp/spaced-soak/print.log 2>&1
            printf "%s rc=%s\n" "$(date -u +%FT%TZ)" "$?" \
                >> /var/tmp/spaced-soak/print.log
            sleep 300
        done
    ' >> "$DIR/print.log" 2>&1 < /dev/null &
    log "soak prepare: print load started (pid $!)"

    # --- the sampler --------------------------------------------------------
    # Detached so the serial session can drop and reconnect during the hour.
    setsid nohup /usr/local/sbin/spaced-soak-sampler.sh "$minutes" \
        >> "$DIR/sampler.log" 2>&1 < /dev/null &
    log "soak prepare: sampler started for $minutes minutes (pid $!)"

    # --- the busy loop ------------------------------------------------------
    # Drives the desktop user's real session: opens and closes apps, changes
    # theme and wallpaper, manipulates windows, copies files, plays sound and
    # video, locks and unlocks, logs out and back in every 15 minutes, toggles
    # the network, and suspends/resumes if the VM supports it. Random seeded
    # order; the seed is printed in the summary.
    if [ -x /usr/local/sbin/spaced-soak-busy.sh ]; then
        setsid nohup /usr/local/sbin/spaced-soak-busy.sh "$minutes" \
            >> "$DIR/busy.log" 2>&1 < /dev/null &
        log "soak prepare: busy loop started for $minutes minutes (pid $!)"
    fi

    # --- the test leak (only when LEAK_MB is set) ----------------------------
    # A deliberate memory leak for the FAIL proof run. Allocates MB per minute.
    if [ -n "${LEAK_MB:-}" ]; then
        setsid nohup python3 -c "
import sys, time
mb = int(sys.argv[1])
end = time.time() + 3600
chunks = []
while time.time() < end:
    chunks.append(bytearray(1024 * 1024))
    time.sleep(60.0 / mb)
" "$LEAK_MB" >> "$DIR/leak.log" 2>&1 < /dev/null &
        log "soak prepare: test leak started at $LEAK_MB MB/min (pid $!)"
    fi

    sleep 5
    if [ -d "$DIR/samples" ]; then
        echo SOAK-PREP-OK
    else
        echo SOAK-PREP-FAIL
        exit 1
    fi
}

finish() {
    log "soak finish: collecting the end-of-soak evidence"
    dmesg > "$DIR/dmesg.txt" 2>&1
    ps -eo pid=,ppid=,user=,comm=,args= > "$DIR/final.ps" 2>&1
    ls -l /etc/rc5.d/ /etc/init.d/ > "$DIR/services-enabled.tsv" 2>&1
    { free -m; df -m; cat /proc/meminfo; } >> "$DIR/meminfo.txt" 2>&1

    # Crash files and xsession errors: the guest user's segfaults land here.
    mkdir -p "$DIR/crash"
    cp -a /var/crash/* "$DIR/crash/" 2>/dev/null || true
    su - user -c 'cat ~/.xsession-errors' > "$DIR/xsession-errors.txt" 2>&1

    # Applet widths after the last login: any applet 1 px wide is a panel bug.
    su - user -c 'DISPLAY=:0 XAUTHORITY=/run/user/1000/lightdm-0 \
        python3 /usr/local/bin/spaced-applet-widths.py' > "$DIR/applet-widths.txt" 2>&1

    echo SOAK-FIN-OK
}

case "${1:-}" in
    prepare) shift; prepare "$@" ;;
    finish) shift; finish ;;
    *) echo "usage: guest-soak.sh prepare <minutes> <host> <port> <name> | finish" >&2; exit 2 ;;
esac