#!/bin/bash
# sb6 minimize/restore test (issue #484): prove on a real live Spaced desktop
# that minimized windows stay reachable and restorable, and reproduce the
# reported disappearance on the shipped image.
#
# Round A (the ISO exactly as shipped): the default theme's Window List
# restores a minimized Caja window; the Hyprland arrangement removes Window
# List and Show Desktop from the panel (the dock is expected to replace them,
# but nothing starts a dock on the live desktop), so a minimized window then
# has no panel restore path - the reported "all minimized windows disappear";
# the restore arrangement brings the task list back.
#
# Round B (the panel recovery candidate from this checkout, installed into the
# running guest): Hyprland keeps Window List and Show Desktop; single-window
# and multiple-window minimize/restore round-trips succeed through the panel
# buttons, across workspaces, and after the shared Wncklet factory is killed
# and repaired (#479 follow-up).
#
# Output: PASS:/FAIL:/INFO: lines and a final "RESULT: PASS|FAIL passed=<n> failed=<n>".
# Exit codes: 0 = PASS, 1 = FAIL, 2 = could not run.
# Artifacts: build/vm-tests/sb6/
set -euo pipefail

usage() {
    cat >&2 <<'USAGE'
Usage: minimize-restore-test.sh ISO

Boot the live ISO headless in QEMU (KVM, BIOS, -display none + VNC + QMP),
wait for the live MATE/Compiz desktop, then run the round A (shipped image)
and round B (candidate panel recovery) guest programs over SSH. The candidate
files are the checkout's own overlays/usr/local/bin/spaced-panel-arrange,
overlays/usr/local/bin/spaced-panel-applet-repair and
overlays/usr/lib/spaced-linux/spaced_panel_recovery.py.

Exit codes: 0 = PASS, 1 = FAIL, 2 = could not run.
USAGE
}

ISO=${1:-}
if [ -z "$ISO" ]; then
    usage
    exit 2
fi
if [ ! -f "$ISO" ]; then
    echo "ISO not found: $ISO" >&2
    exit 2
