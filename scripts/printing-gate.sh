#!/bin/bash
# Spaced Linux printing regression gate (issue #495, #455).
#
# Proves the two printing fixes this week stay fixed, plus the common print
# paths, against a real scratch CUPS instance - no root, no real printer:
#
#   a. The Spaced test page prints driverless (ipp:// and dnssd:// queues) and
#      page 1 is the Spaced template only - no CUPS printer/job text block -
#      at the Letter and the A4 page size (#495 / s1228n).
#   b. A dnssd:// queue that Cannot resolve surfaces the s1228i error and the
#      IP fallback offer through spaced-print-stall - nothing silent (#495).
#   c. A stopped/unreachable printer shows an error and the job is not left
#      silently pending (#495).
#   d. The paper default follows the system locale: en_US -> Letter,
#      en_GB/de_DE -> A4 (#455, spaced-testpage-select).
#   e. A plain-text job and a PDF job from lp both complete.
#   f. Every CUPS backend the image's package set promises (usb, ipp, ipps,
#      dnssd, socket, lpd, smb) exists and is executable (#495).
#   g. ipp-usb - USB-only IPP printers - is in the image's package set and
#      starts through a sysvinit init script; the installed-system runtime
#      check runs where the package is present (#495).
#   h. A PPD-based driver path (pxlmono.ppd on a file: queue) renders the
#      test page to a PXL/UCL stream - not only driverless (#495).
#   i. A socket:// queue delivers the job to a local listener (#495).
#   j. cups-browsed with Spaced's conf stays within its memory budget against
#      a simulated LAN printer on the scratch network: RSS under 100 MB and
#      under 5 MB/min growth over three minutes, and the discovered printer
#      still gets its queue (#495).
#
# Seams this relies on, all measured on the reference machine:
#   * cupsd runs as the current user, so a scratch instance needs no root. A
#     non-root cupsd Cannot execute the system /usr/lib/cups/backend/dnssd
#     (0744 root), so the gate copies backend/daemon/filter into a gate-owned
#     ServerBin it can exec.
#   * bannertopdf resolves its template under $CUPS_DATADIR/data, which cupsd
#     does not hand to server-side filters, so the gate wraps bannertopdf to
#     export CUPS_DATADIR at a mirror of /usr/share/cups whose data/ holds the
#     repo's testprint banner and the Letter/A4 Spaced template.
#   * ippeveprinter (cups-ipp-utils) simulates a driverless IPP Everywhere
#     printer and writes each job to a spool file the gate inspects.
#   * The dnssd:// form resolves through the machine's mDNS (avahi-daemon);
#     without it that sub-case is reported as skipped, not failed.
#   * spaced-print-stall's live discovery shells out to avahi-browse (avahi-
#     utils); the gate drives it with a recording fake so the dialog text is
#     asserted, and with the real ipptool for the "IP still answers" probe.
#
# Dependencies are checked up front. Where one is missing the gate says so and
# exits 0 (an honest skip), so CI without CUPS stays green. Install:
#   apt install cups cups-ipp-utils poppler-utils python3-cups localedef
# (localedef ships with libc-bin; the locale sources with locales).
#
# Usage: scripts/printing-gate.sh [--keep]
#   --keep   keep the scratch directory on success too (default: only on FAIL)

set -u

REPO="$(cd "$(dirname "$0")/.." && pwd)"
OVERLAYS="$REPO/overlays"
WATCHER="$OVERLAYS/usr/lib/spaced-linux/spaced-print-stall"
SELECTOR="$OVERLAYS/usr/lib/spaced-linux/spaced-testpage-select"
BANNER="$OVERLAYS/usr/share/cups/data/testprint"
PAGES="$OVERLAYS/usr/share/spaced-linux/print-test"
LETTER_PAGE="$PAGES/spaced-testpage-letter.pdf"
A4_PAGE="$PAGES/spaced-testpage-a4.pdf"
IPPTOOL_PROBE=/usr/share/cups/ipptool/get-printer-attributes.test

KEEP=0
[ "${1:-}" = --keep ] && KEEP=1

FAILURES=0
SKIPPED=0
# The release gate sets REQUIRE_ALL=1: a case that did not run proves nothing (#585).
REQUIRE_ALL=${REQUIRE_ALL:-0}
PIDS=()

# Report one case. record CASE PASS|FAIL "evidence"
record() {
    local case="$1" verdict="$2" evidence="$3"
    printf '%-28s %s  %s\n' "$case:" "$verdict" "$evidence"
    if [ "$verdict" = FAIL ]; then
        FAILURES=$((FAILURES + 1))
    elif [ "$verdict" = SKIP ]; then
        SKIPPED=$((SKIPPED + 1))
    fi
}

skip_out() {
    echo "printing-gate: SKIP - $1"
    echo "printing-gate: install it to run this gate: $2"
    [ "$REQUIRE_ALL" = 0 ] || exit 1
    exit 0
}

need_cupsd()      { command -v cupsd >/dev/null 2>&1 || [ -x /usr/sbin/cupsd ] || skip_out "cupsd is missing" "apt install cups-daemon"; }
need_ippeve()     { command -v ippeveprinter >/dev/null 2>&1 || [ -x /usr/sbin/ippeveprinter ] || skip_out "ippeveprinter is missing" "apt install cups-ipp-utils"; }
need_lp()         { command -v lp >/dev/null 2>&1 || [ -x /usr/bin/lp ] || skip_out "lp is missing" "apt install cups-client"; }
need_lpadmin()    { command -v lpadmin >/dev/null 2>&1 || [ -x /usr/sbin/lpadmin ] || skip_out "lpadmin is missing" "apt install cups-client"; }
need_lpstat()     { command -v lpstat >/dev/null 2>&1 || [ -x /usr/bin/lpstat ] || skip_out "lpstat is missing" "apt install cups-client"; }
need_ipptool()    { command -v ipptool >/dev/null 2>&1 || [ -x /usr/bin/ipptool ] || skip_out "ipptool is missing" "apt install cups-ipp-utils"; }
need_pdftotext()  { command -v pdftotext >/dev/null 2>&1 || skip_out "pdftotext is missing" "apt install poppler-utils"; }
need_pdfinfo()    { command -v pdfinfo >/dev/null 2>&1 || skip_out "pdfinfo is missing" "apt install poppler-utils"; }
need_localedef()  { command -v localedef >/dev/null 2>&1 || skip_out "localedef is missing" "apt install libc-bin locales"; }

