#!/usr/bin/env python3
"""The theme video: every theme of a Spaced ISO, filmed in a real session.

Usage: record-theme-video.py ISO OUT_DIR [theme-id ...]   (default: all themes)

For each theme the script switches the way Appearance does, then films four
things with Compiz's own Enhanced Zoom: the whole desktop, the icons (a folder
window), the Brhysk menu, and a glide along the panel. The pointer, the wheel
and the keys are sent to the VM as a person would use them. Nothing is sped up:
each frame is shown for as long as it was on screen.

Writes OUT_DIR/theme-video.mp4 and .webm, OUT_DIR/theme-video-poster.jpg, one
clip per theme in OUT_DIR/clips and OUT_DIR/report.txt (frames a second per
clip, and every step that did not work). Exit code 1 if a step failed.

Settings: SPACED_VIDEO_CPUS (12; the desktop is drawn by the processor, because
QEMU cannot capture a screen that the graphics card draws), SPACED_VIDEO_RAM (8192), SPACED_VIDEO_DATE (the VM's clock, such as
"2027-01-27 10:10"; from late December on Cairo-Dock shows "Happy new year"),
SPACED_VIDEO_SSH_PORT (2251), SPACED_LIVE_ROOT_PASSWORD (spaced).
Needs qemu, sshpass, and ffmpeg, and a host that is not busy.
"""
import json
import math
import os
import shlex
import shutil
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SWITCH = r'''gtk=$(python3 -c 'import json,sys; print(next(t["gtk_theme"] for t in json.load(open("/usr/share/spaced-themes/themes.json"))["themes"] if t["id"]==sys.argv[1]))' "$1") || exit 1
meta() { sed -n "s/^$1=//p" "/usr/share/themes/$gtk/index.theme" | head -n1; }
gsettings set org.mate.interface icon-theme "$(meta IconTheme)"
gsettings set org.mate.peripherals-mouse cursor-theme "$(meta CursorTheme)"
gsettings set org.mate.Marco.general theme "$(meta MetacityTheme)"
gsettings set org.mate.interface gtk-theme "$gtk"
for i in $(seq 40); do [ "$(cat ~/.config/spaced/applied-theme 2>/dev/null)" = "$1" ] && exit 0; sleep 1; done; exit 1'''
WIDTH, HEIGHT = 1920, 1080
STEP = 1.15                                                 # one turn of the wheel (ezoom's zoom_factor)
PANEL_STEPS = 10


def aim(x, y, steps):
    """Where the pointer has to be so that (x, y) is in the middle at this zoom.

    Zoomed, the pointer keeps its place on the screen and the view moves under
    it: at the left edge one sees the left edge of the desktop."""
    hidden = 1 - STEP ** -steps
    if hidden <= 0:
        return x, y
    return tuple(min(size - 1, max(0, (place - size * (1 - hidden) / 2) / hidden))
                 for place, size in ((x, WIDTH), (y, HEIGHT)))


class Qmp:
    """One QMP connection (QEMU serves one client per socket)."""

    def __init__(self, path):
        for _ in range(100):
            try:
                self.sock = socket.socket(socket.AF_UNIX)
                self.sock.connect(str(path))
                break
            except OSError:
                time.sleep(0.1)
        self.stream = self.sock.makefile("rwb")
        json.loads(self.stream.readline())
        self.ask("qmp_capabilities")

    def ask(self, command, **arguments):
        self.stream.write(json.dumps({"execute": command, "arguments": arguments}).encode() + b"\n")
        self.stream.flush()
        while True:
            reply = json.loads(self.stream.readline())
            if "error" in reply:
                raise RuntimeError(reply["error"]["desc"])
            if "return" in reply:
                return reply["return"]


