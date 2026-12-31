"""#659 boot streak and #660 repeated update/undo cycles: the scripts keep
their contract (source checks; the VM runs are documented on the issues)."""
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STREAK = ROOT / "scripts/vm/qemu/installed-boot-streak.sh"
UNDO = ROOT / "scripts/vm/qemu/undo-update-gate.sh"


class BootStreakTests(unittest.TestCase):
    def setUp(self):
        self.text = STREAK.read_text(encoding="utf-8")

    def test_it_parses(self):
        subprocess.run(["bash", "-n", str(STREAK)], check=True)

    def test_the_source_disk_is_never_written(self):
        self.assertIn('qemu-img create -f qcow2 -F qcow2 -b "$SRC_DISK" "$DISK"', self.text)
        self.assertIn('DISK="$OUT/streak-overlay.qcow2"', self.text)

    def test_every_boot_checks_the_whole_desktop(self):
        for check in ("check=clean", "check=kernel", "check=panel", "check=x",
                      "check=terminal", "check=sound", "check=network", "last -x",
                      "xprop -root _NET_ACTIVE_WINDOW", "mate-terminal --version", "pactl info"):
            self.assertIn(check, self.text)

    def test_a_failed_boot_ends_the_streak(self):
        self.assertIn('RESULT: FAIL at boot $n', self.text)
        self.assertIn("SPACED_STREAK_BREAK_AT", self.text)
        self.assertIn("Exit codes: 0 = all BOOTS passed", self.text)

    def test_usage_without_a_disk_exits_2(self):
        result = subprocess.run(["bash", str(STREAK)], capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)
        self.assertIn("Usage: installed-boot-streak.sh DISK [BOOTS=100]", result.stderr)


class UndoCycleTests(unittest.TestCase):
    def setUp(self):
        self.text = UNDO.read_text(encoding="utf-8")

    def test_it_parses(self):
        subprocess.run(["bash", "-n", str(UNDO)], check=True)

    def test_cycles_repeat_update_undo_and_verify(self):
        self.assertIn("CYCLES=${SPACED_UNDO_CYCLES:-1}", self.text)
        self.assertIn('for CYCLE in $(seq 1 "$CYCLES"); do', self.text)
        self.assertIn('RESULT: FAIL at update/undo cycle $CYCLE of $CYCLES', self.text)

    def test_home_files_must_be_unchanged_after_every_undo(self):
        self.assertIn('cmp -s "$OUT/home-before.sha256" "$OUT/home-after$C.sha256"', self.text)

    def test_the_package_list_has_one_package_per_line(self):
        # It was one long line: the comparison held, but the count read 1 and
        # a diff would show nothing useful.
        self.assertIn("\\${db:Status-Status}\\n'", self.text)

    def test_the_first_cycle_keeps_the_gate_log_names(self):
        self.assertIn('[ "$CYCLE" -eq 1 ] || C="-c$CYCLE"', self.text)


if __name__ == "__main__":
    unittest.main()


class InstalledBenchTests(unittest.TestCase):
    """#643 installed benchmark and #645 lock trace keep their contract."""

    def test_both_parse(self):
        for name in ("installed-bench.sh", "lock-idle-trace.sh"):
            subprocess.run(["bash", "-n", str(ROOT / "scripts/vm/bench" / name)], check=True)

    def test_the_benchmark_pins_its_rig_and_measures_every_metric(self):
        text = (ROOT / "scripts/vm/bench/installed-bench.sh").read_text(encoding="utf-8")
        self.assertIn("RAM=${SPACED_BENCH_RAM:-8192}", text)
        self.assertIn("CPUS=4", text)
        self.assertIn("time.sleep(max(0.0, 0.25", text)
        for column in ("desktop_s", "ready_s", "used_mib", "pids", "ctxt_s", "cpu_pct", "terminal_s"):
            self.assertIn(column, text)
        self.assertIn("busy=user+nice+system+irq+softirq+steal-guest-guest_nice", text)
        self.assertIn("is missing a value; files kept", text)

    def test_the_lock_trace_unlocks_like_a_person_and_checks_it(self):
        text = (ROOT / "scripts/vm/bench/lock-idle-trace.sh").read_text(encoding="utf-8")
        self.assertIn("mate-screensave", text)
        self.assertIn("still locked: cannot measure unlocked2", text)
        for window in ("measure unlocked", "measure locked", "measure blanked", "measure unlocked2"):
            self.assertIn(window, text)
