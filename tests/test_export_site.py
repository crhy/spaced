"""Offline tests for scripts/vm/bench/export-site.py (f483).

export-site.py turns the two showdown benchmark evidence CSVs (system.csv,
phoronix.csv) into the JSON the website's Benchmarks section reads. It is fully
offline: it reads CSVs given by --system/--phoronix and writes --out, never the
network. Every fixture CSV is written on the fly under a throwaway temp
directory; the real evidence tree and the real website/assets/bench output are
never touched.

sysvinit-only project: nothing systemd here.
"""

import csv
import json
import os
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXPORT = os.path.join(REPO_ROOT, "scripts", "vm", "bench", "export-site.py")

# The exact NUMERIC columns the script coerces (kept in sync with the script).
NUMERIC = ("boot_s", "settle_s", "ram_mib", "processes",
           "idle_cpu_pct", "ctxt_per_s", "idle_start_s")


def run_export(system_csv, phoronix_csv, out_csv):
    """Invoke export-site.py in a subprocess and return the CompletedProcess."""
    return subprocess.run(
        [sys.executable, EXPORT,
         "--system", system_csv,
         "--phoronix", phoronix_csv,
         "--out", out_csv],
        capture_output=True,
        text=True,
    )


def write_csv(path, header, rows):
    """Write a CSV file with the given header list and list-of-list rows."""
    with open(path, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(header)
        for row in rows:
            w.writerow(row)


class ExportSiteTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="export-site-")
        self.addCleanup(self.tmp.cleanup)
        self.system = os.path.join(self.tmp.name, "system.csv")
        self.phoronix = os.path.join(self.tmp.name, "phoronix.csv")
        self.out = os.path.join(self.tmp.name, "showdown.json")

    # system.csv header: a couple of string columns plus every NUMERIC column.
    def system_header(self):
        return ["name", "arch"] + list(NUMERIC)

    def test_happy_path_coercion(self):
        # Integral "4" must stay int, decimal "3.5" must stay float; string
        # columns (name, arch) must remain strings.
        write_csv(self.system, self.system_header(), [
            ["spaced", "x86_64", "4", "3.5", "1024", "120", "3.5", "50", "0"],
            ["other", "aarch64", "10", "2", "2048", "200", "7", "99", "1"],
        ])
        write_csv(self.phoronix, ["test", "value", "details"], [
            ["compile", "5", "seconds"],
        ])
        proc = run_export(self.system, self.phoronix, self.out)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertTrue(os.path.exists(self.out))
        with open(self.out) as fh:
            data = json.load(fh)

        self.assertEqual(data["measured"], "2026-11-22")
        self.assertEqual(len(data["distros"]), 2)

        first = data["distros"][0]
        # Integral NUMERIC values -> int.
        for key in ("boot_s", "ram_mib", "processes", "ctxt_per_s", "idle_start_s"):
            self.assertIsInstance(first[key], int)
        self.assertEqual(first["boot_s"], 4)
        self.assertEqual(first["ram_mib"], 1024)
        self.assertEqual(first["processes"], 120)
        self.assertEqual(first["ctxt_per_s"], 50)
        self.assertEqual(first["idle_start_s"], 0)
        # Non-integral NUMERIC values -> float.
        for key in ("settle_s", "idle_cpu_pct"):
            self.assertIsInstance(first[key], float)
            self.assertNotIsInstance(first[key], int)
        self.assertEqual(first["settle_s"], 3.5)
        self.assertEqual(first["idle_cpu_pct"], 3.5)
        # Non-NUMERIC columns stay raw strings.
        self.assertIsInstance(first["name"], str)
        self.assertIsInstance(first["arch"], str)
        self.assertEqual(first["name"], "spaced")
        self.assertEqual(first["arch"], "x86_64")

        # Second row: a different integral/decimal mix, still typed correctly.
        second = data["distros"][1]
        self.assertIsInstance(second["boot_s"], int)
        self.assertEqual(second["boot_s"], 10)
        self.assertIsInstance(second["settle_s"], int)  # "2" is integral -> int
        self.assertEqual(second["settle_s"], 2)
        self.assertEqual(second["arch"], "aarch64")

        # phoronix "value" is coerced the same way; other columns stay strings.
        prow = data["phoronix"][0]
        self.assertIsInstance(prow["value"], int)
        self.assertEqual(prow["value"], 5)
        self.assertIsInstance(prow["test"], str)
        self.assertIsInstance(prow["details"], str)

    def test_phoronix_decimal_value_stays_float(self):
        write_csv(self.system, self.system_header(), [
            ["spaced", "x86_64", "4", "3.5", "1024", "120", "3.5", "50", "0"],
        ])
        write_csv(self.phoronix, ["test", "value", "details"], [
            ["stream", "1234.5", "MB/s"],
        ])
        proc = run_export(self.system, self.phoronix, self.out)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        with open(self.out) as fh:
            data = json.load(fh)
        value = data["phoronix"][0]["value"]
        self.assertIsInstance(value, float)
        self.assertNotIsInstance(value, int)
        self.assertEqual(value, 1234.5)

    def test_empty_numeric_field_fails(self):
        # An empty NUMERIC field makes number("") raise -> no output row.
        write_csv(self.system, self.system_header(), [
            ["spaced", "x86_64", "4", "3.5", "1024", "120", "", "50", "0"],
        ])
        write_csv(self.phoronix, ["test", "value", "details"], [
            ["compile", "5", "seconds"],
        ])
        proc = run_export(self.system, self.phoronix, self.out)
        self.assertNotEqual(proc.returncode, 0)
        self.assertFalse(os.path.exists(self.out))

    def test_non_numeric_value_in_numeric_column_fails(self):
        # A non-numeric value in a NUMERIC column must fail, not emit a bad row.
        write_csv(self.system, self.system_header(), [
            ["spaced", "x86_64", "fast", "3.5", "1024", "120", "3.5", "50", "0"],
        ])
        write_csv(self.phoronix, ["test", "value", "details"], [
            ["compile", "5", "seconds"],
        ])
        proc = run_export(self.system, self.phoronix, self.out)
        self.assertNotEqual(proc.returncode, 0)
        self.assertFalse(os.path.exists(self.out))

    def test_non_numeric_phoronix_value_fails(self):
        write_csv(self.system, self.system_header(), [
            ["spaced", "x86_64", "4", "3.5", "1024", "120", "3.5", "50", "0"],
        ])
        write_csv(self.phoronix, ["test", "value", "details"], [
            ["compile", "not-a-number", "seconds"],
        ])
        proc = run_export(self.system, self.phoronix, self.out)
        self.assertNotEqual(proc.returncode, 0)
        self.assertFalse(os.path.exists(self.out))

    def test_empty_system_refuses_to_write(self):
        # system.csv header only, no data rows -> non-zero exit, stderr message,
        # and the --out file is never created.
        write_csv(self.system, self.system_header(), [])
        write_csv(self.phoronix, ["test", "value", "details"], [
            ["compile", "5", "seconds"],
        ])
        proc = run_export(self.system, self.phoronix, self.out)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("no rows read", proc.stderr)
        self.assertFalse(os.path.exists(self.out))

    def test_empty_phoronix_refuses_to_write(self):
        # Symmetric guard: a valid system but no phoronix rows also refuses.
        write_csv(self.system, self.system_header(), [
            ["spaced", "x86_64", "4", "3.5", "1024", "120", "3.5", "50", "0"],
        ])
        write_csv(self.phoronix, ["test", "value", "details"], [])
        proc = run_export(self.system, self.phoronix, self.out)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("no rows read", proc.stderr)
        self.assertFalse(os.path.exists(self.out))

    def test_output_trailing_newline(self):
        write_csv(self.system, self.system_header(), [
            ["spaced", "x86_64", "4", "3.5", "1024", "120", "3.5", "50", "0"],
        ])
        write_csv(self.phoronix, ["test", "value", "details"], [
            ["compile", "5", "seconds"],
        ])
        proc = run_export(self.system, self.phoronix, self.out)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        with open(self.out, "rb") as fh:
            raw = fh.read()
        self.assertTrue(raw.endswith(b"\n"))
        # json.dump(indent=2) then a trailing newline => parseable exactly once.
        self.assertEqual(json.loads(raw.decode())["measured"], "2026-11-22")


if __name__ == "__main__":
    unittest.main()