class Hand:
    """The person at the computer: pointer, wheel and keys."""

    def __init__(self, qmp):
        self.qmp, self.x, self.y, self.zoomed = qmp, WIDTH / 2, HEIGHT / 2, 0

    def send(self, *events):
        self.qmp.ask("input-send-event", events=list(events))

    def point(self, x, y):
        self.x, self.y = x, y
        self.send(*({"type": "abs", "data": {"axis": axis, "value": int(value * 32767 / size)}}
                    for axis, value, size in (("x", x, WIDTH), ("y", y, HEIGHT))))

    def glide(self, x, y, seconds):
        x0, y0, start = self.x, self.y, time.monotonic()
        while (part := (time.monotonic() - start) / seconds) < 1:
            ease = (1 - math.cos(math.pi * part)) / 2
            self.point(x0 + (x - x0) * ease, y0 + (y - y0) * ease)
            time.sleep(0.02)
        self.point(x, y)

    def key(self, code, down):
        self.send({"type": "key", "data": {"down": down, "key": {"type": "qcode", "data": code}}})

    def tap(self, code):
        self.key(code, True)
        time.sleep(0.05)
        self.key(code, False)

    def zoom(self, steps):
        """Shift+Super+wheel, the shortcut in Spaced; negative steps zoom out."""
        self.key("shift", True)
        self.key("meta_l", True)
        for _ in range(abs(steps)):
            for down in (True, False):
                self.send({"type": "btn", "data": {"down": down, "button": "wheel-up" if steps > 0 else "wheel-down"}})
            time.sleep(0.09)
        self.key("meta_l", False)
        self.key("shift", False)
        self.zoomed = max(0, self.zoomed + steps)


class Camera(threading.Thread):
    """Saves the screen up to 30 times a second with the time of each frame."""

    def __init__(self, qmp, folder):
        super().__init__(daemon=True)
        self.qmp, self.folder, self.times, self.rolling = qmp, folder, [], True

    def run(self):
        start, due = time.monotonic(), 0.0
        while self.rolling:
            time.sleep(max(0.0, due - (time.monotonic() - start)))
            now = time.monotonic() - start
            due = now + 1 / 30
            self.qmp.ask("screendump", filename=str(self.folder / f"{len(self.times):05d}.ppm"))
            self.times.append(now)

    def stop(self):
        self.rolling = False
        self.join()


