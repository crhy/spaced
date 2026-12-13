# Upstream note (NOT sent — send only after rhY approves)

Devuan ships Debian's kernel packages unchanged, and we diffed the Debian
kernel configs between the 7.1.10 and 7.2.6 packages: no timer-related option
changed (CONFIG_HZ_250, NO_HZ_FULL, HIGH_RES_TIMERS, DAMON, RCU, PREEMPT_LAZY,
CPU_IDLE, WQ_POWER_EFFICIENT all identical). The idle timer-interrupt jump is
therefore not a Devuan-side default; it is the kernel itself. Full measurements,
cause analysis and reproduction are in the Debian report draft:
docs/upstream/2026-12-kernel-idle-wakeups-debian.md. No matching report exists
in the Devuan BTS either (src=linux, archive=both, searched 2026-12-13).