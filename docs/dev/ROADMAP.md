# Roadmap: improvements for later releases

This is the open half of the Spaced Linux 11.26.1 release audit of 2026-11-13: twelve audits produced 171 findings, 98 of them were fixed on the 11.26.1 branch, 3 are standing decisions by rhY, and the remaining 70 are collected here.
Priority `High` is an audit BLOCKER, or a MAJOR that affects safety, data or security; `Medium` is any other MAJOR; `Low` is a MINOR.
Rows are sorted High first inside each section, and every row names the file it is about.
The id in the first column (for example `a07-01`) is the row in the 11.26.1 audit report; two ids on one row mean two audits found the same problem.
An issue number is added to a row when the item is filed on GitHub, so the row and the issue stay linked.
Two findings are deliberately not listed as problems: the live image keeps root login over SSH with a documented password, and Samba file sharing listens from first boot.

## Installer and first boot

| Priority | What | Why it matters | Where | Suggested change |
|---|---|---|---|---|

## Updates and packages

| Priority | What | Why it matters | Where | Suggested change |
|---|---|---|---|---|

## Tests and release gate

| Priority | What | Why it matters | Where | Suggested change |
|---|---|---|---|---|
| Medium | `#424` - the cross-OS benchmark matrix measures Spaced only. | [#424](https://github.com/crhy/spaced/issues/424) asks for KVM benchmarks against the 5-10 most popular OSes; the probe, runner and comparator now exist (`scripts/vm/bench/guest-probe.sh`, `run-bench.sh`, `compare.py`), but no other operating system's ISO is on the build machine and its network cannot fetch one, so every metric still has data for exactly one OS and `compare.py` refuses to rank any of them. | `scripts/vm/bench/matrix.conf`, `scripts/vm/bench/run-bench.sh`, `docs/dev/VM-BENCHMARKS.md` | Fetch and verify each distro ISO by hand, add one `<label> <iso-path>` line per distro to `matrix.conf`, run `run-bench.sh` in the background and `compare.py` over the rows that land, then start the "adjust until 1st place" loop. See [docs/dev/VM-BENCHMARKS.md](VM-BENCHMARKS.md). |

## Documentation

| Priority | What | Why it matters | Where | Suggested change |
|---|---|---|---|---|

## Website

| Priority | What | Why it matters | Where | Suggested change |
|---|---|---|---|---|

## How to use this list

File a GitHub issue for one item before working on it, and put the issue number in the row so the
row and the issue stay linked. Fixes go on a branch, are proven by `make check` and a test that
fails without the change, and ship in the next release rather than as separate pull requests: see
[docs/notes/spaced-no-prs-batch-into-release.md](../notes/spaced-no-prs-batch-into-release.md).
Findings already fixed for 11.26.1 are not repeated here; the release notes and `docs/dev/FIXES.md`
record them.
