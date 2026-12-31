#!/bin/bash
# Spaced issue #659: BOOTS consecutive normal boots of one installed system,
# with persistent state. Each boot must give the user a working desktop
# session, terminal, sound server and network on the same kernel, after a
# clean shutdown of the boot before. The first failed boot ends the streak.
set -euo pipefail

usage() {
    cat >&2 <<'USAGE'
Usage: installed-boot-streak.sh DISK [BOOTS=100]

DISK is an installed Spaced system (qcow2), e.g. the disk the multi-user gate
installs. It is never written: the streak boots a qcow2 overlay on top of it
(qemu-img create -b DISK), so state persists from boot to boot while DISK
stays clean. The first boot sets up autologin for SPACED_STREAK_USER
(default "tester") in the overlay.

Every boot N must pass, in order:
  ssh      the guest answers with a new boot id (it really rebooted)
  clean    the boot before ended with a clean shutdown (no "crash" in last -x)
  kernel   uname -r equals the kernel of boot 1
  panel    the user's mate-panel runs within SPACED_STREAK_SESSION_TIMEOUT s
  x        the user's X display answers (xprop -root _NET_ACTIVE_WINDOW)
  terminal mate-terminal --version runs as the user
  sound    pactl info as the user names a server
  network  the guest has a global IPv4 address and a route out
then reboots with "reboot". OUT/boots.log gets one line per boot:
  boot N PASS|FAIL <check> panel=<seconds from reboot to panel>

SPACED_STREAK_BREAK_AT=K makes mate-terminal unrunnable in the overlay just
before boot K's terminal check, so boot K must fail: the proof that a bad boot
ends the streak with exit 1.

Settings: SPACED_STREAK_DIR (default build/vm-tests/boot-streak),
SPACED_STREAK_SSH_PORT (default 2241), SPACED_QEMU_RAM (4096),
SPACED_QEMU_CPUS (4), SPACED_LIVE_ROOT_PASSWORD (spaced).

Exit codes: 0 = all BOOTS passed (last line "RESULT: PASS boots=N"),
1 = a boot failed, 2 = could not run.
USAGE
}

SRC_DISK=${1:-}
BOOTS=${2:-100}
if [ -z "$SRC_DISK" ] || [ "$SRC_DISK" = "-h" ] || [ "$SRC_DISK" = "--help" ]; then
    usage
    exit 2
fi
[ -f "$SRC_DISK" ] || { echo "No such disk: $SRC_DISK" >&2; exit 2; }

SCRIPT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
# shellcheck source=common.sh
. "$SCRIPT_DIR/common.sh"

USER_NAME=${SPACED_STREAK_USER:-tester}
SSH_PORT=${SPACED_STREAK_SSH_PORT:-2241}
RAM=${SPACED_QEMU_RAM:-4096}
CPUS=${SPACED_QEMU_CPUS:-4}
ROOT_PASSWORD=${SPACED_LIVE_ROOT_PASSWORD:-spaced}
DISK_BOOT_TIMEOUT=${SPACED_INSTALLED_BOOT_TIMEOUT:-420}
SESSION_TIMEOUT=${SPACED_STREAK_SESSION_TIMEOUT:-180}
BREAK_AT=${SPACED_STREAK_BREAK_AT:-0}
POLL=${SPACED_VM_POLL:-5}

for value in "$BOOTS" "$SSH_PORT" "$RAM" "$CPUS" "$DISK_BOOT_TIMEOUT" "$SESSION_TIMEOUT" "$BREAK_AT" "$POLL"; do
    [[ "$value" =~ ^[0-9]+$ ]] || { echo "Invalid numeric setting: $value" >&2; exit 2; }
done
[ "$BOOTS" -ge 1 ] || { echo "BOOTS must be at least 1" >&2; exit 2; }
[[ "$USER_NAME" =~ ^[a-z_][a-z0-9_-]*$ ]] || { echo "Invalid user name: $USER_NAME" >&2; exit 2; }
for tool in qemu-system-x86_64 qemu-img sshpass ssh; do
    command -v "$tool" >/dev/null || { echo "$tool is required" >&2; exit 2; }
done
[ -e /dev/kvm ] || { echo "This needs KVM (/dev/kvm)" >&2; exit 2; }

OUT=${SPACED_STREAK_DIR:-$PROJECT_ROOT/build/vm-tests/boot-streak}
mkdir -p "$OUT"
OUT=$(cd "$OUT" && pwd)
SRC_DISK=$(cd "$(dirname "$SRC_DISK")" && pwd)/$(basename "$SRC_DISK")
DISK="$OUT/streak-overlay.qcow2"
QMP_SOCKET="$OUT/qmp.sock"
PAGES="$OUT/pages"
LOG="$OUT/boots.log"
rm -f "$DISK" "$LOG" "$OUT"/serial-*.log
mkdir -p "$PAGES"
if ! qemu-img create -f qcow2 -F qcow2 -b "$SRC_DISK" "$DISK" > "$OUT/qemu-img.log" 2>&1; then
    echo "Could not create the overlay; see $OUT/qemu-img.log" >&2
    exit 2
