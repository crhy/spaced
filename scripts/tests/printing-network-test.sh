#!/bin/bash
# End-to-end network-printing check used by the two-live-machine release gate.
set -euo pipefail

SERVICE_NAME=${SPACED_PRINT_SERVICE_NAME:-Spaced Network Printer}
QUEUE_NAME=${SPACED_PRINT_QUEUE_NAME:-Spaced_Network_Printer}
PRINT_PORT=${SPACED_PRINT_PORT:-8631}
STATE_DIR=${SPACED_PRINT_STATE_DIR:-/tmp/spaced-network-printer}
PID_FILE=$STATE_DIR/ippeveprinter.pid
SPOOL_DIR=$STATE_DIR/spool
LOG_FILE=$STATE_DIR/ippeveprinter.log
TIMEOUT=${SPACED_PRINT_TIMEOUT:-60}

fail() {
    echo "FAIL: $*" >&2
    exit 1
}

require_command() {
    command -v "$1" >/dev/null 2>&1 || fail "$1 is not installed"
}

service_running() {
    local service=$1
    [ -x "/etc/init.d/$service" ] || fail "$service has no sysvinit service"
    "/etc/init.d/$service" status >/dev/null 2>&1 || \
        fail "$service is not running"
}

# Evidence for a timeout: the live images keep no log after the gate ends.
report_printing_state() {
    local host
    echo "--- printing state on $(hostname), up $(cut -d' ' -f1 /proc/uptime) s"
    timeout 15 avahi-browse -rtp _ipp._tcp || true
    timeout 10 lpstat -e -v || true
    grep -E '^<|^DeviceURI|^State|cups-browsed' /etc/cups/printers.conf || true
    pgrep -a 'cups|avahi' || true
    for host in $(timeout 15 avahi-browse -rtp _ipp._tcp | awk -F';' '$1 == "=" {print $7}' | sort -u); do
        echo "$host: $(timeout 10 getent ahosts "$host" | tr '\n' ' ')"
        timeout 15 ipptool -tv "ipp://$host:$PRINT_PORT/ipp/print" get-printer-attributes.test 2>&1 | head -n 12 || true
    done
    local pid
    pid=$(pgrep -o -x cups-browsed || true)
    if [ -n "$pid" ]; then
        echo "--- cups-browsed $pid: started $(ps -o lstart= -p "$pid"), $(find "/proc/$pid/task" -mindepth 1 -maxdepth 1 | wc -l) threads"
        for host in /proc/"$pid"/task/*; do echo "$(cat "$host/wchan") $(cat "$host/syscall")"; done
        find "/proc/$pid/fd" -type l -printf '%f -> %l\n'
        ss -xp 2>/dev/null | grep "pid=$pid," || true
        ss -tnp 2>/dev/null | grep "pid=$pid," || true
    fi
    dmesg | grep -iE 'cups|avahi' | tail -n 5 || true
    echo "--- what cups-browsed says about it"
    /etc/init.d/cups-browsed stop >/dev/null 2>&1 || true
    timeout 20 cups-browsed --debug 2>&1 | grep -vE 'THREAD|^$' | tail -n 150 || true
    tail -n 60 /var/log/cups/cups-browsed_log /var/log/cups/error_log 2>/dev/null || true
}

wait_until() {
    local description=$1
    shift
    local started=$SECONDS
    until "$@"; do
        if (( SECONDS - started >= TIMEOUT )); then
            report_printing_state >&2 || true
            fail "timed out waiting for $description"
        fi
        sleep 1
    done
}

printer_visible() {
    ippfind -T 2 _ipp._tcp --literal-name "$SERVICE_NAME" --remote --quiet \
        >/dev/null 2>&1
}

queue_visible() {
    lpstat -e 2>/dev/null | grep -Fxq "$QUEUE_NAME"
}

queue_owned_by_cups_browsed() {
    [ -r /etc/cups/printers.conf ] || return 1
    awk -v queue="$QUEUE_NAME" '
        $0 == "<Printer " queue ">" || $0 == "<DefaultPrinter " queue ">" {
            in_queue = 1
            next
        }
        in_queue && /^<\/(Default)?Printer>$/ { exit found ? 0 : 1 }
        in_queue && /cups-browsed/ { found = 1 }
        END { if (!in_queue || !found) exit 1 }
    ' /etc/cups/printers.conf
}

document_delivered() {
    [ -n "$(find "$SPOOL_DIR" -type f -size +0c -print -quit 2>/dev/null)" ]
}

case "${1:-}" in
    serve)
        require_command ippeveprinter
        require_command ippfind
        service_running avahi-daemon
        install -d -m 0755 "$SPOOL_DIR"
        if [ -s "$PID_FILE" ] && kill -0 "$(cat "$PID_FILE")" 2>/dev/null; then
            fail "test printer is already running"
        fi
        rm -f "$PID_FILE" "${SPOOL_DIR:?}"/*
        # Accept the formats a driverless CUPS client normally produces and
        # retain the received document so the server can prove real delivery.
        nohup ippeveprinter -k -d "$SPOOL_DIR" -p "$PRINT_PORT" \
            -f application/pdf,application/postscript,image/pwg-raster,image/urf \
            "$SERVICE_NAME" </dev/null >"$LOG_FILE" 2>&1 &
        echo $! > "$PID_FILE"
        sleep 1
        kill -0 "$(cat "$PID_FILE")" 2>/dev/null || {
            sed -n '1,120p' "$LOG_FILE" >&2 || true
            fail "ippeveprinter exited during startup"
        }
        echo "PASS: advertised IPP Everywhere test printer"
        ;;
    peer)
        require_command ippfind
        require_command lp
        require_command lpstat
        service_running cups
        service_running cups-browsed
        service_running avahi-daemon
        wait_until "remote IPP DNS-SD discovery" printer_visible
        wait_until "cups-browsed queue $QUEUE_NAME" queue_visible
        wait_until "a persistent cups-browsed queue" queue_owned_by_cups_browsed
        test_page=/usr/share/cups/data/default-testpage.pdf
        [ -r "$test_page" ] || test_page=/usr/share/cups/data/testprint
        [ -r "$test_page" ] || fail "CUPS test page is missing"
        job=$(lp -d "$QUEUE_NAME" -o job-sheets=none "$test_page")
        printf '%s\n' "$job"
        echo "PASS: discovered cups-browsed queue and submitted a print job"
        ;;
    verify)
        [ -s "$PID_FILE" ] || fail "test printer pid is missing"
        kill -0 "$(cat "$PID_FILE")" 2>/dev/null || fail "test printer stopped"
        wait_until "a delivered print document" document_delivered
        echo "PASS: server received a nonempty print document"
        ;;
    stop)
        if [ -s "$PID_FILE" ] && kill -0 "$(cat "$PID_FILE")" 2>/dev/null; then
            kill "$(cat "$PID_FILE")"
        fi
        rm -f "$PID_FILE"
        ;;
    *)
        echo "Usage: $0 {serve|peer|verify|stop}" >&2
        exit 2
        ;;
esac
