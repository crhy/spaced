#!/usr/bin/env python3
"""Compare live desktops: every ISO gets the same virtual machine, the same keys and the same probe.

Usage: live-compare.py --out DIR LABEL=ISO[,keys[,run]] ...

  LABEL=ISO   a name and the image to start
  keys        the shortcut that opens a terminal, default ctrl-alt-t
  run         a command to type into the box that shortcut opens (alt-f2,xterm)

Each image is started twice, side by side: 4 processors, 8 GB of memory, a plain
VGA screen, nothing installed inside.

Starting time is read from outside. The host takes a picture of the screen once a
second and keeps all of them. `boot_s` is the first second from which the picture
stays the same as the finished desktop. A welcome window or a notification that
opens later moves it, so look at the pictures and correct the number to the first
second with the wallpaper, the panel and the icons on the screen.

Everything else is read from inside. After 225 seconds a terminal is opened and
one line is typed, which fetches the probe from the host. At 300 seconds of uptime
the probe reads MemTotal - MemAvailable, the number of processes and, over the
next 60 seconds, the context switches and the processor time.

Results go to DIR/results.jsonl, one line per run. The pictures and the raw probe
output are next to it.
"""
import argparse
import http.server
import importlib.util
import json
import os
import re
import shutil
import subprocess
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROBE = r'''cat > /tmp/p.sh <<'X'
up() { cut -d. -f1 /proc/uptime; }
while [ "$(up)" -lt 300 ]; do sleep 1; done
{ echo "uptime $(up)"; grep -E "^(MemTotal|MemAvailable):" /proc/meminfo
echo "procs $(ls -d /proc/[0-9]* | wc -l)"
grep ctxt /proc/stat; head -1 /proc/stat; sleep 60; grep ctxt /proc/stat; head -1 /proc/stat
ps -eo rss,args --sort=-rss | head -12 | cut -c1-110; } > /tmp/o
U=http://10.0.2.2:PORT/r
curl -s -T /tmp/o $U || wget -q --post-file=/tmp/o -O /dev/null $U ||
python3 -c "import urllib.request as u; u.urlopen('$U', data=open('/tmp/o','rb').read())"
X
sh /tmp/p.sh
'''
# Whichever of the three the image has.
FETCH = ('(curl -s 10.0.2.2:{0}/p || wget -qO- 10.0.2.2:{0}/p || python3 -c '
         '"import urllib.request as u;print(u.urlopen(\'http://10.0.2.2:{0}/p\').read().decode())")|sh')


def parse_probe(text):
    # The remaining rows are ps output. Command arguments can look like
    # counters, and must never replace a missing or malformed measurement.
    header = text.splitlines()[:8]
    if [line.split()[:1] for line in header] != [
            [key] for key in ("uptime", "MemTotal:", "MemAvailable:", "procs",
                               "ctxt", "cpu", "ctxt", "cpu")]:
        raise ValueError("Incomplete or out-of-order live probe counters")
    text = "\n".join(header)
    memory = {k: int(v) for k, v in re.findall(r"(Mem\w+): +(\d+) kB", text)}
    switches = [int(x) for x in re.findall(r"ctxt (\d+)", text)]
    before, after = ([int(x) for x in line.split()] for line in re.findall(r"cpu +([\d ]+)", text))
    spent = [b - a for a, b in zip(before, after)]
    return {
        "ram_mib": round((memory["MemTotal"] - memory["MemAvailable"]) / 1024, 1),
        "processes": int(re.search(r"procs (\d+)", text)[1]),
        "ctxt_per_s": round((switches[1] - switches[0]) / 60, 1),
        "idle_cpu_pct": round(100 * (1 - (spent[3] + spent[4]) / sum(spent[:8])), 2),
        "probe_uptime_s": int(re.search(r"uptime (\d+)", text)[1]),
    }


