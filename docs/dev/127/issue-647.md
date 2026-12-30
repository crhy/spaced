# #647 — start the peer worker when there is work

The idle peer worker has no reason to remain resident when its on-disk queue
is empty. Keep the existing sysvinit service and queue format, but start the
worker only for a download request or an unexpired seed. Exit after the last
request ends or seed expires.

## Change

The init script asks the helper whether work is pending before starting the
unprivileged worker. Boot still starts queued seeds, and the upload setting
still controls whether sharing is enabled. Spaced Update can now prepare a
peer download while the worker is stopped. Both download preparation and
collection of verified APT archives wake the worker after writing the queue.

Waking uses the existing serialized service restart: a plain start could
observe a worker that has decided to exit and leave the newly written queue
unattended. A restart can briefly reconnect existing seeds; their files and
expiry dates remain intact. No extra resident supervisor is needed.

A metered connection pauses a nonempty queue using the existing network
recheck, so sharing resumes when the connection allows it. An empty queue
exits without a network query or another wait. Signature verification,
archive verification, upload limits, cache limits and normal APT fallback
are unchanged.

## Installed-VM experiment

The baseline is commit `d5ca9fb25420e714d0c097a1bc9098f87e451ea4`.
Use separate writable qcow2 overlays of the same installed 12.26.4 desktop
image (`build/issue-644/base.qcow2`), staging only the three production files
from this change. This tests the worker lifecycle on an installed system;
it is not a fresh 1.27 ISO qualification.

Both runs use `scripts/vm/qemu/common.sh`: KVM, host CPU, four vCPUs, 8192 MiB,
standard VGA, virtio disk/network and a headless display. Reboot after
staging, require MATE panel, Caja and Compiz, then measure worker PSS at
299 seconds of guest uptime. Run the unchanged
`scripts/vm/bench/guest-probe.sh` over its fixed 300–360 second idle window,
and inspect the worker again at about 420 seconds. Compare the init links,
desktop autostart hashes and process lists as well.

Local scripts and logs are in `build/issue-647/`: `run.sh`, `snapshot.py`,
`before/measurement.log`, `after/measurement.log` and `functional.log`.
An interrupted initial baseline is retained in `interrupted-before/` and
excluded from the comparison.

| Measurement | Before | After |
| --- | ---: | ---: |
| Peer workers at ~299 s | 1 | 0 |
| Peer worker PSS at ~299 s | 12,929 KiB | 0 KiB |
| Peer worker PSS at ~420 s | 12,829 KiB | 0 KiB |
| Whole-guest used memory at ~299 s | 997.8 MiB | 986.7 MiB |
| Processes at ~299 s | 202 | 201 |
| Idle CPU, 60-second window | 0.05% | 0.09% |

The idle windows began at 300.1 and 300.3 seconds respectively, both with
`idle_status=ok` and a measured duration of 60.006 seconds. The direct result
is removal of about 12.6 MiB of idle worker PSS. Whole-guest memory includes
desktop variation; this single pair establishes no CPU or boot-speed gain.
The worker stayed absent at 420.35 seconds, beyond the sample window.

Init links and desktop autostart hashes match (`comparison.log`). Both
process lists contain MATE panel, Caja and Compiz, and both QMP screenshots
(`before/desktop.png`, `after/desktop.png`) show the desktop and bottom panel.
No other service, recovery path or desktop component was changed.

Recommendation: keep this change for 1.27. It removes the empty worker's
resident memory without a new supervisor or queue format. Keep the worker
alive while a queued transfer is paused by the metered-network policy so
automatic resumption remains available.

## Verification and rollback

The regression tests exercise empty startup and exit, pending downloads and
seeds, expiry, metered pause/resume, wakeup after publishing the queue,
verified-cache reuse without wakeup, and the updater's normal APT fallback.
The loopback transfer test also requires the download worker to exit and a
new seed worker to start.

`bash scripts/check.sh` passed: 2,565 tests, with nine environment-dependent
skips. All 21 peer tests passed without skips inside the installed VM,
including the real libtorrent loopback transfer. The additional VM lifecycle
check used the actual init script and unprivileged worker: download timeout
and APT fallback, verified archive collection, off/on with a retained seed,
boot resumption of that seed, expiry and an empty service start all passed.
It also checked that workers did not inherit the init lock. Synthetic
archives exercised the lifecycle; the regression suite separately checks
signature rejection and archive tampering.

Revert the commit for this issue, reinstall the three production files and
restart `/etc/init.d/spaced-peers`. There is no queue migration or new
configuration to undo; existing seed metadata remains readable by the old
worker.
