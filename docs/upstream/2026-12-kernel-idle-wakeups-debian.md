# Draft upstream report (NOT sent — send only after rhY approves the exact text)

reportbug-style mail to Debian's kernel maintainers (src:linux). Measurements
come from `docs/benchmarks/12.26.2-idle-kernel.md` (task r1262m, 2026-12-12/13).
No duplicate found: Debian BTS `src=linux` (open + archive) and the Devuan BTS
(`src=linux`, archive=both, 2026-12-13) contain no matching report;
lore.kernel.org answers 403 from our network so upstream-list search was not
possible — stated in the mail below.

---

Package: src:linux
Version: 7.2.6-1
Severity: normal
Tags: none

Subject: Idle system takes 2.3-2.8x more timer interrupts and context switches on 7.2+ than on 7.1.x, on all CPUs, with no user workload

Dear Kernel Maintainers,

Summary: on an idle machine with no user workload, kernels 7.2 and newer take
about 2.3x more local timer interrupts and about 2.8x more context switches
than 7.1.x, and this shows up identically on every CPU. The jump lands exactly
at the 7.1.13 -> 7.2.6 kernel move. We diffed the Debian kernel configs and
ruled them out (no timer-related option changed between 7.1.10 and 7.2.6), and
ruled out every user-visible knob we could reach; the extra wakeups belong to
no userland task. We believe an upstream timer/hrtimer/nohz change between
7.1 and 7.2 makes the kernel arm far more short one-shot timers per CPU while
idle. Measurements, method, a three-command reproduction and the config diff
are below. This is observed on a Devuan-based desktop we work on (Spaced
Linux, MATE/sysvinit); the desktop layer is byte-identical across the
boundary, so the same should reproduce on any idle Debian system.

Measurements (60 s sample at guest uptime 300 s, idle, no SSH session open
during the sample, fresh QEMU/KVM guest per run: -cpu host, 4 vCPU, 8 GiB,
clocksource kvm-clock, cpuidle driver none, sysvinit, no user workload):

  Kernel    ctxt/s   LOC irq/s   source
  7.1.4     27.7     38.4        history run
  7.1.10    29.9     39.0        history run
  7.1.10    30.2     39.5        deep re-measure
  7.1.13    31.1     40.8        re-measure
  7.2.6     91.6     92.9        history run
  7.2.12    96.1     98.9        history run
  7.3.6     78.0     85.5        history run
  7.3.8     84.6     91.7        deep run
  7.3.8     85.7     92.2        history run

Every 7.1.x idle at LOC 38-44/s; every 7.2.x+ at LOC 85-99/s. LOC and context
switches move ~1:1 (each extra tick drags a context switch with it).

What we ruled out before blaming the kernel:

- Debian kernel config: we diffed the 7.1.10-1 and 7.2.6-1 source configs
  (debian/config base + amd64 fragments). No timer-related option changed:
  CONFIG_HZ_250=y, # CONFIG_NO_HZ_IDLE is not set, CONFIG_NO_HZ_FULL=y,
  # CONFIG_NO_HZ is not set, CONFIG_HIGH_RES_TIMERS=y, all CONFIG_DAMON*=y,
  CONFIG_RCU_CPU_STALL_TIMEOUT=21, CONFIG_RCU_LAZY=y, CONFIG_PREEMPT_LAZY=y,
  CONFIG_CPU_IDLE=y, # CONFIG_WQ_POWER_EFFICIENT_DEFAULT is not set —
  identical on both. The only real changes are driver-level additions and
  removals, CMA enabled (CONFIG_CMA=y, CONFIG_CMA_SIZE_MBYTES=0 in the amd64
  fragment, so no region is reserved) and the compiler moving gcc-15 ->
  gcc-16. Our host's compiled configs /boot/config-7.1.13+deb14-amd64 and
  /boot/config-7.3.8+deb14-amd64 agree on all of the above too.
- The distribution layer: boot cmdline byte-identical across the boundary
  releases (no nohz/tick option added), same module set, no timer-relevant
  sysctl difference (vm.compaction_proactiveness=20 and vm.stat_interval=1 on
  both), same THP state, same clocksource/cpuidle.
- Runtime knobs, A/B-tested on 7.3.8 (two boots each, quiet window): DAMON off
  (damon_stat/damon_reclaim/damon_lru_sort enabled=N) no effect (88.3 ctxt/s,
  92.0 LOC/s vs 83.2/87.1 control); vm.stat_interval=10 no effect (86.1/93.3);
  THP defrag=never+enabled=madvise no effect (91.2/97.4). Only
  vm.compaction_proactiveness=0 trims anything: 77.3 ctxt/s, 80.2 LOC/s,
  i.e. -7% — both runs below both control runs. That is ~8% of the excess,
  not the cause (see workaround below).