fi
ISO=$(cd "$(dirname "$ISO")" && pwd)/${ISO##*/}

SCRIPT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
PROJECT_ROOT=$(cd "$SCRIPT_DIR/../../.." && pwd)
SSH_PORT=${SPACED_VM_SSH_PORT:-2235}
VNC_DISPLAY=${SPACED_QEMU_VNC_DISPLAY:-47}
RAM=${SPACED_QEMU_RAM:-4096}
CPUS=${SPACED_QEMU_CPUS:-4}
ROOT_PASSWORD=${SPACED_LIVE_ROOT_PASSWORD:-spaced}
BOOT_TIMEOUT=${SPACED_ISO_BOOT_TIMEOUT:-420}
POLL=${SPACED_VM_POLL:-5}
VM_KEEP=${SPACED_VM_KEEP:-0}
EXPECTED_VERSION=${SPACED_EXPECTED_VERSION:-$(cat "$PROJECT_ROOT/VERSION")}
OUT=${SPACED_MINIMIZE_RESTORE_DIR:-$PROJECT_ROOT/build/vm-tests/sb6}

CANDIDATE_ARRANGE=$PROJECT_ROOT/overlays/usr/local/bin/spaced-panel-arrange
CANDIDATE_REPAIR=$PROJECT_ROOT/overlays/usr/local/bin/spaced-panel-applet-repair
CANDIDATE_RECOVERY=$PROJECT_ROOT/overlays/usr/lib/spaced-linux/spaced_panel_recovery.py

for value in "$SSH_PORT" "$VNC_DISPLAY" "$RAM" "$CPUS" "$BOOT_TIMEOUT" "$POLL"; do
    [[ "$value" =~ ^[0-9]+$ ]] || { echo "Invalid numeric VM setting: $value" >&2; exit 2; }
done
for tool in qemu-system-x86_64 sshpass ssh scp python3 sha256sum; do
    command -v "$tool" >/dev/null || { echo "$tool is required for the minimize/restore test" >&2; exit 2; }
done
if [ ! -e /dev/kvm ]; then
    echo "The minimize/restore test needs KVM (/dev/kvm): the live desktop must boot like a real PC" >&2
    exit 2
fi
for candidate in "$CANDIDATE_ARRANGE" "$CANDIDATE_REPAIR" "$CANDIDATE_RECOVERY"; do
    if [ ! -f "$candidate" ]; then
        echo "Candidate panel file is missing: $candidate" >&2
        exit 2
    fi
done

mkdir -p "$OUT"
OUT=$(cd "$OUT" && pwd)
# Never let evidence from a previous run be mistaken for this one.
rm -f "$OUT"/*.log "$OUT"/*.txt "$OUT"/*.ppm "$OUT"/*.png "$OUT"/*.json
rm -rf "$OUT"/run.*

RUN_DIR=$(mktemp -d "$OUT/run.XXXXXX")
QMP_SOCKET="$RUN_DIR/qmp.sock"
QEMU_PID=''
PASSED=0
FAILED=0

# Guest programs live in files: they are reused, archived and quoted by the
# guest shell, never by this one.
ROUND_PY=$RUN_DIR/sb6-round.py
GUEST_SH=$RUN_DIR/sb6-guest.sh

# shellcheck disable=SC2317,SC2329  # invoked by the EXIT trap
cleanup() {
    if [ "$VM_KEEP" = 1 ] && [ -n "$QEMU_PID" ] && kill -0 "$QEMU_PID" 2>/dev/null; then
        info "SPACED_VM_KEEP=1: leaving the VM running (PID $QEMU_PID); SSH -p $SSH_PORT root@127.0.0.1, VNC :$VNC_DISPLAY"
        return
    fi
    # QEMU is our own direct child and is stopped by the PID recorded for it,
    # never by name matching.
    if [ -n "$QEMU_PID" ] && kill -0 "$QEMU_PID" 2>/dev/null; then
        kill "$QEMU_PID" 2>/dev/null || true
        for _ in {1..20}; do
            kill -0 "$QEMU_PID" 2>/dev/null || break
            sleep 0.2
        done
        kill -KILL "$QEMU_PID" 2>/dev/null || true
        wait "$QEMU_PID" 2>/dev/null || true
    fi
    QEMU_PID=''
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

guest_ssh() {
    SSHPASS="$ROOT_PASSWORD" sshpass -e ssh -p "$SSH_PORT" \
        -o ConnectTimeout=10 -o StrictHostKeyChecking=no \
        -o ServerAliveInterval=15 -o ServerAliveCountMax=20 \
        -o UserKnownHostsFile=/dev/null root@127.0.0.1 "$@"
}

guest_scp() {
    SSHPASS="$ROOT_PASSWORD" sshpass -e scp -P "$SSH_PORT" -o ConnectTimeout=10 \
        -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null "$@"
}

ssh_is_ready() {
    local banner=
    if ! exec 3<>"/dev/tcp/127.0.0.1/$SSH_PORT" 2>/dev/null; then
        return 1
    fi
    IFS= read -r -t 2 banner <&3 || true
    exec 3<&-
    exec 3>&-
    [[ "$banner" == SSH-* ]]
}

pass() {
    echo "PASS: $1"
    PASSED=$((PASSED + 1))
}

fail() {
    echo "FAIL: $1"
    FAILED=$((FAILED + 1))
}

info() {
    echo "INFO: $1"
}

capture_screen() {
    local path=$1
    python3 - "$QMP_SOCKET" "$path" <<'PY' || info "screenshot failed for $path"
import json
import socket
import sys
with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
    sock.settimeout(5)
    sock.connect(sys.argv[1])
    stream = sock.makefile('rwb')
    json.loads(stream.readline())
    for request in ({'execute': 'qmp_capabilities'},
                    {'execute': 'screendump', 'arguments': {'filename': sys.argv[2]}}):
        stream.write(json.dumps(request).encode() + b'\n')
        stream.flush()
        while True:
            result = json.loads(stream.readline())
            if 'error' in result:
                raise SystemExit(str(result['error']))
            if 'return' in result:
                break
PY
}

start_vm() {
    rm -f "$QMP_SOCKET"
    qemu-system-x86_64 -enable-kvm -cpu host -m "$RAM" -smp "$CPUS" \
        -device qemu-xhci,id=xhci \
        -device usb-kbd,bus=xhci.0 -device usb-tablet,bus=xhci.0 \
        -nic "user,model=virtio-net-pci,hostfwd=tcp:127.0.0.1:$SSH_PORT-:22" \
        -rtc base=utc -vga std -global VGA.vgamem_mb=64 \
        -display none -vnc "127.0.0.1:$VNC_DISPLAY" \
        -serial "file:$OUT/qemu-serial.log" \
        -qmp "unix:$QMP_SOCKET,server=on,wait=off" \
        -cdrom "$ISO" -boot order=d > "$OUT/qemu.log" 2>&1 &
    QEMU_PID=$!
    info "QEMU PID $QEMU_PID (log: $OUT/qemu.log)"
}

# Wait for SSH and then for the real live desktop (MATE session, panel, Caja,
# Compiz and the release identity): the same probe the ISO smoke test uses.
wait_for_desktop() {
    local started=$SECONDS status=0
    while (( SECONDS - started < BOOT_TIMEOUT )); do
        if ! kill -0 "$QEMU_PID" 2>/dev/null; then
            echo "The VM exited early; see $OUT/qemu.log" >&2
            exit 2
        fi
        if ssh_is_ready 2>/dev/null; then
            status=0
            guest_python '' '' "$EXPECTED_VERSION" \
                < "$PROJECT_ROOT/scripts/vm/live-desktop-probe.py" \
                > "$OUT/desktop.json" 2>> "$OUT/qemu.log" || status=$?
            if [ "$status" -eq 0 ]; then
                info "live desktop ready after $((SECONDS - started))s"
                return 0
            fi
        fi
        info "waiting for the live desktop ($((SECONDS - started))s/${BOOT_TIMEOUT}s)"
        sleep "$POLL"
    done
    echo "The live desktop never became ready within ${BOOT_TIMEOUT}s" >&2
    return 1
}

guest_python() {
    local argument quoted=''
    for argument in "$@"; do
        printf -v argument '%q' "$argument"
        quoted+=" $argument"
    done
    SSHPASS="$ROOT_PASSWORD" sshpass -e ssh -p "$SSH_PORT" \
        -o ConnectTimeout=10 -o StrictHostKeyChecking=no \
        -o UserKnownHostsFile=/dev/null root@127.0.0.1 "python3 -$quoted"
}

# The live session's X/D-Bus environment, read from the session's own process,
# so every guest tool talks to the real desktop and the real user databases.
cat > "$GUEST_SH" <<'GUEST'
#!/bin/bash
set -u
phase=$1
eval "$(python3 - <<'PY'
import subprocess
pids = subprocess.run(['pgrep', '-u', 'user', '-x', 'mate-session'],
                      capture_output=True, text=True).stdout.split()
if not pids:
    raise SystemExit('no mate-session for the live user')
data = open('/proc/%s/environ' % pids[0], 'rb').read().split(b'\0')
want = (b'DISPLAY', b'XAUTHORITY', b'DBUS_SESSION_BUS_ADDRESS', b'XDG_RUNTIME_DIR')
for item in data:
    key, _, value = item.partition(b'=')
    if key in want and value:
        print('export %s=%r' % (key.decode(), value.decode()))
PY
)"
export HOME=/home/user
exec runuser -u user -- python3 /tmp/sb6-round.py "$phase"
GUEST

# The guest test program: one PASS:/FAIL:/INFO: line per check. It runs as the
# live session user and drives the real panel, WM and apps.
cat > "$ROUND_PY" <<'GUEST'
#!/usr/bin/env python3
"""sb6: minimize/restore round-trips on the live Spaced desktop (issue #484).

Phases:
  round-a  the shipped image: the default theme's Window List restores a
           minimized window; the Hyprland arrangement removes the task list
           and a minimized window then has no panel restore path; the restore
           arrangement brings it back.
  round-b  the candidate panel recovery: Hyprland keeps Window List and Show
           Desktop; single/multiple-window round-trips, across workspaces,
           and after the shared Wncklet factory is killed and repaired.
"""
import os
import re
import subprocess
import sys
import time

phase = sys.argv[1] if len(sys.argv) > 1 else 'round-a'
ARRANGE = '/usr/local/bin/spaced-panel-arrange'
REPAIR = '/usr/local/bin/spaced-panel-applet-repair'
PASSED = 0
FAILED = 0


def run(*args, **kwargs):
    kwargs.setdefault('timeout', 60)
    return subprocess.run(args, text=True, capture_output=True, **kwargs)


def out(*args):
    return run(*args).stdout.strip()


def pass_(msg):
    global PASSED
    PASSED += 1
    print('PASS: ' + msg, flush=True)


def fail(msg):
    global FAILED
    FAILED += 1
    print('FAIL: ' + msg, flush=True)


def info(msg):
    print('INFO: ' + msg, flush=True)


def expect(cond, ok_msg, fail_msg):
    if cond:
        pass_(ok_msg)
    else:
        fail(fail_msg)
    return bool(cond)


def panel_ids():
    raw = out('gsettings', 'get', 'org.mate.panel', 'object-id-list')
    raw = raw.replace('@as ', '')
    try:
        import ast
        return list(ast.literal_eval(raw))
    except (ValueError, SyntaxError):
        return []


def wait_for(predicate, timeout=12):
    """mate-panel reacts to a list change asynchronously; poll, never assume."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        if predicate():
            return True
        time.sleep(0.5)
    return bool(predicate())


def windows():
    found = {}
    for line in out('wmctrl', '-l').splitlines():
        parts = line.split(None, 3)
        if len(parts) == 4:
            found[parts[0]] = parts[3]
    return found


def window_type(wid):
    return out('xprop', '-id', wid, '_NET_WM_WINDOW_TYPE')


def is_hidden(wid):
    return '_NET_WM_STATE_HIDDEN' in out('xprop', '-id', wid, '_NET_WM_STATE')


def window_entries():
    """Every window in the X tree: id, size, absolute position.

    xwininfo -tree prints the geometry relative to the parent first and the
    absolute geometry last, so only the last field says where a window really
    is; the panel applets, the factory's 10x10 placeholder and the hover
    previews that float above the panel are told apart by that field.
    """
    entries = []
    for line in out('xwininfo', '-root', '-tree').splitlines():
        parts = line.split()
        if len(parts) < 5 or not parts[0].startswith('0x'):
            continue
        size = re.match(r'(\d+)x(\d+)', parts[-2])
        pos = re.fullmatch(r'([+-]-?\d+)([+-]-?\d+)', parts[-1])
        if size is None or pos is None:
            continue
        entries.append({'id': parts[0], 'line': line.strip(),
                        'width': int(size.group(1)), 'height': int(size.group(2)),
                        'x': int(pos.group(1)[1:]), 'y': int(pos.group(2)[1:])})
    return entries


def applet_slots():
    """Embedded Wncklet applet windows sitting on the bottom panel row."""
    entries = window_entries()
    row = next((entry['y'] for entry in entries
                if 'mate-panel' in entry['line'] and entry['height'] == 30
                and entry['width'] > 100), -1)
    if row < 0:
        return []
    return [entry for entry in entries
            if ('wnck-applet' in entry['line'] or 'Wncklet' in entry['line'])
            and entry['height'] == 30 and entry['y'] == row and entry['width'] > 10]


def dump_panel_diagnostics(reason):
    """When the task list is missing, capture what the panel and factory see."""
    info('diagnostics (%s): factory pids: %s' % (reason, factory_pids() or 'NONE'))
    tree = out('xwininfo', '-root', '-tree')
    applet_lines = [line.strip() for line in tree.splitlines()
                    if any(name in line for name in ('wnck', 'Wncklet', 'panel', 'Panel'))]
    info('diagnostics (%s): xwininfo tree applet/panel lines:\n%s' % (reason, '\n'.join(applet_lines[:40]) or '  (none)'))
    for pid in factory_pids():
        try:
            environ = open('/proc/%s/environ' % pid, 'rb').read().split(b'\0')
            dbus = [item for item in environ if item.startswith(b'DBUS_SESSION_BUS_ADDRESS')]
            info('diagnostics (%s): factory %s %s' % (reason, pid, dbus[0].decode() if dbus else 'no session bus'))
        except OSError as exc:
            info('diagnostics (%s): factory %s unreadable: %s' % (reason, pid, exc))
    info('diagnostics (%s): panel object-id-list: %s' % (reason, panel_ids()))
    info('diagnostics (%s): mate-panel processes: %s' % (reason, out('pgrep', '-a', '-u', str(os.getuid()), '-x', 'mate-panel') or 'NONE'))
    session_errors = out('sh', '-c', 'tail -30 /home/user/.xsession-errors 2>/dev/null')
    info('diagnostics (%s): .xsession-errors tail:\n%s' % (reason, session_errors or '  (none)'))
    for oid in ('window-list', 'show-desktop'):
        dump = out('dconf', 'read', '/org/mate/panel/objects/%s/' % oid)
        info('diagnostics (%s): %s dconf: %s' % (reason, oid, dump.replace('\n', '; ') or '  (empty)'))


def task_slot():
    # The panel anchors the Window List to the left (object position 20) and
    # the Show Desktop icon to the right edge, so the leftmost Wncklet window
    # is the task list. Width is not a safe key: the Window List collapses to
    # 1 px whenever no window intersects the current Compiz viewport.
    return min(applet_slots(), key=lambda slot: slot['x'], default=None)


def open_window(cmd, label):
    before = set(windows())
    subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    deadline = time.time() + 45
    while time.time() < deadline:
        time.sleep(0.5)
        for wid in set(windows()) - before:
            if 'DESKTOP' not in window_type(wid):
                return wid
    fail('%s window never appeared' % label)
    return None


def close_window(wid):
    if wid and wid in windows():
        run('wmctrl', '-c', wid)
        time.sleep(0.5)


def restore_via_panel(wid):
    """Click the Window List buttons until wid is no longer minimized.

    The task buttons tile from the applet's left edge, one per managed window,
    and a click toggles that window; which button belongs to wid is not known
    from outside, so sweep the applet and stop as soon as wid is visible. The
    applet window is re-resolved before every click: mate-panel re-parents it
    whenever the panel restarts or the task list changes, and the applet can
    shrink mid-sweep when a restored window leaves the list.
    """
    if wid not in windows() or not is_hidden(wid):
        return True
    for _ in range(3):
        slot = task_slot()
        if slot is None or slot['width'] <= 12:
            return False
        x = 4
        while x < slot['width'] - 2:
            slot = task_slot()
            if slot is None or slot['width'] <= 12:
                return False
            if x >= slot['width'] - 2:
                break  # the applet shrank; rescan from the left
            run('xdotool', 'mousemove', '--window', slot['id'], str(x), '15', 'click', '1')
            time.sleep(0.6)
            run('xdotool', 'key', 'Escape')  # close any menu a grouped button opened
            time.sleep(0.2)
            if wid in windows() and not is_hidden(wid):
                return True
            x += 16
        else:
            return False  # a full sweep found nothing
    return False


def show_all(wids):
    """Bring every test window back from minimized.

    The panel sweep toggles buttons it did not need to, so window state is not
    guaranteed between checks; the shortcut and workspace checks start from a
    known state.
    """
    for wid in wids:
        if wid in windows() and is_hidden(wid):
            run('xdotool', 'windowactivate', wid)
            time.sleep(0.5)


def minimize(wid):
    run('xdotool', 'windowminimize', wid)
    deadline = time.time() + 10
    while time.time() < deadline:
        if is_hidden(wid):
            return True
        time.sleep(0.3)
    return False


def arrange(theme):
    result = run(ARRANGE, theme)
    time.sleep(2)
    return result.returncode, result.stderr.strip()


def current_desktop():
    for line in out('wmctrl', '-d').splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[1] == '*':
            return int(parts[0])
    return -1


def desktop_of(wid):
    value = out('xprop', '-id', wid, '_NET_WM_DESKTOP')
    match = re.search(r'= (\d+)', value)
    return int(match.group(1)) if match else -1


def desktop_viewport():
    value = out('xprop', '-notype', '-root', '_NET_DESKTOP_VIEWPORT')
    match = re.search(r'= (\d+), (\d+)', value)
    return [int(match.group(1)), int(match.group(2))] if match else [-1, -1]


def pan_to_origin():
    # This Compiz is one EWMH desktop panned across four horizontal viewports
    # (s0_hsize = 4, docs/dev/COMPIZ.md); Ctrl+Alt+Left/Right pan one slice and
    # wrap, so at most three presses return to the first slice.
    for _ in range(4):
        if desktop_viewport() == [0, 0]:
            return True
        run('xdotool', 'key', 'ctrl+alt+Left')
        time.sleep(1.2)
    return desktop_viewport() == [0, 0]


def factory_pids():
    return run('pgrep', '-u', str(os.getuid()), '-x', 'wnck-applet').stdout.split()


def round_a():
    ids = panel_ids()
    expect('window-list' in ids and 'show-desktop' in ids,
           'shipped default theme: Window List and Show Desktop are on the panel',
           'shipped default theme lost Window List or Show Desktop: %s' % ids)
    expect(bool(factory_pids()),
           'the shared Wncklet factory is running for the live session',
           'no wnck-applet factory process for the live session')

    wid = open_window(['caja', '--no-desktop', '/tmp'], 'Caja')
    if wid is None:
        return
    info('Caja window %s, title %r' % (wid, windows().get(wid, '')))
    expect(minimize(wid), 'Caja minimize (WM action) sets _NET_WM_STATE_HIDDEN',
           'Caja did not minimize')
    baseline_restored = restore_via_panel(wid)
    if not baseline_restored:
        dump_panel_diagnostics('baseline restore failed')
    expect(baseline_restored,
           'shipped baseline: clicking the Window List button restores the minimized window',
           'the Window List button did not restore the minimized Caja window')

    code, error = arrange('hyprland')
    info('spaced-panel-arrange hyprland exit=%d %s' % (code, error))
    removed = wait_for(lambda: not {'window-list', 'show-desktop'} & set(panel_ids()))
    ids = panel_ids()
    expect(code == 0 and removed,
           'shipped Hyprland arrangement removes Window List and Show Desktop from the panel',
           'shipped Hyprland arrangement left the task list in place: %s' % ids)
    expect(minimize(wid), 'a window still minimizes under the Hyprland arrangement',
           'the window did not minimize under the Hyprland arrangement')
    expect(wid in windows(),
           'the minimized window is still managed by the window manager (it did not vanish from the session)',
           'the minimized window disappeared from the window manager entirely')
    expect(wait_for(lambda: task_slot() is None),
           'BUG REPRODUCED: with the task list removed and no dock on the live desktop, '
           'the minimized window has no panel restore path (#484)',
           'a task-list slot survived the Hyprland arrangement; the bug path did not reproduce')

    code, error = arrange('linux-dark')
    info('spaced-panel-arrange linux-dark exit=%d %s' % (code, error))
    restored_panel = wait_for(lambda: 'window-list' in panel_ids())
    ids = panel_ids()
    expect(code == 0 and restored_panel,
           'the shipped restore arrangement puts Window List back on the panel',
           'the restore arrangement did not put Window List back: %s' % ids)
    expect(wait_for(lambda: task_slot() is not None),
           'the restored Window List is embedded in the panel again',
           'the restored Window List is not embedded in the panel: %s' % applet_slots())
    expect(restore_via_panel(wid),
           'the restored Window List restores the minimized window again',
           'the restored Window List did not restore the minimized window')
    close_window(wid)


def round_b():
    expect(os.access(REPAIR, os.X_OK),
           'the candidate panel repair helper is installed and executable in the guest',
           'the candidate panel repair helper is missing in the guest')
    info('window-list dconf before: %s' % out('dconf', 'read', '/org/mate/panel/objects/window-list/').replace('\n', '; '))
    code, error = arrange('hyprland')
    info('candidate spaced-panel-arrange hyprland exit=%d %s' % (code, error))
    kept = wait_for(lambda: {'window-list', 'show-desktop'} <= set(panel_ids()))
    ids = panel_ids()
    expect(code == 0 and kept,
           '#484 fix: Hyprland now keeps Window List and Show Desktop on the panel',
           'candidate Hyprland arrangement still removed the task list: %s' % ids)
    slot = wait_for(lambda: task_slot()) and task_slot()
    if slot is None:
        dump_panel_diagnostics('no embedded task list under Hyprland')
    expect(slot is not None,
           'the Window List instance is embedded in the panel under Hyprland',
           'no embedded Window List instance under Hyprland: %s' % applet_slots())

    # Single-window round-trips, twice, through the panel button.
    for attempt in (1, 2):
        wid = open_window(['caja', '--no-desktop', '/tmp'], 'Caja (round B, attempt %d)' % attempt)
        if wid is None:
            return
        expect(minimize(wid),
               'round B attempt %d: minimize hides the window' % attempt,
               'round B attempt %d: minimize did not hide the window' % attempt)
        expect(restore_via_panel(wid),
               'round B attempt %d: the panel button restores the minimized window' % attempt,
               'round B attempt %d: the panel button did not restore the window' % attempt)
        close_window(wid)

    # Multiple windows: Caja plus an unrelated application (Pluma).
    caja = open_window(['caja', '--no-desktop', '/tmp'], 'Caja (multi)')
    pluma = open_window(['pluma'], 'Pluma (multi)')
    if caja is None or pluma is None:
        return
    expect(minimize(caja) and minimize(pluma),
           'both the Caja and the Pluma window minimize',
           'one of the two windows did not minimize')
    first = restore_via_panel(caja)
    second = restore_via_panel(pluma)
    expect(first and second,
           'both minimized windows are restored through the Window List buttons',
           'multi-window restore failed (caja=%s pluma=%s)' % (first, second))

    # The keyboard shortcut: Compiz Show Desktop (Ctrl+Alt+D) minimizes all.
    # It only restores the windows it minimized itself, so start from a known
    # state: the panel sweep above may have left one of them minimized.
    show_all([caja, pluma])
    run('xdotool', 'key', 'ctrl+alt+d')
    time.sleep(2)
    hidden_all = is_hidden(caja) and is_hidden(pluma)
    run('xdotool', 'key', 'ctrl+alt+d')
    time.sleep(2)
    expect(hidden_all and not is_hidden(caja) and not is_hidden(pluma),
           'the Show Desktop keyboard shortcut (Ctrl+Alt+D) minimizes all windows and toggles back',
           'the Show Desktop shortcut did not minimize/restore both windows')

    # Across workspaces: this Compiz is one EWMH desktop panned across four
    # horizontal viewports (s0_hsize = 4, docs/dev/COMPIZ.md), so wmctrl -s/-t are
    # no-ops and "another workspace" is a pan away and back; a minimized window
    # must stay managed and restorable through the panel the whole time.
    expect(pan_to_origin(), 'the test returns to the first viewport slice',
           'the viewport never returned to the first slice: %s' % desktop_viewport())
    expect(minimize(caja), 'the window minimizes on the first viewport slice',
           'the window did not minimize on the first viewport slice')
    run('xdotool', 'key', 'ctrl+alt+Right')
    time.sleep(1.5)
    expect(desktop_viewport() != [0, 0],
           'Ctrl+Alt+Right pans to the next viewport slice',
           'Ctrl+Alt+Right did not pan the viewport: %s' % desktop_viewport())
    expect(caja in windows() and is_hidden(caja),
           'panning away leaves the minimized window managed and still minimized (it did not vanish)',
           'the minimized window vanished or un-minimized when panning away: managed=%s hidden=%s'
           % (caja in windows(), is_hidden(caja)))
    run('xdotool', 'key', 'ctrl+alt+Left')
    time.sleep(1.5)
    expect(wait_for(lambda: task_slot() and task_slot()['width'] > 12),
           'the Window List expands again when the viewport returns to the window',
           'the Window List stayed collapsed after panning back: %s' % applet_slots())
    restored = restore_via_panel(caja)
    time.sleep(1)
    expect(restored and not is_hidden(caja),
           'the panel button restores the minimized window after panning back',
           'the panel button did not restore the window from another viewport slice')
    close_window(caja)
    close_window(pluma)

    # The shared Wncklet factory dies mid-session: the login-time #479 repair
    # must bring both applet instances back, and the task list must work.
    pids = factory_pids()
    expect(bool(pids), 'the Wncklet factory is running before the crash test',
           'no Wncklet factory to crash')
    for pid in pids:
        try:
            os.kill(int(pid), 9)
        except OSError:
            pass
    expect(wait_for(lambda: task_slot() is None),
           'the panel task-list slot is gone while the factory is dead (mate-panel does not respawn it)',
           'the task-list slot survived the factory crash; the crash did not reproduce')
    env = dict(os.environ, SPACED_APPLET_REPAIR_WAIT='0')
    result = subprocess.run([REPAIR], text=True, capture_output=True, timeout=120, env=env)
    info('spaced-panel-applet-repair exit=%d %s' % (result.returncode, result.stderr.strip()))
    expect(wait_for(lambda: task_slot() is not None, timeout=25),
           'the repair helper brings the Window List and Show Desktop instances back after the factory crash',
           'the applet instances did not return after the repair helper')
    wid = open_window(['caja', '--no-desktop', '/tmp'], 'Caja (post-repair)')
    if wid is not None:
        expect(minimize(wid) and restore_via_panel(wid),
               'a minimized window is still restorable through the panel after the factory repair',
               'the post-repair task list did not restore the minimized window')
        close_window(wid)

    arrange('linux-dark')
    print('SUMMARY: passed=%d failed=%d' % (PASSED, FAILED), flush=True)


def main():
    if phase == 'round-a':
        round_a()
    elif phase == 'round-b':
        round_b()
    else:
        fail('unknown phase %r' % phase)
    print('RESULT: %s passed=%d failed=%d' % ('PASS' if FAILED == 0 else 'FAIL', PASSED, FAILED),
          flush=True)
    return 1 if FAILED else 0


if __name__ == '__main__':
    sys.exit(main())
GUEST

echo "sb6 minimize/restore test: $ISO"
echo "Artifacts: $OUT"
echo "Candidate panel files under test (this checkout):"
sha256sum "$CANDIDATE_ARRANGE" "$CANDIDATE_REPAIR" "$CANDIDATE_RECOVERY" | tee "$OUT/candidate-sha256.txt"

start_vm
if ! wait_for_desktop; then
    exit 2
fi
guest_scp "$ROUND_PY" "$GUEST_SH" root@127.0.0.1:/tmp/
guest_ssh "chmod 755 /tmp/sb6-guest.sh" >/dev/null

# The live ISO ships dconf-service and the gsettings backend but not the dconf
# CLI, while both the shipped and the candidate spaced-panel-arrange invoke it.
# Install the CLI from the ISO's own Devuan source so the arrangement paths
# under test can run at all; everything else stays exactly as shipped.
guest_ssh "command -v dconf >/dev/null 2>&1 || { apt-get update -qq 2>&1 || true; apt-get install -y -qq dconf-cli 2>&1; }" \
    > "$OUT/dconf-install.log" 2>&1
if ! guest_ssh "command -v dconf" >/dev/null 2>&1; then
    echo "spaced-panel-arrange needs the dconf CLI, which the ISO does not ship and the guest could not install" >&2
    tail -20 "$OUT/dconf-install.log" >&2
    exit 2
fi
info "guest dconf CLI installed: $(guest_ssh 'dconf --version' 2>/dev/null | head -1)"

# --------------------------------------------------------------- Round A ---
# The ISO exactly as shipped: no candidate files installed. The pipeline's
# exit status must not trip set -e before PIPESTATUS is read.
set +e -o pipefail
guest_ssh "bash /tmp/sb6-guest.sh round-a 2>&1" | tee "$OUT/round-a.txt"
round_a_rc=${PIPESTATUS[0]}
set -e -o pipefail
capture_screen "$OUT/round-a-end.ppm"
if command -v convert >/dev/null; then
    convert "$OUT/round-a-end.ppm" "$OUT/round-a-end.png" 2>/dev/null || true
fi
if grep -q '^RESULT: FAIL' "$OUT/round-a.txt"; then
    fail "round A (shipped image) reported a failure; see $OUT/round-a.txt"
elif [ "$round_a_rc" -ne 0 ]; then
    fail "round A (shipped image) exited $round_a_rc; see $OUT/round-a.txt"
else
    pass "round A (shipped image): the bug path reproduces and the shipped restore works; see $OUT/round-a.txt"
fi

# --------------------------------------------------------------- Round B ---
# Install the candidate panel recovery from this checkout into the running
# guest, the way the settings package would, then run the regression phase.
guest_scp "$CANDIDATE_ARRANGE" root@127.0.0.1:/usr/local/bin/spaced-panel-arrange
guest_scp "$CANDIDATE_REPAIR" root@127.0.0.1:/usr/local/bin/spaced-panel-applet-repair
guest_ssh "mkdir -p /usr/lib/spaced-linux"
guest_scp "$CANDIDATE_RECOVERY" root@127.0.0.1:/usr/lib/spaced-linux/spaced_panel_recovery.py
guest_ssh "chmod 755 /usr/local/bin/spaced-panel-arrange /usr/local/bin/spaced-panel-applet-repair; sha256sum /usr/local/bin/spaced-panel-arrange /usr/local/bin/spaced-panel-applet-repair /usr/lib/spaced-linux/spaced_panel_recovery.py" > "$OUT/installed-sha256.txt"
info "guest-side candidate hashes:"
cat "$OUT/installed-sha256.txt"

set +e -o pipefail
guest_ssh "bash /tmp/sb6-guest.sh round-b 2>&1" | tee "$OUT/round-b.txt"
round_b_rc=${PIPESTATUS[0]}
set -e -o pipefail
capture_screen "$OUT/round-b-end.ppm"
if command -v convert >/dev/null; then
    convert "$OUT/round-b-end.ppm" "$OUT/round-b-end.png" 2>/dev/null || true
fi
if grep -q '^RESULT: FAIL' "$OUT/round-b.txt"; then
    fail "round B (candidate panel recovery) reported a failure; see $OUT/round-b.txt"
elif [ "$round_b_rc" -ne 0 ]; then
    fail "round B (candidate panel recovery) exited $round_b_rc; see $OUT/round-b.txt"
else
    pass "round B (candidate panel recovery): minimize/restore round-trips hold with the task list retained; see $OUT/round-b.txt"
fi

cleanup
if [ "$FAILED" -eq 0 ]; then
    echo "RESULT: PASS passed=$PASSED failed=$FAILED"
    exit 0
fi
echo "RESULT: FAIL passed=$PASSED failed=$FAILED"
exit 1