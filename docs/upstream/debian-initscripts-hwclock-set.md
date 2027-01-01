# Upstream report: initscripts hwclock-set stalls udev for up to 10 seconds

Status: ready to send, not sent yet.
Send to: submit@bugs.debian.org (Debian BTS, source package sysvinit).
Devuan takes sysvinit from Debian, so one Debian report covers both. The helper and
the rule are the same in Debian 3.18-3 (sid/forky) and Devuan 3.18-2devuan1.
Checked 2026-12-31: no open Debian bug about this.
Spaced's own workaround: `overlays/usr/lib/spaced-linux/spaced-hwclock-set` and
`overlays/etc/udev/rules.d/85-hwclock.rules` (#610).

---

Subject: initscripts: hwclock-set can hold up udev for 10 seconds when the kernel already set the clock

Package: initscripts
Version: 3.18-3
Severity: normal
Tags: patch

Hey!

/usr/lib/udev/hwclock-set runs hwclock twice. The second call (--hctosys) waits for the next RTC tick. On some machines that tick never shows up and the call sits there for 10 seconds. Everything else in early boot waits with it.

I hit this on Spaced Linux (Devuan based, initscripts 3.18-2devuan1, kernel 7.3.10, SysV init) in QEMU/KVM. The helper and the udev rule are the same in Debian 3.18-3, so it's not a Devuan thing.

From one boot trace (seconds since boot):

0.2436 rtc_cmos sets the system clock from rtc0
1.4607 hwclock-set starts
1.4633 to 1.4676 first hwclock call (--systz), 4 ms
1.4692 to 11.4823 second hwclock call (--hctosys), 10.01 s
11.4794 udev logs exit status 1 for the rtc0 helper

Two other boots took 596 ms and 722 ms in that second call. So it costs something on every boot, and 10 seconds when it goes bad.

The kernel already did the --hctosys part (CONFIG_RTC_HCTOSYS) and says so in /sys/class/rtc/rtc0/hctosys. Only the time zone step (--systz) is still needed. The patch below keeps --systz and only runs --hctosys when the kernel didn't set the clock. It also limits the rule to ACTION=="add" so a change or remove event doesn't run it again.

One thing I'm not sure about is drift correction. --hctosys applies /etc/adjtime drift and the kernel doesn't. If that matters to you, maybe keep --hctosys when adjtime has a drift factor.

Spaced has shipped this change since 1.27 (about 10 seconds off the worst boots).

--- a/debian/src/initscripts/usr/lib/udev/hwclock-set
+++ b/debian/src/initscripts/usr/lib/udev/hwclock-set
@@ -9,4 +9,11 @@
 fi
 
 /sbin/hwclock --rtc=$dev --systz
-/sbin/hwclock --rtc=$dev --hctosys
+
+# The kernel sets the system clock from the RTC at boot (CONFIG_RTC_HCTOSYS).
+# Reading it again waits for the next RTC tick, which can take 10 seconds and
+# holds up udev. Only do it when the kernel didn't.
+read -r hctosys 2>/dev/null < /sys/class/rtc/${dev##*/}/hctosys
+if [ "$hctosys" != 1 ]; then
+	/sbin/hwclock --rtc=$dev --hctosys
+fi
--- a/debian/src/initscripts/usr/lib/udev/rules.d/85-hwclock.rules
+++ b/debian/src/initscripts/usr/lib/udev/rules.d/85-hwclock.rules
@@ -1,4 +1,4 @@
 # Set the System Time from the Hardware Clock and set the kernel's timezone
 # value to the local timezone when the kernel clock module is loaded.
 
-KERNEL=="rtc0", RUN+="/usr/lib/udev/hwclock-set $root/$name"
+ACTION=="add", KERNEL=="rtc0", RUN+="/usr/lib/udev/hwclock-set $root/$name"

Let me know if you want the full trace or anything else.

rhY
