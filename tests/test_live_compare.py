"""The parts of scripts/vm/bench/live-compare.py that work without a virtual machine."""
import importlib.util
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("live_compare", ROOT / "scripts/vm/bench/live-compare.py")
live_compare = importlib.util.module_from_spec(spec)
spec.loader.exec_module(live_compare)

PROBE = """uptime 300
MemTotal:        8132000 kB
MemAvailable:    7108000 kB
procs 210
ctxt 1000
cpu  100 0 100 1000 0 0 0 0 0 0
ctxt 7000
cpu  110 0 110 1970 10 0 0 0 0 0
"""


class LiveCompareTests(unittest.TestCase):
    def test_process_arguments_cannot_supply_or_overwrite_counters(self):
        listing = " 123 tool --cpu 4 MemAvailable: 10 kB ctxt 12\n"
        self.assertEqual(live_compare.parse_probe(PROBE + listing),
                         live_compare.parse_probe(PROBE))
        with self.assertRaises(ValueError):
            live_compare.parse_probe(PROBE.rsplit("cpu", 1)[0] + listing)

    def test_the_probe_output_becomes_the_published_numbers(self):
        self.assertEqual(live_compare.parse_probe(PROBE), {
            "ram_mib": 1000.0, "processes": 210, "ctxt_per_s": 100.0,
            "idle_cpu_pct": 2.0, "probe_uptime_s": 300})

    def test_the_desktop_counts_from_the_picture_that_stays(self):
        pictures = [(1, .1), (2, .98), (3, .4), (4, .97), (5, 1.0)]
        self.assertEqual(live_compare.settled(pictures), 4)
        self.assertEqual(live_compare.settled([(1, 1.0), (2, 1.0)]), 1)

    def test_the_website_shows_only_measured_rows(self):
        script = (ROOT / "website/benchmarks.js").read_text(encoding="utf-8")
        self.assertIn("unit: ' MiB'", script)
        self.assertEqual(script.count("Context switches per second"), 2)
        name = script.split("DATA_URL = '", 1)[1].split("'", 1)[0]
        rows = json.loads((ROOT / "website" / name).read_text(encoding="utf-8"))
        installed, rows = rows["installed"], rows["distros"]
        for row in installed:
            self.assertEqual(row["boot_s"], sorted(row["boot_runs"])[len(row["boot_runs"]) // 2])
        self.assertTrue(rows[0]["distro"].startswith("Spaced"))
        for row in rows:
            for key in ("ram_mib", "processes", "idle_cpu_pct", "ctxt_per_s"):
                with self.subTest(distro=row["distro"], key=key):
                    self.assertGreaterEqual(row[key], 0)


if __name__ == "__main__":
    unittest.main()
