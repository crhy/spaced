# #644 — display repair deadline (1.27)

Recommendation: keep the five-minute power-policy repair, but run it from the
existing unlock event loop. This removes the dedicated timer shell and its
`sleep` child without removing a repair action or changing desktop services.

## Implementation and regression coverage

`spaced-display-repair --watch` uses Linux `/proc/uptime` (including suspended
time), read with shell builtins, for a 300-second deadline. The bus read waits
only until that deadline. Every event also checks it, so continuous traffic
cannot keep resetting the wait and starve reconciliation. An expired deadline
runs the existing power-policy function and schedules the next interval after
it finishes, as the old sleep loop did. Partial lines survive read timeouts;
bus EOF and logout still clean up the subscriptions.

`tests/test_display_policy.py` exercises the real loop with the interval
shortened to two seconds in a temporary copy, without a production override:

- Two consecutive repairs on both a quiet bus and a continuous event flood,
  each no more than one second late.
- Recovery when a driver restores DPMS without a settings change (the hotplug
  failure mode), while preserving the user's screensaver preference.
- An unlock line split across a deadline, and elapsed uptime across suspend.
- Bus EOF; the existing tests also cover unlock-only output repair, settings
  transitions, and cleanup of all monitor children.

## Installed VM experiment

One change per run: the display helper only. Baseline is the helper from
`d1f0db85`; candidate is this change. Both run on independent writable overlays
of the same installed Spaced 12.26.4 golden image, with root on `/dev/vda1`
(ext4), MATE, Caja, Compiz, the visible bottom panel, and the original sysvinit
services. This is an isolated helper comparison, not a complete 1.27 ISO test.
The golden image stays read-only; all writable disks and evidence are under
`build/issue-644/`.

The runner uses `scripts/vm/qemu/common.sh` with KVM, 4 vCPUs, 8192 MiB RAM,
standard VGA, and a private forwarded SSH port. It stages each helper, reboots,
waits for the desktop, and uses the unmodified
`scripts/vm/bench/guest-probe.sh` for the same guest-uptime 300–360 second CPU
window. Process trees are recorded just before and after that window, along
with service links and autostart checksums. The first five-minute repair falls
inside the measured window in both runs. No services or recovery actions are
removed, and no work is moved beyond the measurement window.

Local evidence: `build/issue-644/run-bench.sh`, `bench.log`,
`before/measurement.log`, `after/measurement.log`, and desktop screenshots.

Measured on 29 December 2026 (one paired run):

| Measurement | Before | After |
| --- | ---: | ---: |
| Display helper tree, before and after the sample | 8 processes | 6 processes |
| Total guest processes | 202 | 200 |
| Used memory | 993.1 MiB | 993.4 MiB |
| Idle CPU | 0.30% | 0.19% |
| Context switches per second | 246.4 | 201.1 |
| Interrupts per second | 216.7 | 195.6 |
| CPU sample start, guest uptime | 300.5 s | 300.3 s |
| CPU sample duration | 60.007 s | 60.007 s |
| Installed packages | 1230 | 1230 |

The process trees identify exactly the removed timer shell and `sleep 300`;
both GSettings subscriptions and the unlock subscription remain. All 34
runlevel service links and 30 autostart entries/checksums match. Screenshots
show the same full desktop and panel. The supported gain is two fewer resident
processes. Memory is effectively unchanged, and one pair does not establish
a CPU, wakeup, or boot-time improvement; source checks were also running on
the host during the experiment.

The candidate helper's SHA-256 is
`830911c185ec86824f754e72bec2a6af2216ee658306be2f8ebd5e488e039a45`;
the baseline's is
`4c527473292cb6c726328a7ac96389fbabb9ae2ee0f1f0c130777b636b9be389`.

## Verification

- Focused display-policy tests: 29 passed.
- `bash scripts/check.sh`: passed, including 2565 tests (nine existing
  environment-dependent skips), ShellCheck, and the panel background gate.
  No checks or skip conditions were changed.
- Installed VM: real screensaver activation/deactivation repaired a deliberately
  restored 601-second X screen timeout under the Never policy. Guest suspend
  to RAM, QMP wakeup, and unlock also repaired it with the same watcher PIDs.
  After changing the output to 1024×768 and back to 1280×800, another reset
  at uptime 412.38 s was repaired by the production timer by 609.09 s, with
  the panel, Caja, and Compiz still running. Evidence:
  `build/issue-644/suspend-never.log` and `functional.log`.

Physical connector hotplug is not covered by this virtual display. The
regression tests cover its driver-policy reset mechanism; physical hardware
and full 1.27 ISO validation remain release-level checks.

## Revert

Revert the commit titled `Fold display repair timer into unlock loop (#644)`
and restage the helper (or rebuild the package). Log out and back in to replace
the running watcher. This restores the previous independent timer; there is
no configuration migration, package dependency, or user-setting change.