fi

export SPACED_VM_SSH_PORT="$SSH_PORT" SPACED_VM_QMP_SOCKET="$QMP_SOCKET"
export SPACED_LIVE_ROOT_PASSWORD="$ROOT_PASSWORD" SPACED_GUI_DIR="$OUT"
# shellcheck source=installed-system.sh
. "$SCRIPT_DIR/installed-system.sh"
trap kill_vm EXIT

# The user's session environment, read from their mate-panel.
SESSION_ENV="pid=\$(pgrep -u '$USER_NAME' -x mate-panel | head -n1); [ -n \"\$pid\" ] || exit 1;
    env_args=\$(tr '\\0' '\\n' < /proc/\$pid/environ | grep -E '^(DISPLAY|XAUTHORITY|DBUS_SESSION_BUS_ADDRESS|XDG_RUNTIME_DIR|HOME)=' | tr '\\n' ' ')"
as_user() { guest_ssh "$SESSION_ENV; runuser -u '$USER_NAME' -- env \$env_args $1" </dev/null >/dev/null 2>&1; }

record() { echo "$1" | tee -a "$LOG"; }

# Boot 0: set up autologin in the overlay, then reboot cleanly into boot 1.
start_disk "$OUT/serial-0.log"
if ! wait_for_ssh "$DISK_BOOT_TIMEOUT"; then
    echo "The installed system never offered SSH on port $SSH_PORT" >&2
    exit 2
fi
if ! guest_ssh "id '$USER_NAME' >/dev/null && install -d /etc/lightdm/lightdm.conf.d &&
        printf '[Seat:*]\\nautologin-user=%s\\nautologin-user-timeout=0\\n' '$USER_NAME' \
            > /etc/lightdm/lightdm.conf.d/90-spaced-boot-streak.conf" </dev/null; then
    echo "Could not set up autologin for $USER_NAME" >&2
    exit 2
fi

KERNEL=
prev_boot=$(read_boot_id)
for n in $(seq 1 "$BOOTS"); do
    started=$SECONDS
    panel_at=
    guest_ssh '(sleep 1; reboot) >/dev/null 2>&1 &' </dev/null >/dev/null 2>&1 || true
    check=ssh
    if wait_for_ssh "$DISK_BOOT_TIMEOUT" "$prev_boot"; then
        prev_boot=$(read_boot_id)
        check=clean
        if ! guest_ssh 'last -x -F 2>/dev/null | head -n 4 | grep -q crash' </dev/null; then
            check=kernel
            kernel_now=$(guest_ssh 'uname -r' </dev/null | tr -d '[:space:]')
            [ -n "$KERNEL" ] || KERNEL=$kernel_now
            if [ "$kernel_now" = "$KERNEL" ]; then
                check=panel
                panel_at=
                while (( SECONDS - started < DISK_BOOT_TIMEOUT + SESSION_TIMEOUT )); do
                    if guest_ssh "pgrep -u '$USER_NAME' -x mate-panel >/dev/null" </dev/null 2>/dev/null; then
                        panel_at=$((SECONDS - started)); break
                    fi
                    sleep "$POLL"
                done
                if [ -n "$panel_at" ]; then
                    sleep 5
                    check=x
                    if as_user 'xprop -root _NET_ACTIVE_WINDOW'; then
                        check=terminal
                        if [ "$n" -eq "$BREAK_AT" ]; then
                            guest_ssh 'chmod a-x /usr/bin/mate-terminal' </dev/null >/dev/null 2>&1 || true
                        fi
                        if as_user 'mate-terminal --version'; then
                            check=sound
                            if as_user 'pactl info'; then
                                check=network
                                if guest_ssh 'ip -4 addr show scope global | grep -q inet && ip route get 1.1.1.1 >/dev/null' </dev/null >/dev/null 2>&1; then
                                    check=ok
                                fi
                            fi
                        fi
                    fi
                fi
            fi
        fi
    fi
    if [ "$check" = ok ]; then
        record "boot $n PASS all panel=${panel_at}s"
    else
        record "boot $n FAIL $check panel=${panel_at:-none}"
        cp "$OUT/qemu-disk.log" "$OUT/qemu-disk-fail-$n.log" 2>/dev/null || true
        echo "RESULT: FAIL at boot $n ($check) after $((n - 1)) good boots" | tee -a "$LOG"
        exit 1
    fi
done

guest_ssh 'rm -f /etc/lightdm/lightdm.conf.d/90-spaced-boot-streak.conf; (sleep 1; poweroff) >/dev/null 2>&1 &' </dev/null >/dev/null 2>&1 || true
for _ in $(seq 1 60); do kill -0 "$QEMU_PID" 2>/dev/null || break; sleep 2; done
echo "RESULT: PASS boots=$BOOTS kernel=$KERNEL" | tee -a "$LOG"
