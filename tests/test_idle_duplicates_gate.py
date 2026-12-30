"""#424 / task r1262d: the release gate must catch duplicate background processes.

Fake `ps -eo pid=,ppid=,user=,comm=,args=` output drives
scripts/vm/qemu/duplicates-check.py with the shipped singleton list: one wsdd
passes, two fail, two session buses fail, allowed repeats pass, and an
unlisted repeat is reported without failing. The singleton list and the
release wiring (make target, release step, checklist) are checked too.
"""

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHECKER = ROOT / "scripts" / "vm" / "qemu" / "duplicates-check.py"
GATE = ROOT / "scripts" / "vm" / "qemu" / "idle-duplicates-gate.sh"
SINGLETONS = ROOT / "config" / "singleton-processes.txt"

WSDD = "python3 /usr/bin/wsdd --shortlog --workgroup WORKGROUP"
SESSION_BUS = "/usr/bin/dbus-daemon --syslog --fork --print-pid 5 --print-address 7 --session"

# A minimal healthy idle desktop: every singleton once, the allowed repeats
# (kernel workers, settings watchers, the portal-guard sleep) present.
BASE = [
    "1 0 root init",
    "100 1 root dbus-daemon /usr/bin/dbus-daemon --system",
    "101 1 live dbus-daemon " + SESSION_BUS,
    "102 1 live dbus-launch /usr/bin/dbus-launch --exit-with-session --sh-syntax",
    "200 1 live mate-panel mate-panel",
    "201 1 live caja /usr/bin/caja",
    "202 1 live compiz compiz ccp --replace",
    "300 1 live python3 " + WSDD,
    "400 1 live xdg-permission-store /usr/libexec/xdg-permission-store",
    "500 1 root smbd /usr/sbin/smbd -D",
    "501 500 root smbd-notifyd smbd: notifyd .",
    "600 1 live spaced-theme-mo /bin/bash /usr/local/bin/spaced-theme-monitor --supervise",
    "700 1 live gsettings gsettings monitor org.mate.interface gtk-theme",
    "701 1 live gsettings gsettings monitor org.mate.interface icon-theme",
    "800 1 live kworker/u8:2 [kworker/u8:2]",
    "801 1 live kworker/u8:3 [kworker/u8:3]",
    "802 1 live sleep sleep 15",
]

# Every process the task names as a singleton must be in the data file.
REQUIRED_NAMES = [
    "wsdd",
    "dbus-daemon --session",
    "dbus-launch",
    "xdg-permission-store",
    "xdg-document-portal",
    "xdg-desktop-portal",
    "xdg-desktop-portal-gtk",
    "pulseaudio",
    "mate-panel",
    "caja",
    "compiz",
    "gtk-window-decorator",
    "cairo-dock",
    "nm-applet",
    "mate-settings-daemon",
    "mate-power-manager",
    "cups-browsed",
    "smbd",
    "nmbd",
    "avahi-daemon",
    "NetworkManager",
    "spaced-portal-guard",
    "spaced-theme-monitor",
]


def run_check(ps_lines):
    with tempfile.NamedTemporaryFile("w", suffix=".ps", delete=False) as handle:
        handle.write("\n".join(ps_lines) + "\n")
        path = handle.name
    try:
        proc = subprocess.run(
            ["python3", str(CHECKER), "--ps", path,
             "--singletons", str(SINGLETONS)],
            cwd=ROOT, capture_output=True, text=True,
        )
        return proc.returncode, proc.stdout + proc.stderr
    finally:
        Path(path).unlink(missing_ok=True)