need_bin() {
    local path="$1" pkg="$2"
    [ -e "$path" ] || skip_out "required file '$path' is missing" "$pkg"
}

need_pycups() {
    python3 -c 'import cups' >/dev/null 2>&1 || skip_out "python3-cups (import cups) is missing" "apt install python3-cups"
}

CUPSD=$(command -v cupsd || echo /usr/sbin/cupsd)
IPPEVE=$(command -v ippeveprinter || echo /usr/sbin/ippeveprinter)
LP=$(command -v lp || echo /usr/bin/lp)
LPADMIN=$(command -v lpadmin || echo /usr/sbin/lpadmin)
LPSTAT=$(command -v lpstat || echo /usr/bin/lpstat)

need_cupsd; need_ippeve; need_lp; need_lpadmin; need_lpstat
need_ipptool; need_pdftotext; need_pdfinfo; need_localedef; need_pycups
need_bin "$IPPTOOL_PROBE" "apt install cups-ipp-utils"
need_bin /usr/lib/cups/filter/bannertopdf "apt install cups-filters"
[ -d /usr/share/cups ] || skip_out "/usr/share/cups is missing" "apt install cups-common"
[ -f "$WATCHER" ] || skip_out "spaced-print-stall overlay is missing" "run from the spaced repo"
[ -f "$SELECTOR" ] || skip_out "spaced-testpage-select overlay is missing" "run from the spaced repo"
[ -f "$BANNER" ] || skip_out "the testprint banner overlay is missing" "run from the spaced repo"
if [ ! -f "$LETTER_PAGE" ] || [ ! -f "$A4_PAGE" ]; then
    skip_out "the Spaced test-page templates are missing" "run from the spaced repo"
fi

free_port() {
    python3 - <<'PY'
import socket
s = socket.socket()
s.bind(("127.0.0.1", 0))
print(s.getsockname()[1])
s.close()
PY
}

# shellcheck disable=SC2317,SC2329  # run by the trap EXIT below
cleanup() {
    local pid
    for pid in "${PIDS[@]:-}"; do
        [ -n "$pid" ] && kill "$pid" >/dev/null 2>&1
    done
    # cupsd's shutdown flushes into request/ while it exits; removing $WORK
    # before it is gone races the deletion and leaves a half-removed tree.
    for pid in "${PIDS[@]:-}"; do
        [ -n "$pid" ] || continue
        for _ in {1..20}; do kill -0 "$pid" 2>/dev/null || break; sleep 0.1; done
        kill -KILL "$pid" >/dev/null 2>&1 || true
    done
    if [ "$KEEP" = 1 ] || [ "$FAILURES" -gt 0 ]; then
        echo "printing-gate: kept scratch dir at $WORK"
    else
        rm -rf "$WORK"
    fi
}

WORK=$(mktemp -d "${TMPDIR:-/tmp}/spaced-printing-gate.XXXXXX")
trap cleanup EXIT
chmod 755 "$WORK"
mkdir -p "$WORK/tmp" "$WORK/log" "$WORK/run" "$WORK/state" "$WORK/cache" "$WORK/request" "$WORK/spool"
chmod 1777 "$WORK/tmp"
export TMPDIR="$WORK/tmp"

echo "printing-gate: scratch dir $WORK"

# Gate-owned ServerBin: a non-root cupsd Cannot exec the system dnssd backend
# (0744 root), so copy backend/daemon/filter and own them. Two system backends
# are 0700-root and unreadable here (implicitclass, cups-brf); they are not
# needed, so their copy failures are ignored.
mkdir -p "$WORK/cupslib"
cp -a /usr/lib/cups/backend "$WORK/cupslib/" 2>/dev/null
cp -a /usr/lib/cups/daemon "$WORK/cupslib/" 2>/dev/null
cp -a /usr/lib/cups/filter "$WORK/cupslib/" 2>/dev/null
chmod -R u+rwX,go+rX "$WORK/cupslib"