class Film:
    def __init__(self, iso, out):
        self.out, self.failed, self.report = out, 0, []
        self.port = os.environ.get("SPACED_VIDEO_SSH_PORT", "2251")
        self.frames = Path("/dev/shm") / f"spaced-theme-video-{os.getpid()}"
        command = ["qemu-system-x86_64", "-enable-kvm", "-cpu", "host",
                   "-m", os.environ.get("SPACED_VIDEO_RAM", "8192"), "-smp", os.environ.get("SPACED_VIDEO_CPUS", "12"),
                   "-device", "qemu-xhci", "-device", "usb-kbd", "-device", "usb-tablet",
                   "-nic", f"user,model=virtio-net-pci,hostfwd=tcp:127.0.0.1:{self.port}-:22", "-vga", "none",
                   "-device", f"virtio-vga,xres={WIDTH},yres={HEIGHT}", "-display", "none", "-cdrom", str(iso), "-boot", "order=d"]
        for name in ("hand", "camera"):
            (out / f"{name}.sock").unlink(missing_ok=True)
            command += ["-qmp", f"unix:{out / (name + '.sock')},server=on,wait=off"]
        with open(out / "qemu.log", "w", encoding="utf-8") as log:
            self.vm = subprocess.Popen(command, stdout=log, stderr=subprocess.STDOUT)

    def root(self, script, check=False, timeout=90):
        run = subprocess.run(["sshpass", "-e", "ssh", "-p", self.port, "-o", "ConnectTimeout=5", "-o", "LogLevel=ERROR",
                              "-o", "StrictHostKeyChecking=no", "-o", "UserKnownHostsFile=/dev/null", "root@127.0.0.1", script],
                             env={**os.environ, "SSHPASS": os.environ.get("SPACED_LIVE_ROOT_PASSWORD", "spaced")},
                             stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=timeout, check=False)
        if check and run.returncode:
            raise RuntimeError(f"in the VM: {run.stderr.strip()[-300:]}")
        return run

    def user(self, script, *args, **options):
        """Runs as the live user inside the desktop session."""
        inner = ("for i in $(seq 20); do pid=$(pgrep -u user -x mate-panel | head -n1); [ -n \"$pid\" ] && break; sleep 1; done; "
                 "export $(tr '\\0' '\\n' < /proc/$pid/environ | grep -E '^(DISPLAY|XAUTHORITY|DBUS_SESSION_BUS_ADDRESS|XDG_RUNTIME_DIR)='); "
                 f"set -- {shlex.join(args)}\n{script}")
        return self.root(f"runuser -u user -- env HOME=/home/user bash -c {shlex.quote(inner)}", **options)

    def note(self, text, bad=False):
        self.failed += bad
        self.report.append(("FAIL: " if bad else "") + text)
        print(self.report[-1], flush=True)

    def wait_desktop(self):
        for _ in range(200):
            if self.vm.poll() is not None:
                raise RuntimeError("the VM stopped, see qemu.log")
            try:
                if self.root("pgrep -x mate-panel && pgrep -x caja && pgrep -x compiz", timeout=15).returncode == 0:
                    break
            except subprocess.TimeoutExpired:
                pass
            time.sleep(2)
        else:
            raise RuntimeError("the live desktop never came up")
        if date := os.environ.get("SPACED_VIDEO_DATE"):
            self.root(f"pkill chronyd; sleep 1; date -s {shlex.quote(date)}", check=True)
        time.sleep(15)
        self.hand, self.eye = Hand(Qmp(self.out / "hand.sock")), Qmp(self.out / "camera.sock")
        self.user(f"o=$(xrandr | awk '/ connected/{{print $1; exit}}'); xrandr --output $o --mode {WIDTH}x{HEIGHT}; "
                  "gsettings set org.mate.screensaver idle-activation-enabled false; xset s off -dpms")
        time.sleep(4)

    def windows(self, *classes):
        """Visible windows of these classes: (x, y, width, height), largest first."""
        found = []
        for name in classes:
            listing = self.user(f"for w in $(xdotool search --onlyvisible --class {name} 2>/dev/null); do "
                                "xdotool getwindowgeometry --shell $w | tr '\\n' ' '; echo; done").stdout
            for line in listing.splitlines():
                box = dict(part.split("=") for part in line.split() if "=" in part)
                if {"X", "Y", "WIDTH", "HEIGHT"} <= box.keys():
                    found.append(tuple(int(box[key]) for key in ("X", "Y", "WIDTH", "HEIGHT")))
        return sorted(found, key=lambda box: -box[2] * box[3])

    def menu(self):
        return next((box for box in self.windows("brisk-menu") if box[2] >= 300), None)

    def open_menu(self):
        """Opens the menu with its key; right after a switch it may still load."""
        for _ in range(4):
            self.hand.tap("meta_l")
            for _ in range(4):
                time.sleep(0.5)
                if box := self.menu():
                    return box
        return None

    def theme(self, ident, name):
        hand = self.hand
        self.user("for w in $(wmctrl -l | grep -vE ' (Desktop|(Top|Bottom|Left|Right) Panel)$' | awk '{print $1}'); "
                  "do wmctrl -ic $w; done")
        if self.user(SWITCH, ident).returncode:
            return self.note(f"{ident}: the theme did not switch", bad=True)
        time.sleep(8)
        self.user("for w in $(timeout 5 wmctrl -lx | awk '$3==\"caja.Caja\"{print $1}'); do timeout 5 wmctrl -ic $w; done; sleep 1")
        self.user("setsid -f caja --no-desktop /home/user </dev/null >/dev/null 2>&1; "
                  "for i in $(seq 20); do w=$(timeout 5 wmctrl -lx | awk '$3==\"caja.Caja\"{print $1; exit}'); "
                  "[ -n \"$w\" ] && break; sleep 1; done; sleep 1; [ -n \"$w\" ] || exit 1; "
                  "timeout 5 wmctrl -i -r $w -e 0,520,170,900,560; timeout 5 xdotool windowactivate $w; true", check=True, timeout=45)
        # Hyprland's theme tiles its windows: look where the folder really is.
        time.sleep(1)
        folder = next((box for box in self.windows("caja") if 300 < box[2] < WIDTH - 20 and box[3] > 200), (520, 170, 900, 560))
        bars = []
        for box in self.windows("mate-panel", "cairo-dock"):        # one of each: a panel has several windows
            if max(box[2:]) >= 300 and min(box[2:]) <= 300 and not any(
                    abs(box[0] - other[0]) < 60 and abs(box[1] - other[1]) < 60
                    and (box[2] > box[3]) == (other[2] > other[3]) for other in bars):
                bars.append(box)
        box = self.open_menu()                                      # where the menu will be, before filming
        if box:
            hand.tap("esc")
            time.sleep(1)
        else:
            self.note(f"{ident}: the menu did not open", bad=True)
        hand.point(WIDTH * 0.62, HEIGHT * 0.8)
        time.sleep(2)

        shutil.rmtree(self.frames, ignore_errors=True)
        self.frames.mkdir()
        camera = Camera(self.eye, self.frames)
        camera.start()
        time.sleep(1.6)                                     # the whole desktop
        hand.glide(folder[0] + 430, folder[1] + 180, 0.7)     # the icons
        hand.zoom(7)
        time.sleep(0.8)
        hand.glide(folder[0] + 620, folder[1] + 260, 1.2)
        time.sleep(0.6)
        hand.zoom(-hand.zoomed)
        time.sleep(0.5)
        if box:                                             # the Brhysk menu
            # An open menu holds the keyboard and the pointer, so Compiz cannot
            # start to zoom then: zoom to its place first, open it there.
            x, y, w, h = box
            full = w > 1200
            steps = 0 if full else max(1, min(6, int(math.log(min(WIDTH / w, HEIGHT / h)) / math.log(STEP))))
            hand.glide(*aim(x + w / 2, y + h * 0.4, steps), 0.6)
            if steps:
                hand.zoom(steps)
                time.sleep(0.3)
            hand.tap("meta_l")
            time.sleep(1.4)
            hand.glide(*aim(x + w / 2, y + h * 0.65, steps), 1.4)
            time.sleep(0.8)
            hand.tap("esc")
            time.sleep(0.5)
            hand.zoom(-hand.zoomed)
            time.sleep(0.5)
        for x, y, w, h in bars[:2]:                         # the panel, then the dock or second panel
            side = WIDTH / 2 / STEP ** PANEL_STEPS                    # half of what the zoomed picture shows
            if w >= h:
                if y > HEIGHT / 2 and w > WIDTH * 0.9 and h > 60:  # a dock: its window is wider than its icons
                    x, w = WIDTH * 0.3, WIDTH * 0.4
                start, end = (x + side, y + h / 2), (x + w - side, y + h / 2)
            else:                                             # Ubuntu's dock: icons at the left of a wider window
                h = min(h, HEIGHT - y)
                start, end = (x + 37, y + side), (x + 37, y + h - side)
            start, end = aim(*start, PANEL_STEPS), aim(*end, PANEL_STEPS)
            if y < HEIGHT / 2 and w >= h:                     # not into the hot corner (the window picker)
                start = max(60, start[0]), max(3, start[1])
            hand.glide(*start, 0.6)
            hand.zoom(PANEL_STEPS)
            hand.glide(*end, 2.6)
            time.sleep(0.4)
            hand.zoom(-hand.zoomed)
        if not bars:
            self.note(f"{ident}: no panel found", bad=True)
        time.sleep(1.5)
        camera.stop()
        rate = len(camera.times) / camera.times[-1]
        self.note(f"{ident}: {camera.times[-1]:.1f} s, {rate:.1f} frames a second, {len(bars)} panel(s)", bad=rate < 15)
        self.clip(ident, name, camera.times)

    def clip(self, ident, name, times):
        listing = []
        for index, start in enumerate(times):
            shown = (times[index + 1] - start) if index + 1 < len(times) else 1 / 30
            listing.append(f"file '{self.frames / f'{index:05d}.ppm'}'\nduration {shown:.4f}")
        (self.out / "frames.txt").write_text("\n".join(listing) + "\n")
        (self.out / "title.txt").write_text(name)
        title = (f"drawtext=textfile={self.out / 'title.txt'}:font=Sans:fontsize=44:fontcolor=white:box=1:boxcolor=black@0.55:"
                 "boxborderw=18:x=(w-text_w)/2:y=h*0.72:enable='lt(t,1.6)'")
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(self.out / "frames.txt"),
                        "-vf", f"fps=30,{title},format=yuv420p", "-c:v", "libx264", "-crf", "16", "-preset", "fast",
                        str(self.out / "clips" / f"{ident}.mp4")], check=True)
        shutil.rmtree(self.frames, ignore_errors=True)

    def finish(self, idents):
        clips = [self.out / "clips" / f"{ident}.mp4" for ident in idents]
        clips = [clip for clip in clips if clip.exists()]
        (self.out / "clips.txt").write_text("".join(f"file '{clip}'\n" for clip in clips))
        join = ["ffmpeg", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(self.out / "clips.txt"), "-an"]
        subprocess.run([*join, "-c:v", "libx264", "-crf", "22", "-preset", "slow", "-pix_fmt", "yuv420p",
                        "-movflags", "+faststart", str(self.out / "theme-video.mp4")], check=True)
        subprocess.run([*join, "-vf", "scale=1280:-2", "-c:v", "libvpx-vp9", "-b:v", "0", "-crf", "36", "-row-mt", "1",
                        str(self.out / "theme-video.webm")], check=True)
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-ss", "1", "-i", str(clips[0]), "-frames:v", "1", "-q:v", "3",
                        str(self.out / "theme-video-poster.jpg")], check=True)
        (self.out / "report.txt").write_text("\n".join(self.report) + "\n")

    def close(self):
        self.vm.terminate()
        self.vm.wait(30)
        shutil.rmtree(self.frames, ignore_errors=True)


def main():
    if len(sys.argv) < 3 or not Path(sys.argv[1]).is_file():
        print(__doc__, file=sys.stderr)
        return 2
    out = Path(sys.argv[2]).resolve()
    shutil.rmtree(out / "clips", ignore_errors=True)
    (out / "clips").mkdir(parents=True)
    themes = {t["id"]: t.get("name", t["id"]) for t in
              json.loads((ROOT / "overlays/usr/share/spaced-themes/themes.json").read_text())["themes"]}
    wanted = sys.argv[3:] or list(themes)
    if unknown := [ident for ident in wanted if ident not in themes]:
        print(f"unknown theme: {', '.join(unknown)}", file=sys.stderr)
        return 2
    film = Film(Path(sys.argv[1]).resolve(), out)
    try:
        film.wait_desktop()
        for ident in wanted:
            for attempt in (1, 2, 3):
                try:
                    film.theme(ident, themes[ident])
                    break
                except (subprocess.TimeoutExpired, RuntimeError) as error:
                    film.note(f"{ident}: take {attempt} stopped: {str(error)[-120:]}", bad=attempt == 3)
        film.finish(wanted)
    finally:
        film.close()
    return 1 if film.failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
