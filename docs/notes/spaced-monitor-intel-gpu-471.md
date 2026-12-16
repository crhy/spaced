---
name: spaced-monitor-intel-gpu-471
description: "crhy/spaced#471 (2026-12-15): the pinned Spaced Monitor 0.1.11 already reads the i915 rc6/frequency sysfs unprivileged, but it has no xe paths and its first-sample/counter-reset numbers were fabricated; branch strata/s1228e-spaced-monitor-intel-gpu in crhy/spacedmonitor adds xe frequency discovery, honest unavailable/reset semantics and an 'estimated' label."
metadata:
  type: project
---

rhY's 12.26 release review (crhy/spaced#471): keep the monitor unprivileged; the distribution pins component 0.1.11, so compare the released artifact with upstream before assuming Intel support is installed; extend discovery to the actual driver layout rather than hardcoding card0; the rc6 figure is an estimate (elapsed time outside the low-power state, not engine busy) — label it accurately; show unavailable data as unavailable, never 0%; acceptance needs fixtures for missing/unreadable counters, counter reset and suspend/resume, plus a real Intel idle/load check as an ordinary user; if the fix is only upstream, release it, update the pin and publish to Spaced APT.

**Step 1 finding (verified 2026-12-16):** the pinned artifact and upstream are the same bytes — `SPACED_MONITOR_SHA256=f2b7cf4bbe6e489d3ee46527471b9d3dcf4148f39327c642ab237df5b40413d6` in `config/external-artifacts.conf` matches the GitHub release asset `spaced-monitor_0.1.11_all.deb` (`sha256sum`), and crhy/spacedmonitor `origin/main` is tag v0.1.11 (2071254). That release **does** contain the unprivileged i915 reader (`IntelGpu` in `spaced_monitor/collect.py`), but **no xe paths at all** — and no newer release exists to bump the pin to.

**What 0.1.11 reads (i915), all world-readable (0444), no root:**

- busy: `cardN/gt/gt0/rc6_residency_ms` (newer kernels) or `cardN/power/rc6_residency_ms` (older);
- frequency: `cardN/gt/gt0/gt_act_freq_mhz`, else `cardN/gt_act_freq_mhz`, then the `gt_cur_freq_mhz` equivalents; scale from `gt_max_freq_mhz`;
- memory pool: `/proc/driver/i915/aperture_size`, else MemTotal from `/proc/meminfo`; per-process usage stays None — the card says "Not reported by the iGPU driver without root";
- power: the RAPL `/sys/class/powercap/intel-rapl:0:*/` domain named uncore/gpu/gt, from `energy_uj` + `max_energy_range_uj`.

**What the xe driver actually exposes (verified against torvalds/linux master):** no rc6/residency sysfs file exists for xe, and its PMU event `gt_c6_residency` rejects unprivileged perf opens at `perf_event_paranoid >= 1`. Frequency lives under `cardN/tileM/gtK/freq0/` in MHz: `act_freq` (resolved by PCODE), `cur_freq` (requested by GuC PC), `rp0_freq` (the maximum RPN level).

**Branch `strata/s1228e-spaced-monitor-intel-gpu` in crhy/spacedmonitor (not yet released):**

- xe frequency discovery globs every `tile*/gt*/freq0/{act_freq,cur_freq,rp0_freq}` — nothing hardcoded to card0/tile0/gt0; xe busy stays None, drawn "—", never a fake 0%, until the per-client DRM fdinfo engine stats land (sibling task sm1227);
- the first sample only primes the rc6 counter, and a counter that went backwards (driver reload, suspend/resume) re-primes: both now read "—" (unavailable), replacing the fabricated 0% (first sample) and the bogus 100% (counter reset) the old code showed;
- the rc6 figure carries `usage_note = "estimated from render-idle (RC6) residency, not engine busy"`, drawn next to the Usage row, per rhY's measurement distinction;
- every reading is still optional: a missing or unreadable file yields None → "—", and the card still draws (never blank).

**Acceptance status:** the fixture tests are in `tests/test_intel_gpu.py` (TestXeDriver: globbed frequency, multi-tile, cur_freq fallback, unreadable file; TestRc6CounterReset: reset-then-recovery and suspend clock-jump) — 660 unit tests green and `bash scripts/check.sh` green except `tests/ui_compact.py`, which fails identically on origin/main on this host (`AssertionError: (529.0, 524.0)` — the compact 850x620 overview vs this machine's sensor load; pre-existing, unrelated to the diff). The real Intel idle/load check could not run here: this host has no Intel GPU (NVIDIA RTX 4070 Ti SUPER + AMD Raphael 610M, kernel 7.3.8+deb14-amd64, spaced-monitor 0.1.11 installed, perf_event_paranoid=3); it needs rhY's Intel PC, run as an ordinary user.

**Still open:** release crhy/spacedmonitor 0.1.12 from the branch, bump `SPACED_MONITOR_VERSION` / `SPACED_MONITOR_RELEASE_TAG` / `SPACED_MONITOR_SHA256` in `config/external-artifacts.conf` (spaced `scripts/check.sh` asserts 0.1.11 until then) and publish to Spaced APT. The component branch waits to be pushed: `git -C /home/rhy/strata-fleet/repos/spacedmonitor push -u origin strata/s1228e-spaced-monitor-intel-gpu`.