def settled(similarity, limit=0.97):
    """The time from which every picture is like the last one. similarity: [(second, 0..1)]"""
    index = len(similarity)
    while index and similarity[index - 1][1] >= limit:
        index -= 1
    return similarity[min(index, len(similarity) - 1)][0]


def keyboard(socket):
    spec = importlib.util.spec_from_file_location("qmp_type", HERE / "qmp-type.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    client = next(v for v in vars(module).values() if isinstance(v, type) and hasattr(v, "type_text"))(str(socket))
    if not client.connect():
        raise RuntimeError(f"no answer from {socket}")
    return client


def run(label, iso, keys, command, number, out):
    import numpy
    from PIL import Image

    folder = out / (re.sub(r"\W+", "-", label) + f"-{number}")
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True)
    port, state = 8300 + number, {}

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass

        def reply(self, body=b""):
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            state["fetched"] = True
            self.reply(PROBE.replace("PORT", str(port)).encode())

        def do_POST(self):
            state["result"] = self.rfile.read(int(self.headers["Content-Length"])).decode()
            self.reply()

        do_PUT = do_POST

    server = http.server.ThreadingHTTPServer(("127.0.0.1", port), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    load = os.getloadavg()[0]
    machine = subprocess.Popen([
        "qemu-system-x86_64", "-enable-kvm", "-cpu", "host", "-smp", "4", "-m", "8192",
        "-vga", "std", "-display", "none", "-cdrom", str(iso), "-boot", "d",
        "-nic", "user,model=virtio-net-pci", "-qmp", f"unix:{folder}/qmp,server=on,wait=off"])
    start = time.time()
    frames, typed, shot = [], 0, folder / "screen.ppm"
    enters = [2, 5, 8, 11, 14]   # past the boot menu, whenever it shows up
    try:
        time.sleep(0.6)
        vm = keyboard(folder / "qmp")
        while (now := time.time() - start) < 520 and "result" not in state:
            if enters and now >= enters[0]:
                enters.pop(0)
                vm.sendkey(["ret"])
            if now < 215 and now >= len(frames) + 1:
                vm.screen(str(shot))
                picture = Image.open(shot).convert("RGB").resize((640, 400), Image.BILINEAR)
                picture.save(folder / f"{int(now):03d}.jpg")
                frames.append((round(now, 1), numpy.asarray(picture).astype(int)))
            if now >= 225 + typed * 45 and typed < 3 and "fetched" not in state:
                typed += 1
                vm.shortcut(keys.split("-"))
                time.sleep(4)
                if command:
                    vm.type_text(command, 0.03)
                    vm.sendkey(["ret"])
                    time.sleep(5)
                vm.type_text(FETCH.format(port), 0.03)
                vm.sendkey(["ret"])
            time.sleep(0.05)
    finally:
        machine.terminate()
        machine.wait()
        server.shutdown()
        server.server_close()
        shot.unlink(missing_ok=True)
    last = frames[-1][1]
    similarity = [(second, float((abs(frame - last).max(2) <= 24).mean())) for second, frame in frames]
    row = {"distro": label, "run": number, "boot_s": settled(similarity), "host_load": round(load, 1)}
    if "result" in state:
        (folder / "probe.txt").write_text(state["result"])
        row.update(parse_probe(state["result"]))
    with open(out / "results.jsonl", "a", encoding="utf-8") as results:
        results.write(json.dumps(row) + "\n")
    print(json.dumps(row), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("image", nargs="+", metavar="LABEL=ISO[,keys[,run]]")
    options = parser.parse_args()
    for image in options.image:
        label, _, rest = image.partition("=")
        iso, keys, command = (rest.split(",") + ["", ""])[:3]
        if not os.path.isfile(iso):
            parser.error(f"no such image: {iso}")
        pair = [threading.Thread(target=run, args=(label, iso, keys or "ctrl-alt-t", command, n, options.out))
                for n in (1, 2)]
        for thread in pair:
            thread.start()
        for thread in pair:
            thread.join()


if __name__ == "__main__":
    main()