# A mirror of /usr/share/cups whose data/ is the repo's testprint banner plus
# the Letter/A4 Spaced template, so bannertopdf renders the Spaced page.
mkdir -p "$WORK/mirror/data"
for entry in /usr/share/cups/*; do
    base=$(basename "$entry")
    [ "$base" = data ] && continue
    ln -sfn "$entry" "$WORK/mirror/$base"
done
ln -sfn "$BANNER" "$WORK/mirror/data/testprint"

# bannertopdf must see the mirror's data/ as CUPS_DATADIR.
mv "$WORK/cupslib/filter/bannertopdf" "$WORK/cupslib/filter/bannertopdf.real"
cat > "$WORK/cupslib/filter/bannertopdf" <<EOF
#!/bin/sh
CUPS_DATADIR="$WORK/mirror"
export CUPS_DATADIR
exec "$WORK/cupslib/filter/bannertopdf.real" "\$@"
EOF
chmod +x "$WORK/cupslib/filter/bannertopdf"

use_template() {
    # Point the banner's default-testpage.pdf at the Letter or A4 Spaced page.
    ln -sfn "$1" "$WORK/mirror/data/default-testpage.pdf"
}

CUPS_PORT=$(free_port)
cat > "$WORK/cups-files.conf" <<EOF
DataDir $WORK/mirror
StateDir $WORK/state
CacheDir $WORK/cache
RequestRoot $WORK/request
ServerBin $WORK/cupslib
FileDevice Yes
ErrorLog $WORK/log/error_log
AccessLog $WORK/log/access_log
PageLog $WORK/log/page_log
EOF
{
    echo "Port $CUPS_PORT"
    echo "Listen $WORK/run/cups.sock"
    echo "ServerName localhost:$CUPS_PORT"
    echo "LogLevel warn"
    echo "BrowseLocalProtocols none"
    echo "DefaultAuthType Basic"
    echo "<Policy local>"
    echo "    <Limit *>"
    echo "        Allow All"
    echo "    </Limit>"
    echo "</Policy>"
} > "$WORK/cupsd.conf"

start_cupsd() {
    "$CUPSD" -F -c "$WORK/cupsd.conf" -s "$WORK/cups-files.conf" \
        >"$WORK/log/cupsd-stdout.log" 2>&1 &
    PIDS+=("$!")
    for _ in $(seq 40); do
        [ -S "$WORK/run/cups.sock" ] && return 0
        sleep 0.25
    done
    echo "printing-gate: scratch cupsd did not start" >&2
    tail -5 "$WORK/log/error_log" >&2 2>/dev/null
    return 1
}

# ippeveprinter simulates a driverless printer; -k keeps each job's spool file
# for inspection, -f application/pdf matches the test page's format.
PRINTER_PID=
start_printer() {
    local name="$1" port="$2" spool="$3"
    mkdir -p "$spool"
    "$IPPEVE" -k -d "$spool" -p "$port" -f application/pdf "$name" \
        >"$WORK/log/ippeve-$name.log" 2>&1 &
    PRINTER_PID=$!
    PIDS+=("$PRINTER_PID")
    for _ in $(seq 20); do
        python3 -c "import socket,sys; s=socket.socket(); s.settimeout(0.5); rc=s.connect_ex(('127.0.0.1',$port)); s.close(); sys.exit(0 if rc==0 else 1)" >/dev/null 2>&1 && return 0
        sleep 0.25
    done
    return 1
}

cups() { "$LPADMIN" -h "localhost:$CUPS_PORT" "$@"; }
lpcups() { "$LP" -h "localhost:$CUPS_PORT" "$@"; }
lpstat_cups() { "$LPSTAT" -h "localhost:$CUPS_PORT" "$@"; }

# job_state QUEUE returns the newest job's numeric state on a queue (or -1).
job_state() {
    CUPS_SERVER="localhost:$CUPS_PORT" python3 - "$1" <<'PY'
import sys, cups
queue = sys.argv[1]
conn = cups.Connection()
state = -1
for jid in sorted(conn.getJobs("all")):
    try:
        attrs = conn.getJobAttributes(jid)
    except Exception:
        continue
    if attrs.get("job-printer-uri", "").endswith("/printers/" + queue):
        state = attrs.get("job-state", -1)
print(state)
PY
}

# wait_terminal QUEUE SECONDS prints the newest job's state once it leaves the
# pending/processing band, else keeps the last state.
wait_terminal() {
    local queue="$1" limit="$2" state
    state=-1
    for _ in $(seq "$limit"); do
        state=$(job_state "$queue")
        case "$state" in
            # 3/4/5 pending/held/processing, -1 not visible yet: keep waiting.
            3|4|5|-1) sleep 1 ;;
            *) echo "$state"; return 0 ;;
        esac
    done
    echo "$state"
}
# ---------------------------------------------------------------------------
# Case a: the Spaced test page prints driverless (ipp:// and dnssd://) with no
# CUPS text block over the design, at the Letter and the A4 page size (#495).
# ---------------------------------------------------------------------------
rendered_is_template_only() {
    # $1 rendered spool pdf, $2 template pdf. Prints the verdict line.
    local rendered="$1" template="$2"
    local rendered_text template_text overlay
    rendered_text=$(pdftotext -f 1 -l 1 "$rendered" - 2>/dev/null)
    template_text=$(pdftotext -f 1 -l 1 "$template" - 2>/dev/null)
    overlay=$(printf '%s\n' "$rendered_text" | grep -ciE 'Media Limits:|Job ID:|Printer:|Description:|Location:|Driver Version:|Make and Model:')
    if [ "$overlay" -ne 0 ]; then
        echo "FAIL: $overlay CUPS overlay line(s) over the design"
        return 1
    fi
    if [ "$rendered_text" != "$template_text" ]; then
        echo "FAIL: rendered page-1 text differs from the template (banner stamped its own text)"
        return 1
    fi
    echo "PASS: page 1 is the template only, no CUPS text block"
    return 0
}

case_a() {
    local printer_port
    printer_port=$(free_port)
    local spool="$WORK/spool-case-a"
    mkdir -p "$spool"
    start_printer gate-letter "$printer_port" "$spool" || { record "a driverless ipp" SKIP "ippeveprinter did not start"; return; }

    # Letter: the en_US paper default. The queue is added driverless the way
    # Spaced's printer settings do (ipp:// form, -m everywhere).
    use_template "$LETTER_PAGE"
    cups -x gate-letter 2>/dev/null
    if ! cups -p gate-letter -v "ipp://127.0.0.1:$printer_port/ipp/print" -m everywhere -E; then
        record "a driverless ipp" FAIL "lpadmin could not add the ipp:// queue"
        return
    fi
    lpcups -d gate-letter -o media=Letter "$WORK/mirror/data/testprint" >/dev/null 2>&1
    local st; st=$(wait_terminal gate-letter 30)
    local out; out=$(find "$spool" -maxdepth 1 -name '*.pdf' -printf '%T@ %p\n' 2>/dev/null | sort -rn | head -1 | cut -d' ' -f2-)
    if [ "$st" != 9 ] || [ -z "$out" ]; then
        record "a driverless ipp" FAIL "Letter test page did not complete (state $st, spool '${out:-none}')"
        return
    fi
    local size; size=$(pdfinfo "$out" 2>/dev/null | awk -F': *' '/Page size/{print $2}')
    case "$size" in
        "612 x 792"*) : ;;
        *) record "a driverless ipp" FAIL "Letter page size is '$size', expected 612 x 792"; return ;;
    esac
    local verdict; verdict=$(rendered_is_template_only "$out" "$LETTER_PAGE")
    record "a driverless ipp" "$(if [ "${verdict%%:*}" = PASS ]; then echo PASS; else echo FAIL; fi)" \
        "Letter 612x792, $verdict"

    # A4: the en_GB/de_DE paper default. Same driverless queue, A4 template and
    # media so the page renders at A4.
    use_template "$A4_PAGE"
    cups -x gate-a4 2>/dev/null
    cups -p gate-a4 -v "ipp://127.0.0.1:$printer_port/ipp/print" -m everywhere -E >/dev/null 2>&1
    rm -f "$spool"/*.pdf
    lpcups -d gate-a4 -o media=A4 "$WORK/mirror/data/testprint" >/dev/null 2>&1
    st=$(wait_terminal gate-a4 30)
    out=$(find "$spool" -maxdepth 1 -name '*.pdf' -printf '%T@ %p\n' 2>/dev/null | sort -rn | head -1 | cut -d' ' -f2-)
    if [ "$st" != 9 ] || [ -z "$out" ]; then
        record "a driverless A4" FAIL "A4 test page did not complete (state $st, spool '${out:-none}')"
        return
    fi
    size=$(pdfinfo "$out" 2>/dev/null | awk -F': *' '/Page size/{print $2}')
    case "$size" in
        "595.276 x 841.89"*) : ;;
        *) record "a driverless A4" FAIL "A4 page size is '$size', expected 595.276 x 841.89"; return ;;
    esac
    verdict=$(rendered_is_template_only "$out" "$A4_PAGE")
    record "a driverless A4" "$(if [ "${verdict%%:*}" = PASS ]; then echo PASS; else echo FAIL; fi)" \
        "A4 595.276x841.89, $verdict"

    # dnssd:// form: the same simulated printer addressed by its DNS-SD name.
    # This needs the machine's mDNS (avahi-daemon) to resolve the name.
    if ! pgrep -x avahi-daemon >/dev/null 2>&1; then
        record "a driverless dnssd" SKIP "avahi-daemon is not running, dnssd:// Cannot resolve here"
        return
    fi
    cups -x gate-dnssd 2>/dev/null
    if ! cups -p gate-dnssd -v "dnssd://gate-letter._ipp._tcp.local/" -m everywhere -E >/dev/null 2>&1; then
        record "a driverless dnssd" FAIL "lpadmin rejected the dnssd:// queue (dnssd backend not executable?)"
        return
    fi
    rm -f "$spool"/*.pdf
    use_template "$LETTER_PAGE"
    lpcups -d gate-dnssd "$WORK/mirror/data/testprint" >/dev/null 2>&1
    st=$(wait_terminal gate-dnssd 40)
    out=$(find "$spool" -maxdepth 1 -name '*.pdf' -printf '%T@ %p\n' 2>/dev/null | sort -rn | head -1 | cut -d' ' -f2-)
    if [ "$st" != 9 ] || [ -z "$out" ]; then
        record "a driverless dnssd" FAIL "dnssd test page did not complete (state $st, spool '${out:-none}')"
        return
    fi
    verdict=$(rendered_is_template_only "$out" "$LETTER_PAGE")
    record "a driverless dnssd" "$(if [ "${verdict%%:*}" = PASS ]; then echo PASS; else echo FAIL; fi)" "$verdict"
}

# ---------------------------------------------------------------------------
# Case b: a dnssd:// queue that Cannot resolve must surface the s1228i error
# and the IP fallback offer - nothing silent (#495). The watcher is driven with
# a recording fake zenity and a fake avahi-browse; the "IP still answers" probe
# uses the real ipptool against the live simulated printer.
# ---------------------------------------------------------------------------
make_shim() {
    # $1 directory for the fake zenity/avahi-browse and the dialog log.
    local dir="$1"
    mkdir -p "$dir"
    cat > "$dir/zenity" <<'EOF'
#!/bin/bash
printf '%s\n' "$*" >> "$GATE_LOG"
exit 0
EOF
    cat > "$dir/avahi-browse" <<'EOF'
#!/bin/bash
[ -s "${GATE_BROWSE_FILE:-}" ] && cat "$GATE_BROWSE_FILE"
exit 0
EOF
    chmod +x "$dir/zenity" "$dir/avahi-browse"
}

# run_watcher QUEUE SINCE TIMEOUT -> dialog log on $GATE_LOG, using the shim.
run_watcher() {
    local queue="$1" since="$2" timeout="$3"
    PATH="$WORK/shim:$PATH" \
    GATE_LOG="$GATE_LOG" \
    GATE_BROWSE_FILE="$GATE_BROWSE_FILE" \
    SPACED_PRINT_STALL_RECORD="$GATE_RECORD" \
    python3 "$WATCHER" watch "$queue" --since "$since" --timeout "$timeout" \
        --cups-host localhost --cups-port "$CUPS_PORT" \
        >"$WORK/log/watcher-$queue.log" 2>&1
}

# add_stalled_dnssd_queue QUEUE INSTANCE: add QUEUE whose device URI is the
# DNS-SD name INSTANCE, percent-encoded the way CUPS URIs carry spaces. lpadmin
# resolves a dnssd:// URI when the queue is added, so the instance has to be
# live at that moment: a temporary simulated printer advertises it and is killed
# right after, which leaves the queue exactly where the issue's machine is -
# the name Cannot resolve and the job stalls in the queue.
add_stalled_dnssd_queue() {
    local queue="$1" instance="$2"
    local tmp_port tmp_spool encoded tmp_pid
    tmp_port=$(free_port)
    tmp_spool="$WORK/spool-tmp-$queue"
    mkdir -p "$tmp_spool"
    encoded=$(printf '%s' "$instance" | sed 's/ /%20/g')
    "$IPPEVE" -k -d "$tmp_spool" -p "$tmp_port" -f application/pdf "$instance" \
        >"$WORK/log/ippeve-$queue-tmp.log" 2>&1 &
    tmp_pid=$!
    for _ in $(seq 20); do
        python3 -c "import socket,sys; s=socket.socket(); s.settimeout(0.5); rc=s.connect_ex(('127.0.0.1',$tmp_port)); s.close(); sys.exit(0 if rc==0 else 1)" >/dev/null 2>&1 && break
        sleep 0.25
    done
    cups -x "$queue" 2>/dev/null
    cups -p "$queue" -v "dnssd://${encoded}._ipp._tcp.local/" -m everywhere -E >/dev/null 2>&1
    kill "$tmp_pid" >/dev/null 2>&1
    wait "$tmp_pid" 2>/dev/null
    sleep 1
}

case_b() {
    local printer_port
    printer_port=$(free_port)
    local spool="$WORK/spool-case-b"
    mkdir -p "$spool"
    make_shim "$WORK/shim"
    # One simulated printer plays the fallback printer for all three sub-cases:
    # the fake avahi-browse and the recorded address both point at it, and the
    # real ipptool probe and the re-pointed job use it.
    start_printer gate-fallback "$printer_port" "$spool" || { record "b dnssd stall" SKIP "ippeveprinter did not start"; return; }

    # The fake avahi-browse advertises the fallback printer under the very DNS-SD
    # instance name the stalled queue is looking for.
    cat > "$WORK/browse-live.txt" <<EOF
=;wlan0;IPv4;Spaced\032Gate\032Live;_ipp._tcp;local;spaced-gate-live.local;127.0.0.1;$printer_port;"rp=ipp/print" "txtvers=1"
EOF

    # b1: live discovery finds the printer, the watcher offers to re-point, the
    # (recording) zenity answers yes, the queue is re-pointed and the stuck job
    # prints on the fallback address - the issue's workaround, end to end.
    GATE_LOG="$WORK/log/dialogs-live.log"; : > "$GATE_LOG"
    GATE_BROWSE_FILE="$WORK/browse-live.txt"
    GATE_RECORD="$WORK/records-live.json"; echo '{}' > "$GATE_RECORD"
    add_stalled_dnssd_queue gate-stall-live "Spaced Gate Live"
    local since; since=$(date +%s)
    lpcups -d gate-stall-live "$WORK/mirror/data/testprint" >/dev/null 2>&1
    run_watcher gate-stall-live "$since" 5
    # The watcher only says "and the test page printed" when the re-pointed job
    # completes inside its 30 s confirm window; under load the CUPS restart of
    # the stuck job can take longer than that, so the regression fact - the
    # stuck job prints on the fallback printer - is asserted on the job itself.
    # The dialog check keeps the wording that does not depend on that race.
    local st
    st=$(wait_terminal gate-stall-live 90)
    if grep -q 'The test page did not print' "$GATE_LOG" \
       && grep -q 'Re-point the queue' "$GATE_LOG" \
       && grep -q "127.0.0.1:$printer_port" "$GATE_LOG" \
       && grep -q 'The queue was re-pointed' "$GATE_LOG" \
       && [ "$st" = 9 ]; then
        record "b dnssd stall (live)" PASS "error shown, IP fallback offered, re-point confirmed, stuck job printed"
    else
        record "b dnssd stall (live)" FAIL "stall + fallback + printed job not shown: dialogs=$(tr '\n' '|' < "$GATE_LOG"); job state $st"
    fi

    # b2: live discovery finds nothing (the issue's machine: Bonjour filtered by
    # the router); the last recorded address is the only lead, and the watcher
    # still offers the fallback.
    GATE_LOG="$WORK/log/dialogs-record.log"; : > "$GATE_LOG"
    GATE_BROWSE_FILE="$WORK/browse-empty.txt"; : > "$GATE_BROWSE_FILE"
    GATE_RECORD="$WORK/records-record.json"
    cat > "$GATE_RECORD" <<EOF
{"gate-stall-record": {"address": "127.0.0.1", "port": $printer_port, "uri": "ipp://127.0.0.1:$printer_port/ipp/print", "resolved_at": $(date +%s)}}
EOF
    add_stalled_dnssd_queue gate-stall-record "Spaced Gate Record"
    since=$(date +%s)
    lpcups -d gate-stall-record "$WORK/mirror/data/testprint" >/dev/null 2>&1
    run_watcher gate-stall-record "$since" 5
    if grep -q 'The test page did not print' "$GATE_LOG" \
       && grep -q 'Re-point the queue' "$GATE_LOG" \
       && grep -q "127.0.0.1:$printer_port" "$GATE_LOG"; then
        record "b dnssd stall (recorded)" PASS "recorded address offered as fallback"
    else
        record "b dnssd stall (recorded)" FAIL "recorded fallback not offered: $(tr '\n' '|' < "$GATE_LOG")"
    fi

    # b3: nothing resolves and nothing is recorded - the watcher must still say
    # something, naming avahi-browse as the diagnostic (nothing silent).
    GATE_LOG="$WORK/log/dialogs-none.log"; : > "$GATE_LOG"
    GATE_BROWSE_FILE="$WORK/browse-empty.txt"
    GATE_RECORD="$WORK/records-none.json"; echo '{}' > "$GATE_RECORD"
    add_stalled_dnssd_queue gate-stall-none "Spaced Gate None"
    since=$(date +%s)
    lpcups -d gate-stall-none "$WORK/mirror/data/testprint" >/dev/null 2>&1
    run_watcher gate-stall-none "$since" 5
    if grep -q 'The test page did not print' "$GATE_LOG" \
       && grep -q 'could not be found on the network' "$GATE_LOG"; then
        record "b dnssd stall (no fallback)" PASS "stall reported, avahi-browse named as diagnostic"
    else
        record "b dnssd stall (no fallback)" FAIL "no diagnostic shown: $(tr '\n' '|' < "$GATE_LOG")"
    fi
}

# ---------------------------------------------------------------------------
# Case c: a stopped/unreachable printer must show an error and leave the job
# not silently pending (#495). The simulated printer is killed after the queue
# is added, so the device is unreachable when the job is submitted.
# ---------------------------------------------------------------------------
case_c() {
    local printer_port
    printer_port=$(free_port)
    local spool="$WORK/spool-case-c"
    mkdir -p "$spool"
    start_printer gate-unreach "$printer_port" "$spool" || { record "c unreachable printer" SKIP "ippeveprinter did not start"; return; }
    cups -x gate-unreach 2>/dev/null
    cups -p gate-unreach -v "ipp://127.0.0.1:$printer_port/ipp/print" -m everywhere -E >/dev/null 2>&1

    # Make the device unreachable: stop the simulated printer. Measured: the
    # CUPS ipp backend then retries the connection forever (state stays 5) and
    # no cupsd errorpolicy ends the job on its own, so "not left silently
    # pending" is what s1228i promises - the user is told, and once told the
    # job is answered (canceled), not left to rot in the queue.
    kill "$PRINTER_PID" >/dev/null 2>&1
    for _ in $(seq 8); do kill -0 "$PRINTER_PID" >/dev/null 2>&1 || break; sleep 0.25; done

    make_shim "$WORK/shim"
    GATE_LOG="$WORK/log/dialogs-unreach.log"; : > "$GATE_LOG"
    GATE_BROWSE_FILE="$WORK/browse-empty.txt"; : > "$GATE_BROWSE_FILE"
    GATE_RECORD="$WORK/records-unreach.json"; echo '{}' > "$GATE_RECORD"

    local since; since=$(date +%s)
    lpcups -d gate-unreach "$WORK/mirror/data/testprint" >/dev/null 2>&1
    # The job must not complete: the printer is gone. (A live printer finishes
    # in a few seconds; ten seconds of state 5 is the unreachable proof.)
    local st; st=$(wait_terminal gate-unreach 10)
    run_watcher gate-unreach "$since" 5

    if [ "$st" = 9 ]; then
        record "c unreachable printer" FAIL "job completed (state 9) on a dead printer"
        return
    fi
    # The error must be surfaced to the user, not swallowed.
    if ! grep -q 'The test page did not print' "$GATE_LOG"; then
        record "c unreachable printer" FAIL "job unfinished (state $st) but no error dialog surfaced"
        return
    fi
    # Answering the report: the job must be cancellable to a terminal state.
    CUPS_SERVER="localhost:$CUPS_PORT" python3 - gate-unreach <<'PY' || true
import sys, cups
conn = cups.Connection()
for jid in sorted(conn.getJobs("all")):
    try:
        attrs = conn.getJobAttributes(jid)
    except Exception:
        continue
    if attrs.get("job-printer-uri", "").endswith("/printers/" + sys.argv[1]):
        conn.cancelJob(jid)
PY
    st=$(wait_terminal gate-unreach 10)
    if [ "$st" = 7 ] || [ "$st" = 8 ]; then
        record "c unreachable printer" PASS "error shown: $(grep -o 'CUPS reported: \"[^\"]*\"' "$GATE_LOG" | head -1); job answered, terminal state $st"
    else
        record "c unreachable printer" FAIL "error shown but the job stayed in state $st after cancel"
    fi
}

# ---------------------------------------------------------------------------
# Case d (#455): the paper default follows the system locale. en_US -> Letter,
# en_GB/de_DE -> A4, via spaced-testpage-select on a staged root.
# ---------------------------------------------------------------------------
select_for() {
    # $1 root dir, $2 the locale line to write to etc/default/locale.
    local root="$1" locale_line="$2"
    mkdir -p "$root/etc/default"
    printf '%s\n' "$locale_line" > "$root/etc/default/locale"
    rm -f "$root/etc/papersize"
    LOCPATH="$WORK/locales/usr/lib/locale" "$SELECTOR" --root "$root" \
        >"$WORK/log/select-$(basename "$root").log" 2>&1
    readlink "$root/var/lib/spaced-linux/default-testpage.pdf" 2>/dev/null
}

case_d() {
    # Generate the three locales so the paper-height lookup is real, not a
    # fallback. They must be locale *directories*, not an archive: glibc 2.43
    # does not consult a locale-archive found through LOCPATH (measured - the
    # same archive reads Letter through the default path and falls back to the
    # C locale through LOCPATH), so the gate's LOCPATH would silently make
    # every locale A4 and the en_US case would fail for the wrong reason.
    # /usr/lib/locale is root-owned, so the gate's own prefix is the only
    # writable target; --no-archive needs its parent to exist first.
    mkdir -p "$WORK/locales/usr/lib/locale"
    local loc
    for loc in en_US de_DE en_GB; do
        localedef -i "/usr/share/i18n/locales/$loc" -f UTF-8 --no-archive \
            --prefix="$WORK/locales" "$loc.UTF-8" \
            >"$WORK/log/localedef-$loc.log" 2>&1 || true
    done
    local target
    target=$(select_for "$WORK/select-en-us" 'LANG="en_US.UTF-8"')
    case "$target" in
        *spaced-testpage-letter.pdf) record "d locale en_US" PASS "paper default follows en_US -> Letter" ;;
        *) record "d locale en_US" FAIL "en_US selected '${target:-nothing}', expected Letter" ;;
    esac
    target=$(select_for "$WORK/select-de-de" 'LC_PAPER="de_DE.UTF-8"')
    case "$target" in
        *spaced-testpage-a4.pdf) record "d locale de_DE" PASS "LC_PAPER de_DE -> A4" ;;
        *) record "d locale de_DE" FAIL "de_DE selected '${target:-nothing}', expected A4" ;;
    esac
    target=$(select_for "$WORK/select-en-gb" 'LANG="en_GB.UTF-8"')
    case "$target" in
        *spaced-testpage-a4.pdf) record "d locale en_GB" PASS "en_GB -> A4" ;;
        *) record "d locale en_GB" FAIL "en_GB selected '${target:-nothing}', expected A4" ;;
    esac
}

# ---------------------------------------------------------------------------
# Case e: a plain-text job and a PDF job from lp both complete on the driverless
# queue - the everyday print paths keep working.
# ---------------------------------------------------------------------------
case_e() {
    local printer_port
    printer_port=$(free_port)
    local spool="$WORK/spool-case-e"
    mkdir -p "$spool"
    start_printer gate-common "$printer_port" "$spool" || { record "e plain paths" SKIP "ippeveprinter did not start"; return; }
    cups -x gate-common 2>/dev/null
    cups -p gate-common -v "ipp://127.0.0.1:$printer_port/ipp/print" -m everywhere -E >/dev/null 2>&1

    printf 'Spaced printing gate text job.\n' > "$WORK/text-job.txt"
    lpcups -d gate-common "$WORK/text-job.txt" >/dev/null 2>&1
    local st; st=$(wait_terminal gate-common 40)
    if [ "$st" = 9 ]; then
        record "e text job" PASS "plain-text job completed"
    else
        record "e text job" FAIL "plain-text job ended in state $st, expected completed"
    fi

    rm -f "$spool"/*.pdf
    lpcups -d gate-common "$LETTER_PAGE" >/dev/null 2>&1
    st=$(wait_terminal gate-common 40)
    if [ "$st" = 9 ]; then
        record "e pdf job" PASS "PDF job completed"
    else
        record "e pdf job" FAIL "PDF job ended in state $st, expected completed"
    fi
}

# ---------------------------------------------------------------------------
# Case f (#495): every CUPS backend Spaced's package set promises exists and
# is executable - usb and the backend-available five (cups), ipp/ipps
# (cups-daemon, via cups), and smb (smbclient). dnssd is 0744-root on the
# system, so its executability is proved through the gate-owned ServerBin
# copy the scratch cupsd runs from.
# ---------------------------------------------------------------------------
case_f() {
    local b missing=() nonexec=()
    for b in usb ipp ipps dnssd socket lpd smb; do
        if [ ! -e "/usr/lib/cups/backend/$b" ]; then
            missing+=("$b")
        elif [ ! -x "/usr/lib/cups/backend/$b" ] && [ ! -x "$WORK/cupslib/backend/$b" ]; then
            nonexec+=("$b")
        fi
    done
    if [ "${#missing[@]}" -gt 0 ] || [ "${#nonexec[@]}" -gt 0 ]; then
        record "f backend coverage" FAIL "missing: ${missing[*]:-none}; not executable: ${nonexec[*]:-none}"
        return
    fi
    record "f backend coverage" PASS "usb ipp ipps dnssd socket lpd smb all present and executable"
}

# ---------------------------------------------------------------------------
# Case g (#495): ipp-usb, the daemon that serves USB-only IPP/AirPrint
# printers, is part of the image's package set and starts through a sysvinit
# init script - the Debian package ships only a systemd unit and a udev rule
# that triggers it. Where the machine also has ipp-usb installed, the
# installed init script is asserted too.
# ---------------------------------------------------------------------------
case_g() {
    if ! grep -q '^  - ipp-usb$' "$REPO/config/packages.yaml"; then
        record "g ipp-usb" FAIL "ipp-usb is not in config/packages.yaml's printing group"
        return
    fi
    local init="$REPO/overlays/etc/init.d/ipp-usb"
    if [ ! -f "$init" ] || ! grep -q '### BEGIN INIT INFO' "$init" \
       || ! grep -q '/usr/sbin/ipp-usb' "$init" || ! grep -q 'standalone' "$init"; then
        record "g ipp-usb" FAIL "no sysvinit init script for ipp-usb in the repo"
        return
    fi
    if ! grep -q 'etc/init.d/ipp-usb' "$REPO/scripts/iso/build-local-packages.sh" \
       || ! grep -q 'update-rc.d ipp-usb defaults' "$REPO/scripts/iso/configure.d/50-services-boot.sh" \
       || ! grep -q 'update-rc.d ipp-usb defaults' "$REPO/packages/spaced-mate-default-settings/DEBIAN/postinst"; then
        record "g ipp-usb" FAIL "the ipp-usb init script is not shipped or not started at boot"
        return
    fi
    # The script must really start a daemon, not only exist (issue #510).
    if ! (cd "$REPO/tests" && PYTHONDONTWRITEBYTECODE=1 python3 -m unittest test_ipp_usb_init) >/dev/null 2>&1; then
        record "g ipp-usb" FAIL "the init script does not start the daemon"
        return
    fi
    if ! dpkg-query -W -f='${Status}' ipp-usb 2>/dev/null | grep -q 'install ok installed'; then
        record "g ipp-usb" SKIP "image wiring asserted; ipp-usb is not installed here (apt install ipp-usb runs the runtime check)"
        return
    fi
    if [ ! -x /etc/init.d/ipp-usb ] || ! grep -q '### BEGIN INIT INFO' /etc/init.d/ipp-usb; then
        record "g ipp-usb" FAIL "ipp-usb is installed but /etc/init.d/ipp-usb is missing or not sysvinit"
        return
    fi
    record "g ipp-usb" PASS "image set + sysvinit init script + installed-system init script"
}

# ---------------------------------------------------------------------------
# Case h (#495): a PPD-based driver path, not only driverless - a file:
# queue with the generic PCL driver (pxlmono.ppd, cups-filters) renders the
# test page through the PPD filter chain (bannertopdf -> pdftopdf ->
# gstopxl -> gstoraster -> ghostscript, a cups-filters Depends) to a PXL/UCL
# stream. Measured: the file device needs its target to exist up front,
# because cupsd does not create it.
# ---------------------------------------------------------------------------
case_h() {
    local ppd=/usr/share/ppd/cupsfilters/pxlmono.ppd
    if [ ! -f "$ppd" ]; then
        record "h PPD driver path" SKIP "pxlmono.ppd is missing (apt install cups-filters)"
        return
    fi
    cups -x gate-ppd 2>/dev/null
    : > "$WORK/ppd-out.pxl"
    if ! cups -p gate-ppd -v "file:$WORK/ppd-out.pxl" -P "$ppd" -E; then
        record "h PPD driver path" FAIL "lpadmin could not add the PPD file: queue"
        return
    fi
    use_template "$LETTER_PAGE"
    lpcups -d gate-ppd "$WORK/mirror/data/testprint" >/dev/null 2>&1
    local st; st=$(wait_terminal gate-ppd 30)
    if [ "$st" != 9 ]; then
        record "h PPD driver path" FAIL "the PPD job did not complete (state $st)"
        return
    fi
    if [ ! -s "$WORK/ppd-out.pxl" ]; then
        record "h PPD driver path" FAIL "the job completed but the PPD output file is empty"
        return
    fi
    # PXL/UCL magic (ESC %-12345X) proves the PPD chain ran: a driverless
    # queue would have spooled PWG-Raster or PDF, not PCL.
    if [ "$(head -c 9 "$WORK/ppd-out.pxl" | od -An -tx1 | tr -d ' \n')" != "1b252d313233343558" ]; then
        record "h PPD driver path" FAIL "the PPD output is not a PXL/UCL stream"
        return
    fi
    record "h PPD driver path" PASS "pxlmono.ppd file: queue rendered $(wc -c < "$WORK/ppd-out.pxl") bytes of PXL"
}

# ---------------------------------------------------------------------------
# Case i (#495): a socket:// queue delivers the job to a local listener -
# the raw-TCP path a network printer uses. The python listener stands in for
# "nc -l", which is not part of the gate's dependency set.
# ---------------------------------------------------------------------------
case_i() {
    local ppd=/usr/share/ppd/cupsfilters/pxlmono.ppd
    if [ ! -f "$ppd" ]; then
        record "i socket listener" SKIP "pxlmono.ppd is missing (apt install cups-filters)"
        return
    fi
    local sport; sport=$(free_port)
    python3 - "$sport" "$WORK/socket-job.bin" <<'PY' >"$WORK/log/listener.log" 2>&1 &
import socket, sys
port = int(sys.argv[1]); out = sys.argv[2]
srv = socket.socket()
srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
srv.bind(("127.0.0.1", port))
srv.listen(1)
srv.settimeout(60)
try:
    conn, _ = srv.accept()
except Exception as exc:
    print("accept failed:", exc)
    sys.exit(1)
conn.settimeout(30)
data = b""
try:
    while len(data) < 8_000_000:
        chunk = conn.recv(65536)
        if not chunk:
            break
        data += chunk
except Exception as exc:
    print("recv ended:", exc)
with open(out, "wb") as fh:
    fh.write(data)
print("received", len(data), "bytes")
conn.close()
srv.close()
PY
    local listener=$!
    PIDS+=("$listener")
    sleep 0.5
    use_template "$LETTER_PAGE"
    cups -x gate-socket 2>/dev/null
    if ! cups -p gate-socket -v "socket://127.0.0.1:$sport" -P "$ppd" -E; then
        record "i socket listener" FAIL "lpadmin could not add the socket:// queue"
        return
    fi
    lpcups -d gate-socket "$WORK/mirror/data/testprint" >/dev/null 2>&1
    local st; st=$(wait_terminal gate-socket 30)
    for _ in $(seq 20); do
        [ -s "$WORK/socket-job.bin" ] && break
        sleep 0.5
    done
    if [ "$st" != 9 ]; then
        record "i socket listener" FAIL "the socket job did not complete (state $st)"
        return
    fi
    if [ ! -s "$WORK/socket-job.bin" ]; then
        record "i socket listener" FAIL "the job completed but the listener received nothing"
        return
    fi
    if [ "$(head -c 9 "$WORK/socket-job.bin" | od -An -tx1 | tr -d ' \n')" != "1b252d313233343558" ]; then
        record "i socket listener" FAIL "the listener did not receive a PXL/UCL stream"
        return
    fi
    record "i socket listener" PASS "socket:// queue delivered $(wc -c < "$WORK/socket-job.bin") bytes of PXL to the listener"
}

# ---------------------------------------------------------------------------
# Case j: cups-browsed with Spaced's conf keeps its RSS flat under discovery
# load (issue #495). The daemon runs four threads and glibc grows a separate
# mmap'd heap (thread arena) per thread under the discovery churn; on the
# reference machine the system daemon reached 3191 MiB and was earlyoom-killed.
# The shipped init wrapper (overlays/etc/init.d/cups-browsed) caps the arenas
# with MALLOC_ARENA_MAX=1; this case runs the daemon the same way against a
# simulated LAN printer on the scratch network and fails if RSS passes 100 MB
# or grows over 5 MB/min in three minutes.
# ---------------------------------------------------------------------------
case_j() {
    if ! pgrep -x avahi-daemon >/dev/null 2>&1; then
        record "j cups-browsed memory" SKIP "avahi-daemon is not running, dnssd:// Cannot resolve here"
        return
    fi
    local browsed=/usr/sbin/cups-browsed
    if [ ! -x "$browsed" ]; then
        record "j cups-browsed memory" SKIP "cups-browsed is missing (apt install cups-browsed runs the runtime check)"
        return
    fi

    local printer_port; printer_port=$(free_port)
    local spool="$WORK/spool-case-j"
    mkdir -p "$spool"
    start_printer gate-rss "$printer_port" "$spool" || { record "j cups-browsed memory" SKIP "ippeveprinter did not start"; return; }

    # The gate's ServerBin has no dbus notifier; cups-browsed subscribes for
    # CUPS events, so give the scratch cupsd one, as the system image has.
    ln -sfn /usr/lib/cups/notifier "$WORK/cupslib/notifier"

    # Spaced's conf: the two directives spaced-configure-printing writes.
    cat > "$WORK/cups-browsed-case-j.conf" <<EOF
BrowseRemoteProtocols dnssd
CreateIPPPrinterQueues All
CacheDir $WORK/cache
EOF

    # CUPS_SERVER is the variable cups-browsed and libcups read (not
    # CUPSD_SERVER); MALLOC_ARENA_MAX=1 mirrors the shipped init wrapper.
    CUPS_SERVER="localhost:$CUPS_PORT" MALLOC_ARENA_MAX=1 \
        "$browsed" -c "$WORK/cups-browsed-case-j.conf" >"$WORK/log/cups-browsed-j.log" 2>&1 &
    PIDS+=("$!")
    local browsed_pid=$!

    # Sample VmRSS every 5 s for three minutes.
    local -a samples=()
    local v
    for _ in $(seq 36); do
        sleep 5
        v=$(awk '/^VmRSS:/{print $2}' "/proc/$browsed_pid/status" 2>/dev/null)
        [ -n "$v" ] && samples+=("$v")
    done

    if [ "${#samples[@]}" -lt 30 ]; then
        record "j cups-browsed memory" FAIL "the daemon did not stay running (${#samples[@]} of 36 samples)"
        return
    fi

    local max=0 min=999999999999
    for v in "${samples[@]}"; do
        [ "$v" -gt "$max" ] && max=$v
        [ "$v" -lt "$min" ] && min=$v
    done
    # The 36 samples span 175 s between the first and the last.
    local growth; growth=$(awk -v max="$max" -v min="$min" 'BEGIN{printf "%.2f", (max-min)/1024/(175/60)}')

    # Discovery must still work: the simulator's queue has to exist while the
    # daemon runs (it releases the generated queues when it stops).
    local queues; queues=$(lpstat_cups -p 2>/dev/null | grep -c "gate_rss")

    if [ "$max" -gt 102400 ]; then
        record "j cups-browsed memory" FAIL "RSS peaked at $((max/1024)) MB (limit 100 MB)"
    elif awk -v g="$growth" 'BEGIN{exit !(g > 5)}'; then
        record "j cups-browsed memory" FAIL "RSS grew ${growth} MB/min (limit 5)"
    elif [ "$queues" -eq 0 ]; then
        record "j cups-browsed memory" FAIL "no gate_rss queue on the scratch cupsd - discovery did not run"
    else
        record "j cups-browsed memory" PASS "RSS flat (peak $((max/1024)) MB, ${growth} MB/min), gate_rss discovered"
    fi
}

# ---------------------------------------------------------------------------
GATE_START=$(date +%s)
echo "printing-gate: scratch CUPS on port $CUPS_PORT, simulating driverless printers"
if ! start_cupsd; then
    echo "printing-gate: FAIL - scratch cupsd did not start" >&2
    exit 1
fi

case_a
case_b
case_c
case_d
case_e
case_f
case_g
case_h
case_i
case_j

ELAPSED=$(( $(date +%s) - GATE_START ))
echo
if [ "$FAILURES" -gt 0 ]; then
    echo "printing-gate: FAIL - $FAILURES case(s) failed in ${ELAPSED}s"
    exit 1
fi
if [ "$SKIPPED" -gt 0 ]; then
    [ "$REQUIRE_ALL" = 0 ] || {
        echo "printing-gate: FAIL - $SKIPPED case(s) were skipped, and this run needs all of them"
        exit 1
    }
    echo "printing-gate: PASS - $SKIPPED case(s) SKIPPED, the others green in ${ELAPSED}s"
    exit 0
fi
echo "printing-gate: PASS - all printing cases green in ${ELAPSED}s"
exit 0