What the extra wakeups look like (deep diff, 7.1.10 vs 7.3.8, quiet window):

- The extra LOC lands on all four CPUs (per-CPU /proc/interrupts deltas over
  the window: 650/255/836/632 -> 2299/1074/995/1135 per 60 s), so it is not
  one stray timer pinned to one CPU. CPU0 carries the largest absolute
  increase (+27.5/s), CPU1 the largest relative one (4.3 -> 17.9/s).
- /proc/timer_list right after the window: the callback set is essentially
  unchanged — tick_nohz_handler x4 (one nohz oneshot per CPU),
  watchdog_timer_fn x4, dl_task_timer x4, sync_timer_callback x1,
  timerfd_tmrproc x1 on both (7.1.10 additionally carried one
  drm_vblank_timer_function, 7.3.8 none). What grows is the count of pending
  hrtimer_wakeup timers: 25 -> 45, concentrated on CPU0 (2 -> 15), several
  with sub-second expiries (43-452 ms at snapshot time). The kernel programs
  far more short one-shot timer expiries per CPU on an idle system; the same
  callbacks simply fire ~2.4x more often.
- Attribution: per-task context-switch accounting grows only 11.7 -> 14.4/s
  (kworker events / mm_percpu_wq +0.7-1.8/s each, rcu_preempt +0.8/s); the
  remaining ~50 ctxt/s belongs to no task. This is kernel-internal wakeup
  work; the rise of per-CPU mm_percpu_wq/events kworker activity points at
  the workqueue wakeup side, and the per-CPU hrtimer re-arm while idle at the
  timer side.

Suggested upstream focus: whatever changed between 7.1.13 and 7.2.6 in the
hrtimer/nohz re-arm path or the workqueue wakeup path. The 7.2 release notes
(kernelnewbies.org/Linux_7.2) list three timer-related merge groups; the first
two are the likely window:

  timers-core-2026-06-13 merge:
  https://git.kernel.org/pub/scm/linux/kernel/git/torvalds/linux.git/commit/?id=a60ce761d99ff2d9eefe33374c5f20726465a140
  timers-nohz-2026-06-13 merge:
  https://git.kernel.org/pub/scm/linux/kernel/git/torvalds/linux.git/commit/?id=a53fcff8fc7530f59a8171824ed586200df724a0
  timekeeping updates merge:
  https://git.kernel.org/pub/scm/linux/kernel/git/torvalds/linux.git/commit/?id=2d6d57f889f3a5e7d19009c560ea2002cdde9fb8

We could not search lore.kernel.org (HTTP 403 from our network), so we cannot
confirm whether this was reported upstream already; Debian BTS and the Devuan
BTS show no matching report.

One-line workaround (measured, not a fix): vm.compaction_proactiveness=0 cuts
idle cost from 83.2 ctxt/s / 87.1 LOC/s to 77.3 / 80.2 (2+2 boots on 7.3.8,
tight spread, ~-7%). Everything else we tried does nothing, so the excess
above 7.1.x is not reachable from userspace.

Reproduce in three commands (idle system, no login session, ~300 s after
boot, same hardware class — 4 vCPU KVM guest, kvm-clock):

  1. cp /proc/interrupts /tmp/i1 && grep '^ctxt' /proc/stat > /tmp/c1
  2. sleep 60 && cp /proc/interrupts /tmp/i2 && grep '^ctxt' /proc/stat > /tmp/c2
  3. awk 'FNR==NR{if($1=="LOC:")for(i=2;i<=NF-2;i++)a[i]=$i;next} $1=="LOC:"{for(i=2;i<=NF-2;i++)printf "cpu%d: %.1f LOC/s\n",i-2,($i-a[i])/60}' /tmp/i1 /tmp/i2 && awk 'FNR==NR{c=$2;next}{printf "ctxt/s: %.1f\n",($2-c)/60}' /tmp/c1 /tmp/c2

On 7.1.10 this shows ~39 LOC/s total and ~30 ctxt/s; on 7.2.6+ it shows
~92 LOC/s and ~92 ctxt/s on the same hardware with the same idle state.
/proc/timer_list after step 2 shows the pending hrtimer_wakeup growth.

Reported on behalf of the developers of Spaced Linux, a Devuan-based desktop
we work on. Happy to provide the raw per-CPU snapshots, sysctl dumps and
boot logs (uptime-300 s samples, one fresh VM per run) on request.