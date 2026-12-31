#!/bin/bash
# Spaced issue #645: what Compiz, Xorg and mate-screensaver do before, during
# and after a screen lock. One installed boot, four matched windows:
#   unlocked   the idle desktop
#   locked     mate-screensaver-command --lock, screen still on
#   blanked    locked and DPMS forced off (xset dpms force off)
#   unlocked2  lock dropped (mate-screensaver-command -d), screen woken:
#              the same idle desktop as the first window
# Per window and process: context switches/s (voluntary + involuntary from
# /proc/PID/status), CPU jiffies/s (/proc/PID/stat utime+stime) and PSS MiB
# (/proc/PID/smaps_rollup), plus X property traffic counted with xev on the
# root window. Nothing is changed in the guest except the lock itself.
set -euo pipefail

usage() {
    cat >&2 <<'USAGE'
Usage: lock-idle-trace.sh DISK [WINDOW_SECONDS=120]

DISK is an installed Spaced system (qcow2) whose user SPACED_TRACE_USER
(default "tester", password SPACED_TRACE_PASSWORD, default
"spacedtest1": the test install's) has logged in once. It is never written: the trace boots a
qcow2 overlay with autologin for that user. After guest uptime 300 s it
measures four WINDOW_SECONDS windows (unlocked, locked, blanked, unlocked2)
and prints one line per window and process:
  WINDOW PROCESS ctxt_s=<n> cpu_jiffies_s=<n> pss_mib=<n> root_events=<n>
Output also lands in SPACED_TRACE_DIR (build/vm-tests/lock-trace)/trace.txt.
Exit codes: 0 = traced, 1 = a probe failed, 2 = could not run.
USAGE
}

SRC_DISK=${1:-}
WINDOW=${2:-120}
[ -n "$SRC_DISK" ] && [ -f "$SRC_DISK" ] && [[ "$WINDOW" =~ ^[0-9]+$ ]] || { usage; exit 2; }

SCRIPT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
QEMU_DIR=$(cd "$SCRIPT_DIR/../qemu" && pwd)
# shellcheck source=../qemu/common.sh
. "$QEMU_DIR/common.sh"

USER_NAME=${SPACED_TRACE_USER:-tester}
USER_PASSWORD=${SPACED_TRACE_PASSWORD:-spacedtest1}
SSH_PORT=${SPACED_TRACE_SSH_PORT:-2244}
ROOT_PASSWORD=${SPACED_LIVE_ROOT_PASSWORD:-spaced}
RAM=${SPACED_TRACE_RAM:-8192}
OUT=${SPACED_TRACE_DIR:-$PROJECT_ROOT/build/vm-tests/lock-trace}
mkdir -p "$OUT"
OUT=$(cd "$OUT" && pwd)
SRC_DISK=$(cd "$(dirname "$SRC_DISK")" && pwd)/$(basename "$SRC_DISK")
rm -f "$OUT/disk.qcow2" "$OUT/trace.txt"
qemu-img create -q -f qcow2 -F qcow2 -b "$SRC_DISK" "$OUT/disk.qcow2"

QEMU_PID=''
guest_ssh() {
    SSHPASS="$ROOT_PASSWORD" sshpass -e ssh -p "$SSH_PORT" -o ConnectTimeout=10 \
        -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR root@127.0.0.1 "$@"
}
kill_vm() { [ -z "$QEMU_PID" ] || { kill "$QEMU_PID" 2>/dev/null || true; wait "$QEMU_PID" 2>/dev/null || true; }; QEMU_PID=''; }
trap kill_vm EXIT
start_vm() {
    qemu-system-x86_64 -enable-kvm -cpu host -m "$RAM" -smp 4 \
        -device qemu-xhci,id=xhci -device usb-kbd,bus=xhci.0 -device usb-tablet,bus=xhci.0 \
        -nic "user,model=virtio-net-pci,hostfwd=tcp:127.0.0.1:$SSH_PORT-:22" \
        -rtc base=utc -vga std -global VGA.vgamem_mb=64 -display none \
        -serial "file:$OUT/serial.log" -drive "if=virtio,file=$OUT/disk.qcow2" -boot order=c > "$OUT/qemu.log" 2>&1 &
    QEMU_PID=$!
}
wait_ssh() {
    for _ in $(seq 1 420); do
        guest_ssh true </dev/null >/dev/null 2>&1 && return 0
        kill -0 "$QEMU_PID" 2>/dev/null || return 1
        sleep 1
    done
    return 1
}

# Boot once to set autologin, then reboot into the measured session.
start_vm
wait_ssh || { echo "no SSH" >&2; exit 2; }
guest_ssh "install -d /etc/lightdm/lightdm.conf.d && printf '[Seat:*]\\nautologin-user=%s\\nautologin-user-timeout=0\\n' '$USER_NAME' > /etc/lightdm/lightdm.conf.d/90-spaced-trace.conf && (sleep 1; reboot) >/dev/null 2>&1 &" </dev/null
sleep 10
wait_ssh || { echo "no SSH after reboot" >&2; exit 2; }

# The guest side: runs every window itself so SSH traffic stays out of the counts.
guest_ssh "cat > /root/lock-trace.sh" <<GUEST
#!/bin/bash
set -u
U=$USER_NAME
PW='$USER_PASSWORD'
W=$WINDOW
while [ \$(cut -d. -f1 /proc/uptime) -lt 300 ]; do sleep 1; done
pid=\$(pgrep -u \$U -x mate-panel | head -n1)
[ -n "\$pid" ] || { echo "no session for \$U"; exit 1; }
env_args=\$(tr '\\0' '\\n' < /proc/\$pid/environ | grep -E '^(DISPLAY|XAUTHORITY|DBUS_SESSION_BUS_ADDRESS|XDG_RUNTIME_DIR|HOME)=' | tr '\\n' ' ')
as_user() { runuser -u \$U -- env \$env_args "\$@"; }
# comm is truncated to 15 characters: mate-screensaver is "mate-screensave".
procs() { for n in compiz Xorg mate-screensave; do echo "\$n \$(pgrep -x \$n | head -n1)"; done; }
snap() { # name pid -> ctxt jiffies
    awk '/^voluntary_ctxt_switches|^nonvoluntary_ctxt_switches/{s+=\$2}END{printf "%d ",s}' /proc/\$2/status
    awk '{printf "%d\\n", \$14+\$15}' /proc/\$2/stat
}
measure() { # window name
    local name=\$1
    procs > /tmp/trace-procs
    while read -r n p; do [ -n "\$p" ] && echo "\$n \$p \$(snap \$n \$p)"; done < /tmp/trace-procs > /tmp/trace-a
    as_user timeout \$W stdbuf -oL xev -root -event property 2>/dev/null | grep -c '^PropertyNotify' > /tmp/trace-ev &
    sleep \$W; wait
    while read -r n p c j; do
        read -r c2 j2 < <(snap \$n \$p)
        pss=\$(awk '/^Pss:/{printf "%.1f", \$2/1024}' /proc/\$p/smaps_rollup)
        awk -v w=\$name -v n=\$n -v c=\$c -v c2=\$c2 -v j=\$j -v j2=\$j2 -v W=\$W -v pss=\$pss -v ev=\$(cat /tmp/trace-ev) \
            'BEGIN{printf "%s %s ctxt_s=%.3f cpu_jiffies_s=%.3f pss_mib=%s root_events=%s\\n", w, n, (c2-c)/W, (j2-j)/W, pss, ev}'
    done < /tmp/trace-a
}
measure unlocked
as_user mate-screensaver-command --lock >/dev/null 2>&1; sleep 5
as_user mate-screensaver-command -q | head -n1
measure locked
as_user xset dpms force off; sleep 2
measure blanked
as_user xset dpms force on; as_user mate-screensaver-command -d >/dev/null 2>&1; sleep 3
# -d only raises the unlock dialog: type the user's password like a person would.
as_user xdotool type --delay 90 "\$PW"; as_user xdotool key Return; sleep 5
state=\$(as_user mate-screensaver-command -q | head -n1)
echo "\$state"
case "\$state" in *inactive*) ;; *) echo "still locked: cannot measure unlocked2"; exit 1;; esac
measure unlocked2
GUEST
guest_ssh "bash /root/lock-trace.sh" </dev/null | tee "$OUT/trace.txt"
guest_ssh '(sleep 1; poweroff) >/dev/null 2>&1 &' </dev/null >/dev/null 2>&1 || true
grep -q '^unlocked2 compiz ' "$OUT/trace.txt" || { echo "FAIL: the trace is incomplete" >&2; exit 1; }
