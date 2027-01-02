#!/bin/bash
# The homepage boot video: a real Spaced boot, in real time, from power on to
# the desktop, then a tour of themes switched the way Appearance switches them.
# Nothing is sped up or cut: every frame is a QMP screen capture stamped with
# its time since QEMU started, and the video plays the frames at those times.
set -euo pipefail

usage() {
    cat >&2 <<'USAGE'
Usage: record-boot-video.sh DISK OUT_DIR

DISK is an installed Spaced system (qcow2) whose user SPACED_VIDEO_USER
(default "tester") has signed in once; it is never written (overlays only).
Rig: 4 vCPUs, 8 GiB, virtio disk, virtio-vga at 1920x1080 (std VGA at that size
shows QEMU a black screen once X starts), user networking.
Run it on a quiet host: the boot time on screen is the real one.

Writes OUT_DIR/spaced-boot.webm (VP9), OUT_DIR/spaced-boot.mp4 (H.264),
OUT_DIR/spaced-boot-poster.jpg and OUT_DIR/timeline.txt (when the desktop was
ready and when each theme was asked for).

Settings: SPACED_VIDEO_THEMES (space-separated GTK theme names, default a
four-theme tour with four different panels), SPACED_VIDEO_HOLD (seconds
per theme, default 5.5: a switch lands ~2 s after it is asked and the dock
can follow ~1.6 s later, #678),
SPACED_VIDEO_SSH_PORT (2249), SPACED_VIDEO_DATE (the VM's clock, such as
2027-01-27T18:10:00 in UTC; the VM is then cut off from the internet so that it
keeps it. From late December on Cairo-Dock greets "Happy new year" otherwise).
USAGE
}

SRC_DISK=${1:-}
OUT=${2:-}
if [ ! -f "$SRC_DISK" ] || [ -z "$OUT" ]; then usage; exit 2; fi
for tool in qemu-system-x86_64 qemu-img sshpass ssh ffmpeg python3; do
    command -v "$tool" >/dev/null || { echo "$tool is required" >&2; exit 2; }
done
python3 -c 'import PIL' 2>/dev/null || { echo "python3-pil is required" >&2; exit 2; }

USER_NAME=${SPACED_VIDEO_USER:-tester}
SSH_PORT=${SPACED_VIDEO_SSH_PORT:-2249}
HOLD=${SPACED_VIDEO_HOLD:-5.5}
THEMES=${SPACED_VIDEO_THEMES:-"Spaced-MacOS Spaced-Ubuntu Spaced-Hyprland Spaced-WinXP"}
ROOT_PASSWORD=${SPACED_LIVE_ROOT_PASSWORD:-spaced}
mkdir -p "$OUT"
OUT=$(cd "$OUT" && pwd)
SRC_DISK=$(cd "$(dirname "$SRC_DISK")" && pwd)/$(basename "$SRC_DISK")
rm -rf "$OUT/frames" "$OUT/prep.qcow2" "$OUT/run.qcow2"
mkdir -p "$OUT/frames"

QEMU_PID=''
guest_ssh() {
    SSHPASS="$ROOT_PASSWORD" sshpass -e ssh -p "$SSH_PORT" -o ConnectTimeout=5 -o LogLevel=ERROR \
        -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null root@127.0.0.1 "$@"
}
kill_vm() { [ -z "$QEMU_PID" ] || { kill "$QEMU_PID" 2>/dev/null || true; wait "$QEMU_PID" 2>/dev/null || true; }; QEMU_PID=''; }
trap kill_vm EXIT
VM_CLOCK=utc VM_NET=''
[ -z "${SPACED_VIDEO_DATE:-}" ] || { VM_CLOCK=$SPACED_VIDEO_DATE; VM_NET=',restrict=on'; }
start_vm() { # start_vm DISK
    qemu-system-x86_64 -enable-kvm -cpu host -m 8192 -smp 4 \
        -device qemu-xhci,id=xhci -device usb-kbd,bus=xhci.0 -device usb-tablet,bus=xhci.0 \
        -nic "user,model=virtio-net-pci,hostfwd=tcp:127.0.0.1:$SSH_PORT-:22$VM_NET" \
        -rtc "base=$VM_CLOCK" -vga none -device virtio-vga,xres=1920,yres=1080 -display none \
        -qmp "unix:$OUT/qmp.sock,server=on,wait=off" -serial "file:$OUT/serial.log" \
        -drive "if=virtio,file=$1" -boot order=c > "$OUT/qemu.log" 2>&1 &
    QEMU_PID=$!
}
wait_ssh() { for _ in $(seq 1 420); do guest_ssh true </dev/null 2>/dev/null && return 0; sleep 1; done; return 1; }
SESSION_ENV="pid=\$(pgrep -u '$USER_NAME' -x mate-panel | head -n1); env_args=\$(tr '\\0' '\\n' < /proc/\$pid/environ | grep -E '^(DISPLAY|XAUTHORITY|DBUS_SESSION_BUS_ADDRESS|XDG_RUNTIME_DIR|HOME)=' | tr '\\n' ' ')"

# 1. Prepare once: autologin and Welcome already shown, then a clean shutdown.
qemu-img create -q -f qcow2 -F qcow2 -b "$SRC_DISK" "$OUT/prep.qcow2"
start_vm "$OUT/prep.qcow2"
wait_ssh || { echo "no SSH while preparing" >&2; exit 2; }
guest_ssh "set -e; install -d /etc/lightdm/lightdm.conf.d
    printf '[Seat:*]\\nautologin-user=%s\\nautologin-user-timeout=0\\n' '$USER_NAME' > /etc/lightdm/lightdm.conf.d/90-spaced-video.conf
    runuser -u '$USER_NAME' -- sh -c 'mkdir -p ~/.config/spaced-linux && touch ~/.config/spaced-linux/welcome-shown'
    (sleep 1; poweroff) >/dev/null 2>&1 &" </dev/null
for _ in $(seq 1 90); do kill -0 "$QEMU_PID" 2>/dev/null || break; sleep 1; done
kill_vm

# 2. The take: frames from power on, then the theme tour.
qemu-img create -q -f qcow2 -F qcow2 -b "$OUT/prep.qcow2" "$OUT/run.qcow2"
python3 - "$OUT/qmp.sock" "$OUT/frames" "$OUT/stop" > "$OUT/capture.log" 2>&1 <<'PY' &
import json, os, socket, sys, time
from PIL import Image
qmp, out, stop = sys.argv[1:4]
t0 = time.monotonic()
open(os.path.join(out, 't0'), 'w').write(repr(t0))
f = None
while f is None and time.monotonic() - t0 < 30:
    try:
        s = socket.socket(socket.AF_UNIX); s.connect(qmp)
        f = s.makefile('rwb'); json.loads(f.readline())
        f.write(b'{"execute":"qmp_capabilities"}\n'); f.flush(); json.loads(f.readline())
    except OSError:
        f = None; time.sleep(0.02)
n = 0
nxt = 0.0
while not os.path.exists(stop):
    # 20 frames a second: unthrottled, QEMU writes ~125 raw 6 MB frames a
    # second (750 MB/s), which fills a disk within a minute.
    wait = nxt - (time.monotonic() - t0)
    if wait > 0:
        time.sleep(wait)
    t = time.monotonic() - t0
    nxt = t + 0.05
    # Raw frames straight from QEMU, converted after the take, so capturing is
    # all the loop does (converting while capturing halved the frame rate).
    path = os.path.join(out, '%05d_%09.3f.ppm' % (n, t))
    f.write(json.dumps({'execute': 'screendump', 'arguments': {'filename': path}}).encode() + b'\n'); f.flush()
    while True:
        r = json.loads(f.readline())
        if 'return' in r or 'error' in r:
            break
    if 'return' in r:
        n += 1
print('frames', n, 'in', round(time.monotonic() - t0, 1), 's')
for name in sorted(os.listdir(out)):
    if name.endswith('.ppm'):
        try:
            Image.open(os.path.join(out, name)).convert('RGB').resize((1920, 1080)).save(
                os.path.join(out, name[:-4] + '.jpg'), quality=92)
        except OSError:
            pass
        os.remove(os.path.join(out, name))
PY
CAP_PID=$!
start_vm "$OUT/run.qcow2"
t_start=$(date +%s.%N)
wait_ssh || { echo "no SSH in the take" >&2; exit 2; }
for _ in $(seq 1 300); do
    guest_ssh "pgrep -u '$USER_NAME' -x mate-panel >/dev/null && pgrep -u '$USER_NAME' -x caja >/dev/null" </dev/null 2>/dev/null && break
    sleep 0.2
done
t_ready=$(date +%s.%N)
echo "desktop ready (panel and Caja running) at $(awk -v a="$t_start" -v b="$t_ready" 'BEGIN{printf "%.1f", b-a}') s after QEMU started" > "$OUT/timeline.txt"
sleep 2.5
for theme in $THEMES; do
    # As Appearance does it: icons, pointer and window frames, then the theme.
    guest_ssh "$SESSION_ENV; t=/usr/share/themes/$theme/index.theme; meta() { sed -n \"s/^\$1=//p\" \$t | head -n1; }
        set_() { runuser -u '$USER_NAME' -- env \$env_args gsettings set \"\$@\"; }
        set_ org.mate.interface icon-theme \"\$(meta IconTheme)\"; set_ org.mate.peripherals-mouse cursor-theme \"\$(meta CursorTheme)\"
        set_ org.mate.Marco.general theme \"\$(meta MetacityTheme)\"; set_ org.mate.interface gtk-theme '$theme'" </dev/null
    echo "$(awk -v a="$t_start" -v b="$(date +%s.%N)" 'BEGIN{printf "%.1f", b-a}') s: $theme" >> "$OUT/timeline.txt"
    sleep "$HOLD"
done
sleep 1
touch "$OUT/stop"; wait "$CAP_PID" || true
guest_ssh '(sleep 1; poweroff) >/dev/null 2>&1 &' </dev/null >/dev/null 2>&1 || true
kill_vm
cat "$OUT/timeline.txt"; tail -1 "$OUT/capture.log"

# 3. The video plays each frame for exactly as long as it was on screen.
python3 - "$OUT/frames" > "$OUT/frames.txt" <<'PY'
import os, sys
d = sys.argv[1]
frames = sorted(x for x in os.listdir(d) if x.endswith('.jpg'))
from PIL import Image, ImageChops, ImageStat
# While the screen changes its mode QEMU can capture one or two garbled frames.
# The frame before them stays on screen instead; no time is added or removed.
small = [Image.open(os.path.join(d, x)).convert('RGB').resize((64, 36)) for x in frames]
def far(a, b):
    return sum(ImageStat.Stat(ImageChops.difference(small[a], small[b])).mean) / 3 > 40
bad = {k for i in range(1, len(frames) - 3) for n in (1, 2) if far(i, i - 1) and far(i + n - 1, i + n) and not far(i - 1, i + n)
       for k in range(i, i + n)}
frames = [x for i, x in enumerate(frames) if i not in bad]
times = [float(x.split('_')[1][:-4]) for x in frames]
for i, name in enumerate(frames):
    dur = (times[i + 1] - times[i]) if i + 1 < len(frames) else 1.0
    print(f"file '{os.path.join(d, name)}'\nduration {dur:.3f}")
print(f"file '{os.path.join(d, frames[-1])}'")
PY
ffmpeg -loglevel error -y -f concat -safe 0 -i "$OUT/frames.txt" -vf "fps=30,scale=1280:-2" \
    -c:v libvpx-vp9 -b:v 0 -crf 36 -row-mt 1 -an "$OUT/spaced-boot.webm"
ffmpeg -loglevel error -y -f concat -safe 0 -i "$OUT/frames.txt" -vf "fps=30,scale=1280:-2,format=yuv420p" \
    -c:v libx264 -crf 24 -preset slow -movflags +faststart -an "$OUT/spaced-boot.mp4"
last=$(find "$OUT/frames" -name "*.jpg" | sort | tail -n1)
ffmpeg -loglevel error -y -i "$last" -vf scale=1280:-2 -q:v 3 "$OUT/spaced-boot-poster.jpg"
ls -la "$OUT"/spaced-boot*
