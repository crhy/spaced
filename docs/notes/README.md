# Project notes

Working notes, decisions and standing orders for this project, kept by Claude Code while working with rhY. Each file is one fact or decision; `[[name]]` links point to other notes (some live in other crhy repos' `docs/notes/`).

- [spaced-no-systemd](spaced-no-systemd.md): Spaced Linux is Devuan-based and sysvinit-only; systemd must never be introduced, and even naming it as a design reference is unwelcome.
- [spaced-never-means-never](spaced-never-means-never.md): On Spaced Linux, a user-facing "Never" setting must be absolute, even when honouring it costs related behaviour like the idle screen lock.
- [spaced-linux-dev-machine](spaced-linux-dev-machine.md): rhY's own workstation runs Spaced Linux, so Spaced changes can be verified here directly — on a private Xvfb display, never rhY's session.
- [spaced-linux-version-scheme](spaced-linux-version-scheme.md): Spaced Linux releases are numbered month.year, so 9.26 is September 2026 and the release after 12.26 is 1.27, not 13.26.
- [spacedrgb-lcd-ghosting](spacedrgb-lcd-ghosting.md): Lian Li GA II Vision LCD panel is faulty (holds images after 30 s); RMA advised. Spaced RGB got Clean LCD (10 min) and looping video (2026-10-31)
- [spaced-monitor-issue385](spaced-monitor-issue385.md): Standing order 2026-10-31: after the Strata vs Avalon A/B test, the winning engine builds Spaced Monitor (crhy/spaced#385)
- [spaced-apps-follow-theme](spaced-apps-follow-theme.md): rhY wants every Spaced app to take colours from the active desktop theme (navy for Win dark themes, grey for Spaced Dark/Mint, light for light themes), live; series th01-th06
- [spaced-theme-monitor-dies](spaced-theme-monitor-dies.md): Theme switching "broke" on rhY's PC because spaced-theme-monitor died silently (2026-10-31 ~11:10); fix th07 queued on theme-follow for the next Spaced release.
- [strata-vs-avalon-ab](strata-vs-avalon-ab.md): Strata vs Avalon A/B = both engines build Spaced Monitor from the same 9 tasks; setup, files and how to resume (2026-10-31)
- [notes-live-on-github](notes-live-on-github.md): rhY's rule (2026-11-01): all Spaced/theme data and every memory note must be on GitHub; upload each note to its repo's docs/notes/ right after writing it.
- [spaced-no-prs-batch-into-release](spaced-no-prs-batch-into-release.md): No PRs for Spaced fixes; fixes go on branches with a crhy/spaced issue and all ship together in the next release (2026-11-07).
- [spaced-11261-release-state](spaced-11261-release-state.md): Spaced Linux 11.26.1 was published on 2026-11-13 with APT revision 11.26.1-2; the elogind-upgrade session loss found afterwards and what is still open.
- [spaced-rhy-decisions-11261](spaced-rhy-decisions-11261.md): Product decisions rhY made during the 11.26.1 release: licence, live ISO root login, rescue tools live-only, Samba, anacron, APT expiry.
- [spaced-migration-report](spaced-migration-report.md): Issue #417 migration path: the read-only report (spaced-migration-report + generated app-set.txt) ships; the Bazaar queue, the uninstall list and the assistant are still rhY's to choose (2026-11-15)
- [spaced-strata-roadmap](spaced-strata-roadmap.md): After the harness benchmark: Spaced Monitor cards for the 2nd GPU, then 11.26.3 with Strata incl. the permanent xkill red X fix (root cause: Adwaita cursor theme has no pirate), and ten Spaced improvement ideas (2026-11-20).
- [spaced-monitor-intel-gpu-471](spaced-monitor-intel-gpu-471.md): crhy/spaced#471 (2026-12-16): the pinned Spaced Monitor 0.1.11 has the i915 reader but no xe paths; the spacedmonitor branch adds xe freq0 discovery, honest unavailable/counter-reset semantics and an "estimated" label; the pin moves with the 0.1.12 release.
- [printing-coverage](printing-coverage.md): Issue #495 (2026-12-17): what every Spaced install can print to - the backend/driver inventory, the Debian task-print-server and Linux Mint comparison, the ipp-usb + hplip + printer-driver-* additions with ISO size deltas, and the deliberate omissions.
