#!/bin/bash
# Spaced issue #643: the installed-system benchmark behind #641, #657, #658
# and #610. One VM at a time, alternating the candidates, on private qcow2
# overlays of prepared installed disks.
set -euo pipefail

usage() {
    cat >&2 <<'USAGE'
Usage: installed-bench.sh RUNS LABEL=DISK [LABEL=DISK ...]

Each DISK is an installed Spaced system (qcow2) whose user SPACED_BENCH_USER
(default "tester") has logged in once, so Welcome has already been shown and
the fresh-install snapshot exists. DISK is never written: a prepared overlay
(autologin for the user, then a clean shutdown) is built per LABEL, and every
run boots its own throwaway overlay on top of it.

RUNS rounds; each round boots every LABEL once, in turn (baseline and
candidate alternate on the same host). Per run (4 vCPUs, 8 GiB, virtio disk,
std VGA, user networking, QEMU's own BIOS):
  desktop_s   QEMU start -> first screen frame matching the settled desktop
              (wallpaper and populated panel), frames every 250 ms
  ready_s     QEMU start -> mate-panel, caja and compiz all running
  used_mib    MemTotal - MemAvailable at guest uptime 300 s
  pids        numeric /proc entries at guest uptime 300 s
  ctxt_s      context switches/s over the next 300 s (/proc/stat)
  cpu_pct     busy share of all vCPUs over the same 300 s: user+nice+system+
              irq+softirq+steal minus guest/guest_nice (no idle, no iowait,
              no double-counted guest ticks)
  terminal_s  mate-terminal launch -> its window mapped (after the idle window)
Results: OUT/results.tsv (one row per run, unrounded) and OUT/summary.txt
(median, p95, worst per LABEL). A run with a missing frame, a probe timeout or
an empty value fails the batch (exit 1); its files are kept.

Settings: SPACED_BENCH_DIR (build/vm-tests/installed-bench),
SPACED_BENCH_SSH_PORT (2243), SPACED_BENCH_IDLE_AT (300),
SPACED_BENCH_WINDOW (300), SPACED_LIVE_ROOT_PASSWORD (spaced),
SPACED_BENCH_RAM (8192; anything else is a smoke test, not a benchmark).

Exit codes: 0 = every run measured, 1 = a run failed, 2 = could not run.
USAGE
}

RUNS=${1:-}
if ! [[ "$RUNS" =~ ^[0-9]+$ ]] || [ "$RUNS" -lt 1 ] || [ $# -lt 2 ]; then usage; exit 2; fi
shift

SCRIPT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
QEMU_DIR=$(cd "$SCRIPT_DIR/../qemu" && pwd)
# shellcheck source=../qemu/common.sh
. "$QEMU_DIR/common.sh"

USER_NAME=${SPACED_BENCH_USER:-tester}
SSH_PORT=${SPACED_BENCH_SSH_PORT:-2243}
IDLE_AT=${SPACED_BENCH_IDLE_AT:-300}
WINDOW=${SPACED_BENCH_WINDOW:-300}
ROOT_PASSWORD=${SPACED_LIVE_ROOT_PASSWORD:-spaced}
RAM=${SPACED_BENCH_RAM:-8192}
CPUS=4
DISK_BOOT_TIMEOUT=420
for value in "$SSH_PORT" "$IDLE_AT" "$WINDOW" "$RAM"; do
    [[ "$value" =~ ^[0-9]+$ ]] || { echo "Invalid numeric setting: $value" >&2; exit 2; }
done
for tool in qemu-system-x86_64 qemu-img sshpass ssh python3; do
    command -v "$tool" >/dev/null || { echo "$tool is required" >&2; exit 2; }
done
[ -e /dev/kvm ] || { echo "This needs KVM (/dev/kvm)" >&2; exit 2; }
python3 -c 'import PIL' 2>/dev/null || { echo "python3-pil is required" >&2; exit 2; }

OUT=${SPACED_BENCH_DIR:-$PROJECT_ROOT/build/vm-tests/installed-bench}
mkdir -p "$OUT"
OUT=$(cd "$OUT" && pwd)
LABELS=()
declare -A SRC
for pair in "$@"; do
    label=${pair%%=*}
    disk=${pair#*=}
    [[ "$label" =~ ^[A-Za-z0-9._-]+$ ]] || { echo "Invalid label: $label" >&2; exit 2; }
    [ -f "$disk" ] || { echo "No such disk: $disk" >&2; exit 2; }
    qemu-img check -q "$disk" || { echo "Disk chain check failed: $disk" >&2; exit 2; }
    LABELS+=("$label")
    SRC[$label]=$(cd "$(dirname "$disk")" && pwd)/$(basename "$disk")
done
free_gib=$(df -BG --output=avail "$OUT" | tail -1 | tr -dc 0-9)
[ "$free_gib" -ge 20 ] || { echo "Need 20 GiB free in $OUT (have ${free_gib} GiB)" >&2; exit 2; }

QEMU_PID=''
guest_ssh() {
    SSHPASS="$ROOT_PASSWORD" sshpass -e ssh -p "$SSH_PORT" -o ConnectTimeout=10 \
        -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR root@127.0.0.1 "$@"
}
ssh_up() { guest_ssh true </dev/null >/dev/null 2>&1; }
kill_vm() {
    if [ -n "$QEMU_PID" ] && kill -0 "$QEMU_PID" 2>/dev/null; then
        kill "$QEMU_PID" 2>/dev/null || true
        for _ in $(seq 1 25); do kill -0 "$QEMU_PID" 2>/dev/null || break; sleep 0.2; done
        kill -KILL "$QEMU_PID" 2>/dev/null || true
    fi
    QEMU_PID=''
}
trap kill_vm EXIT
start_vm() { # start_vm DISK DIR
    qemu-system-x86_64 -enable-kvm -cpu host -m "$RAM" -smp "$CPUS" \
        -device qemu-xhci,id=xhci -device usb-kbd,bus=xhci.0 -device usb-tablet,bus=xhci.0 \
        -nic "user,model=virtio-net-pci,hostfwd=tcp:127.0.0.1:$SSH_PORT-:22" \
        -rtc base=utc -vga std -global VGA.vgamem_mb=64 -display none \
        -qmp "unix:$2/qmp.sock,server=on,wait=off" -serial "file:$2/serial.log" \
        -drive "if=virtio,file=$1" -boot order=c > "$2/qemu.log" 2>&1 &
    QEMU_PID=$!
}
wait_ssh() { # wait_ssh SECONDS
    local started=$SECONDS
    while (( SECONDS - started < $1 )); do
        ssh_up && return 0
        kill -0 "$QEMU_PID" 2>/dev/null || return 1
        sleep 1
    done
    return 1
}
shutdown_vm() {
    guest_ssh '(sleep 1; poweroff) >/dev/null 2>&1 &' </dev/null >/dev/null 2>&1 || true
    for _ in $(seq 1 90); do kill -0 "$QEMU_PID" 2>/dev/null || break; sleep 1; done
    kill_vm
}

# Prepared overlay per LABEL: autologin for the user, Welcome already shown.
for label in "${LABELS[@]}"; do
    prep="$OUT/$label-prepared.qcow2"
    pdir="$OUT/$label-prepare"
    rm -rf "$pdir" "$prep"; mkdir -p "$pdir"
    qemu-img create -q -f qcow2 -F qcow2 -b "${SRC[$label]}" "$prep"
    start_vm "$prep" "$pdir"
    wait_ssh "$DISK_BOOT_TIMEOUT" || { echo "$label: no SSH while preparing" >&2; exit 2; }
    guest_ssh "set -e; id '$USER_NAME' >/dev/null; home=\$(getent passwd '$USER_NAME' | cut -d: -f6)
        install -d /etc/lightdm/lightdm.conf.d
        printf '[Seat:*]\\nautologin-user=%s\\nautologin-user-timeout=0\\n' '$USER_NAME' > /etc/lightdm/lightdm.conf.d/90-spaced-bench.conf
        runuser -u '$USER_NAME' -- sh -c 'mkdir -p ~/.config/spaced-linux && touch ~/.config/spaced-linux/welcome-shown'
        ls /timeshift/snapshots 2>/dev/null | head -n1 > /root/bench-snapshot.txt || true
        cat /etc/spaced-release 2>/dev/null | head -n1 || true" </dev/null > "$pdir/prepare.log" 2>&1 \
        || { echo "$label: could not prepare (see $pdir/prepare.log)" >&2; exit 2; }
    shutdown_vm
    echo "$label: prepared $(head -n1 "$pdir/prepare.log")"
done

# Frames every 250 ms from QEMU start; prints the first frame that matches the
# settled desktop (reference = the frame 20 s after the guest reports ready).
frames_py=$(cat <<'PY'
import json, os, socket, sys, time
from PIL import Image, ImageChops, ImageStat
qmp_path, out_dir, t0, ready_file = sys.argv[1], sys.argv[2], float(sys.argv[3]), sys.argv[4]
os.makedirs(out_dir, exist_ok=True)
def connect():
    for _ in range(200):
        try:
            s = socket.socket(socket.AF_UNIX); s.connect(qmp_path)
            f = s.makefile('rwb'); json.loads(f.readline())
            f.write(b'{"execute":"qmp_capabilities"}\n'); f.flush(); json.loads(f.readline())
            return f
        except OSError:
            time.sleep(0.05)
    raise SystemExit("no QMP socket")
f = connect()
thumbs = []; ready_at = None; ppm = os.path.join(out_dir, 'cur.ppm')
while True:
    t = time.monotonic() - t0
    f.write(json.dumps({'execute': 'screendump', 'arguments': {'filename': ppm}}).encode() + b'\n'); f.flush()
    while True:
        r = json.loads(f.readline())
        if 'return' in r or 'error' in r: break
    try:
        im = Image.open(ppm).convert('L').resize((160, 100))
        thumbs.append((t, im))
    except OSError:
        pass
    if ready_at is None and os.path.exists(ready_file): ready_at = t
    if ready_at is not None and t > ready_at + 20: break
    if t > 400: raise SystemExit("desktop never settled")
    time.sleep(max(0.0, 0.25 - ((time.monotonic() - t0) - t)))
ref = thumbs[-1][1]; ref.save(os.path.join(out_dir, 'reference.png'))
def diff(a, b, box=None):
    if box: a, b = a.crop(box), b.crop(box)
    return ImageStat.Stat(ImageChops.difference(a, b)).mean[0]
# The whole screen and, on their own, the top and bottom strips where panels
# live: a thin empty panel barely moves a whole-screen average.
strips = [(0, 0, 160, 6), (0, 94, 160, 100)]
for t, im in thumbs:
    if diff(im, ref) < 4.0 and all(diff(im, ref, b) < 6.0 for b in strips):
        im.save(os.path.join(out_dir, 'first-desktop.png'))
        print(f"{t:.3f} {len(thumbs)}")
        break
else:
    raise SystemExit("no frame matched the settled desktop")
PY
)

printf 'label\trun\tdesktop_s\tready_s\tused_mib\tpids\tctxt_s\tcpu_pct\tterminal_s\n' > "$OUT/results.tsv"
FAILS=0
# Two "s" lines from the guest: the 10 cpu counters, ctxt, uptime seconds.
STAT_PY='import sys
rows=[l.split()[1:] for l in sys.stdin if l.startswith("s ")]
(a,b)=[(list(map(int,r[:10])),int(r[10]),float(r[11])) for r in rows]
d=[y-x for x,y in zip(a[0],b[0])]
user,nice,system,idle,iowait,irq,softirq,steal,guest,guest_nice=d
busy=user+nice+system+irq+softirq+steal-guest-guest_nice
print(f"{(b[1]-a[1])/(b[2]-a[2]):.6f} {100.0*busy/(busy+idle+iowait):.6f}")'
for run in $(seq 1 "$RUNS"); do
    for label in "${LABELS[@]}"; do
        rdir="$OUT/runs/$label-$run"
        rm -rf "$rdir"; mkdir -p "$rdir"
        qemu-img create -q -f qcow2 -F qcow2 -b "$OUT/$label-prepared.qcow2" "$rdir/disk.qcow2"
        t0=$(python3 -c 'import time; print(time.monotonic())')
        start_vm "$rdir/disk.qcow2" "$rdir"
        python3 -c "$frames_py" "$rdir/qmp.sock" "$rdir/frames" "$t0" "$rdir/ready" > "$rdir/frames.txt" 2> "$rdir/frames.err" &
        fpid=$!
        ready_s=''
        if wait_ssh "$DISK_BOOT_TIMEOUT"; then
            for _ in $(seq 1 240); do
                if guest_ssh 'pgrep -x mate-panel && pgrep -x caja && pgrep -x compiz' </dev/null >/dev/null 2>&1; then
                    ready_s=$(python3 -c "import time; print(f'{time.monotonic()-$t0:.3f}')")
                    touch "$rdir/ready"; break
                fi
                sleep 0.5
            done
        fi
        wait "$fpid" || true
        desktop_s=$(cut -d' ' -f1 "$rdir/frames.txt" 2>/dev/null || true)
        used=''; pids=''; ctxt=''; cpu=''; term=''
        if [ -n "$ready_s" ]; then
            guest_ssh "while [ \$(cut -d. -f1 /proc/uptime) -lt $IDLE_AT ]; do sleep 1; done
                awk '/MemTotal/{t=\$2}/MemAvailable/{a=\$2}END{printf \"%.3f\\n\",(t-a)/1024}' /proc/meminfo
                ls /proc | grep -c '^[0-9]*\$'
                echo \"s \$(grep '^cpu ' /proc/stat | cut -d' ' -f3-) \$(grep '^ctxt' /proc/stat | cut -d' ' -f2) \$(cut -d' ' -f1 /proc/uptime)\"
                sleep $WINDOW
                echo \"s \$(grep '^cpu ' /proc/stat | cut -d' ' -f3-) \$(grep '^ctxt' /proc/stat | cut -d' ' -f2) \$(cut -d' ' -f1 /proc/uptime)\"" \
                </dev/null > "$rdir/idle.txt" 2>&1 || true
            used=$(sed -n 1p "$rdir/idle.txt"); pids=$(sed -n 2p "$rdir/idle.txt")
            if [ "$(grep -c '^s ' "$rdir/idle.txt")" -eq 2 ]; then
                read -r ctxt cpu < <(python3 -c "$STAT_PY" < "$rdir/idle.txt") || true
            fi
            term=$(guest_ssh "pid=\$(pgrep -u '$USER_NAME' -x mate-panel | head -n1)
                env_args=\$(tr '\\0' '\\n' < /proc/\$pid/environ | grep -E '^(DISPLAY|XAUTHORITY|DBUS_SESSION_BUS_ADDRESS|XDG_RUNTIME_DIR|HOME)=' | tr '\\n' ' ')
                s=\$(date +%s.%N); runuser -u '$USER_NAME' -- env \$env_args setsid -f mate-terminal --disable-factory --title=bench-terminal </dev/null >/dev/null 2>&1
                # Found by its process, not its title: from 1.27 the shell renames the
                # window (user@host: dir) as soon as it starts.
                for i in \$(seq 1 300); do tp=\$(pgrep -n -u '$USER_NAME' -f 'title=bench-terminal'); [ -n \"\$tp\" ] && runuser -u '$USER_NAME' -- env \$env_args xdotool search --onlyvisible --pid \"\$tp\" >/dev/null 2>&1 && break; sleep 0.05; done
                e=\$(date +%s.%N); pkill -u '$USER_NAME' -f 'title=bench-terminal' || true
                [ \$i -lt 300 ] && echo \"\$s \$e\" | awk '{printf \"%.3f\\n\", \$2-\$1}'" </dev/null 2>/dev/null || true)
        fi
        shutdown_vm
        row="$label	$run	${desktop_s:-}	${ready_s:-}	${used:-}	${pids:-}	${ctxt:-}	${cpu:-}	${term:-}"
        printf '%s\n' "$row" >> "$OUT/results.tsv"
        echo "run $run $label: desktop=${desktop_s:-?}s ready=${ready_s:-?}s used=${used:-?}MiB pids=${pids:-?} ctxt=${ctxt:-?}/s cpu=${cpu:-?}% terminal=${term:-?}s"
        if [ -z "$desktop_s" ] || [ -z "$ready_s" ] || [ -z "$used" ] || [ -z "$pids" ] || [ -z "$ctxt" ] || [ -z "$cpu" ] || [ -z "$term" ]; then
            echo "FAIL: run $run $label is missing a value; files kept in $rdir" >&2
            FAILS=$((FAILS + 1))
        else
            rm -f "$rdir/disk.qcow2"
        fi
    done
done

python3 - "$OUT/results.tsv" > "$OUT/summary.txt" <<'PY'
import csv, statistics, sys
rows = list(csv.DictReader(open(sys.argv[1]), delimiter='\t'))
cols = ['desktop_s', 'ready_s', 'used_mib', 'pids', 'ctxt_s', 'cpu_pct', 'terminal_s']
for label in dict.fromkeys(r['label'] for r in rows):
    print(f"== {label}")
    for c in cols:
        v = sorted(float(r[c]) for r in rows if r['label'] == label and r[c])
        if not v:
            print(f"  {c:11s} no data"); continue
        p95 = v[min(len(v) - 1, int(round(0.95 * (len(v) - 1))))]
        print(f"  {c:11s} n={len(v):2d} median={statistics.median(v):.4f} p95={p95:.4f} worst={max(v):.4f} min={min(v):.4f}")
PY
cat "$OUT/summary.txt"
[ "$FAILS" -eq 0 ] || exit 1