class DuplicatesCheckTest(unittest.TestCase):
    def test_one_wsdd_passes(self):
        rc, out = run_check(BASE)
        self.assertEqual(rc, 0, out)
        self.assertIn("0 singleton duplicates", out)
        self.assertNotIn("FAIL:", out)

    def test_two_wsdd_fail_with_pids_and_chains(self):
        rc, out = run_check(BASE + ["301 1 live python3 " + WSDD])
        self.assertEqual(rc, 1, out)
        self.assertIn("FAIL:", out)
        self.assertIn("wsdd", out)
        self.assertIn("300", out)
        self.assertIn("301", out)
        self.assertIn("chain:", out)

    def test_python_and_native_discovery_cannot_both_run(self):
        rc, out = run_check(BASE + ["301 1 nobody wsdd2 /usr/lib/spaced-linux/wsdd2 -w -G WORKGROUP"])
        self.assertEqual(rc, 1, out)
        self.assertIn("wsdd", out)

    def test_two_session_buses_fail(self):
        rc, out = run_check(BASE + ["103 1 live dbus-daemon " + SESSION_BUS])
        self.assertEqual(rc, 1, out)
        self.assertIn("FAIL:", out)
        self.assertIn("dbus-daemon", out)
        self.assertIn("101", out)
        self.assertIn("103", out)

    def test_allowed_repeats_pass_and_are_not_reported(self):
        rc, out = run_check(BASE + [
            "810 1 live kworker/u8:4 [kworker/u8:4]",
            "811 1 live gsettings gsettings monitor org.mate.Marco.general theme",
            "812 1 live sleep sleep 300",
        ])
        self.assertEqual(rc, 0, out)
        self.assertNotIn("OTHER-DUP:", out)
        self.assertNotIn("FAIL:", out)

    def test_unlisted_repeat_is_reported_but_does_not_fail(self):
        rc, out = run_check(BASE + [
            "900 1 live glycin-image-rs /usr/libexec/glycin-loaders/2+/glycin-image-rs",
            "901 1 live glycin-image-rs /usr/libexec/glycin-loaders/2+/glycin-image-rs",
        ])
        self.assertEqual(rc, 0, out)
        self.assertIn("OTHER-DUP:", out)
        self.assertIn("glycin-image-rs", out)

    def test_session_bus_is_counted_per_user_session(self):
        # Two users each with one session bus is healthy; the argsU rule must
        # not fail it.
        rc, out = run_check(BASE + ["104 1 other dbus-daemon " + SESSION_BUS])
        self.assertEqual(rc, 0, out)
        self.assertNotIn("FAIL:", out)

    def test_smbd_main_only_is_counted(self):
        # The notifyd helper is not a second server; two init-parented smbd
        # mains are.
        rc, out = run_check(BASE)
        self.assertEqual(rc, 0, out)
        rc, out = run_check(BASE + ["502 1 root smbd /usr/sbin/smbd -D"])
        self.assertEqual(rc, 1, out)
        self.assertIn("smbd", out)

    def test_singleton_list_covers_every_task_name(self):
        names = []
        rules = set()
        for raw in SINGLETONS.read_text(encoding="utf-8").splitlines():
            if not raw.strip() or raw.lstrip().startswith("#"):
                continue
            fields = raw.split("\t", 3)
            self.assertEqual(len(fields), 4, "bad entry: %r" % raw)
            names.append(fields[0])
            rules.add(fields[1])
        for name in REQUIRED_NAMES:
            self.assertIn(name, names, "missing singleton entry: %s" % name)
        self.assertTrue(rules <= {"comm", "args", "argsU", "main", "allow"}, rules)


class GateWiringTest(unittest.TestCase):
    def test_gate_script_is_executable_and_syntactically_valid(self):
        self.assertTrue(os.access(GATE, os.X_OK), "%s is not executable" % GATE)
        proc = subprocess.run(["bash", "-n", str(GATE)], capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_release_step_and_make_target_exist(self):
        release = (ROOT / "scripts" / "release-gate.sh").read_text(encoding="utf-8")
        self.assertIn('run_step "idle-duplicates-gate"', release)
        self.assertGreater(release.index("reboot-loop"),
                           0)  # sanity: the step the task says to follow exists
        self.assertGreater(release.index("idle-duplicates-gate"),
                           release.index("reboot-loop"),
                           "the duplicates gate must run after the reboot-loop gate")
        makefile = (ROOT / "Makefile").read_text(encoding="utf-8")
        self.assertIn("idle-duplicates-gate:", makefile)
        checklist = (ROOT / "docs" / "dev" / "RELEASE-CHECKLIST.md").read_text(encoding="utf-8")
        self.assertIn("idle-duplicates-gate", checklist)


if __name__ == "__main__":
    unittest.main()