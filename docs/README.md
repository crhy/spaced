# Documentation index

Everything under `docs/`, in three groups. User guides live in `user/`,
developer guides in `dev/`, per-release records in `releases/<line>/`;
`notes/` and `troubleshooting/` have their own folders. This index lists every
file in those groups.

## Using Spaced Linux

- [HELP.md](user/HELP.md) — help and community routes, and what a bug report needs.
- [UPGRADE.md](user/UPGRADE.md) — updating an installed system, what the update
  checks, and what to do when an update stops.
- [BOOTING.md](user/BOOTING.md) — the live boot chain, how it differs from stock
  Devuan, historical boot failures and their guards.
- [NVIDIA-RECOVERY.md](user/NVIDIA-RECOVERY.md) — the GPU driver manager: install,
  rollback, SSH recovery and the error-code table.
- [agent-desktop.md](user/agent-desktop.md) — install a coding agent on Spaced,
  customize the desktop with it, and the plan-test-undo loop tied to Spaced
  Update restore points (#444, #449).
- [MIRRORS.md](user/MIRRORS.md) — where the Spaced and Devuan mirrors are set,
  how to see them, and how to change them (#451).
- [MIGRATION.md](user/MIGRATION.md) — moving a Devuan/Debian/Ubuntu-derivative
  install to Spaced: the readiness check, the app report, and what changes
  (#417).
- [UPDATE-SHARING.md](user/UPDATE-SHARING.md) — the computer-wide upload limit in
  Spaced Update and Spaced Bazaar.
- [SHARE-YOUR-THEME.md](user/SHARE-YOUR-THEME.md) — save your own theme and send it
  to us (#608).
- [THEME-KEYS.md](user/THEME-KEYS.md) — the keys and window behaviour of each theme,
  tiling in the Hyprland theme included (#680).
- [HIDPI.md](user/HIDPI.md) — HiDPI and 4K scaling (#460): every scaling knob,
  who owns it, and the measured numbers.
- `troubleshooting/` — one guide per reported problem:
  [218-virtualbox-installer.md](troubleshooting/218-virtualbox-installer.md),
  [227-default-uid-gid.md](troubleshooting/227-default-uid-gid.md),
  [desktop-app-integrations.md](troubleshooting/desktop-app-integrations.md),
  [network-servers.md](troubleshooting/network-servers.md).

## Working on Spaced Linux

- [README.md](README.md) — this index.
- [DESIGN.md](dev/DESIGN.md) — current visual design principles for the Spaced
  identity and the OS-inspired themes.
- [SUBSYSTEMS.md](dev/SUBSYSTEMS.md) — maintenance map connecting implementation,
  delivery and validation for each subsystem.
- [ROADMAP.md](dev/ROADMAP.md) — the open findings of the 11.26.1 release audit,
  sorted by area and priority, for later releases.
- [RELEASE-GATE.md](dev/RELEASE-GATE.md) — the release gate: its four lanes, every
  step and what it proves, how to run it and its long versions (100 boots,
  50 update/undo cycles).
- [SOAK-TEST.md](dev/SOAK-TEST.md) — the 20-minute soak of a desktop in use: the
  rig, the load (Brave, Brutal Chess, Samba, Timeshift, real printers and
  shares), the regression checks, the verdict rules, the report, and how it was
  built.
- [VM-BENCHMARKS.md](dev/VM-BENCHMARKS.md) — the cross-OS benchmark probe, ISO matrix,
  comparator and what #424 still leaves unmeasured.
- [MATE-theming.md](dev/MATE-theming.md) — canonical theming guide: component
  ownership, runtime switching, source-to-installed workflow, testing.
- [THEME-POLISH.md](dev/THEME-POLISH.md) — the checklist for a finished theme: window
  frame, buttons that are easy to hit, HiDPI, previews.
- [THEME-COLORS.md](dev/THEME-COLORS.md) — inventory of the color-bearing parts of
  the desktop tree.
- [matepanel.md](dev/matepanel.md) — panel applets, layouts, orientation, panel
  backgrounds and Cairo Dock.
- [COMPIZ.md](dev/COMPIZ.md) — Compiz architecture, runtime behaviour, patches and
  upstream strategy.
- [COMPIZ-PERFORMANCE.md](dev/COMPIZ-PERFORMANCE.md) — where Compiz spends its start-up
  and running time, the metadata fix that halved its start-up work, and what is left.
- [XLIBRE-OPT-IN-TEST-IMAGE.md](dev/XLIBRE-OPT-IN-TEST-IMAGE.md) — the opt-in Xlibre
  test image (#314): its pinned-input guard, the hardware matrix still to fill,
  and the Xorg fallback the #298 ABI guard still protects.
- [APPLICATION-DELIVERY.md](dev/APPLICATION-DELIVERY.md) — Welcome, SpacedBazaar,
  the signed Flatpak catalog, release pins and end-to-end tests.
- [P2P-REPOS.md](dev/P2P-REPOS.md) — design-only threat model and phased plan for
  peer-to-peer transport of the signed bytes above; nothing in it is implemented.
- [VOXA-INTEGRATION.md](dev/VOXA-INTEGRATION.md) — the supported v1 boundary for
  Voxa integration (#238, #283): local versus networked accounts and actions,
  credential and transcript storage, confirmation policy, sysvinit service
  lifecycle, offline behaviour, and the conditions for later integration work.
- [VOXA-GREETER-CONTRACT.md](dev/VOXA-GREETER-CONTRACT.md) — the staged contract the
  11.26.1 review requires before any Spaced Welcome Voxa greeter work (#283):
  milestones M0-M5, offline/online behaviour, microphone consent and retention,
  model and resource ceilings, the no-audio path, privileged and app-install
  actions, cancellation and rollback, sysvinit service lifecycle, the Never list,
  and which repository and release carries each milestone.
- [PDF-VIEWER-CAPABILITY-TEST.md](dev/PDF-VIEWER-CAPABILITY-TEST.md) — the issue #304
  capability/package test for the default PDF application: the reviewed candidate
  table, what each axis accepts as evidence, and the two things still owed.
- [FIXES.md](dev/FIXES.md) — current resolutions of recurring issues across
  releases.
- [SESSION-REGRESSIONS.md](dev/SESSION-REGRESSIONS.md) — session regression
  investigation for #198, #200 and #202.
- [DISPLAY-REGRESSIONS.md](dev/DISPLAY-REGRESSIONS.md) — display and idle regression
  investigation for #189, #201 and #204.
- [releases/1.27/TESTING.md](releases/1.27/TESTING.md) — how 1.27 was tested: the
  gate report, the soak, the long runs and the benchmarks, with every command.
- [RELEASE-CHECKLIST.md](dev/RELEASE-CHECKLIST.md) — the maintainer's numbered
  release pass, from a clean tree to the deployed website.
- [GPU-MANAGER.md](dev/GPU-MANAGER.md) — the Spaced GPU Manager working-tree
  candidate for 11.26.3 (#426), not a published release.
- [479-484-PANEL-TEST.md](dev/479-484-PANEL-TEST.md) — the unreleased panel
  recovery test candidate for #479 and #484.
- [NVIDIA-INSTALLER-README.txt](dev/NVIDIA-INSTALLER-README.txt) and
  [old-mirror-fix.txt](dev/old-mirror-fix.txt) — plain-text maintenance notes.
- [VIDEO-INTRO-SCRIPT.md](dev/VIDEO-INTRO-SCRIPT.md) — script and shot list for the
  introduction video; not shipped documentation.
- [VIDEO-SPACED-VOXA-SCRIPT.md](dev/VIDEO-SPACED-VOXA-SCRIPT.md) — script for the
  Voxa feature video; not shipped documentation.
- `notes/` — working notes and standing decisions, indexed in
  [notes/README.md](notes/README.md).

## Release records

Per-release evidence, newest first. A review records what was tested at the time
and is not amended afterwards.

- [12.26.2 BOOT-BENCHMARK.md](releases/12.26.2/BOOT-BENCHMARK.md) — 12.26.2 cold
  boot to idle desktop, measured (#490).
- [12.26.2 FOOTPRINT.md](releases/12.26.2/FOOTPRINT.md) — 12.26.2 footprint versus
  ErdOS (#487).
- [11.26.3-RELEASE-PLAN.md](releases/11.26.3/11.26.3-RELEASE-PLAN.md) — 11.26.3
  release plan.
- [11.26.1-RELEASE-REVIEW.md](releases/11.26.1/11.26.1-RELEASE-REVIEW.md) — final review of
  11.26.1: the ISO and its checksum, per-issue evidence, test results and what
  was not tested.
- [11.26.1-ISSUE-STATUS.md](releases/11.26.1/11.26.1-ISSUE-STATUS.md) — one section per issue
  11.26.1 delivers: what changed, which file proves it, and where it shipped.
- [11.26.1-PAUSE-HANDOFF.md](releases/11.26.1/11.26.1-PAUSE-HANDOFF.md) — exact state at the
  11.26.1 pause, including the required resume order; historical, superseded by
  the review above.
- [11.26-RELEASE-REVIEW.md](releases/11.26/11.26-RELEASE-REVIEW.md) — 11.26 publication review.
- [10.26.8-RELEASE-REVIEW.md](releases/10.26.8/10.26.8-RELEASE-REVIEW.md) — 10.26.8 review,
  accepted with limited scope.
- [10.26.7-RELEASE-REVIEW.md](releases/10.26.7/10.26.7-RELEASE-REVIEW.md) — 10.26.7 review.
- [10.26.6-POST-RELEASE-AUDIT.md](releases/10.26.6/10.26.6-POST-RELEASE-AUDIT.md) — issue audit
  after the 10.26.6 publication.
- [10.26.6-RELEASE-REVIEW.md](releases/10.26.6/10.26.6-RELEASE-REVIEW.md) — 10.26.6 review.
- [10.26.6-IMAGE-SIZE.md](releases/10.26.6/10.26.6-IMAGE-SIZE.md) — squashfs block size and BCJ
  filter measurements.
- [10.26.6-DISTROWATCH-EMAIL.md](releases/10.26.6/10.26.6-DISTROWATCH-EMAIL.md) — DistroWatch
  announcement draft.
- [10.26.5-ISSUE-STATUS.md](releases/10.26.5/10.26.5-ISSUE-STATUS.md) — 10.26.5 source
  verification record.
- [10.26.4-ISSUE-STATUS.md](releases/10.26.4/10.26.4-ISSUE-STATUS.md) — 10.26.4 issue
  verification.
- [10.26.3-TEST-PLAN.md](releases/10.26.3/10.26.3-TEST-PLAN.md) — Samba sharing and AMD Xorg test
  plan.
- [10.26.3-ISSUE-STATUS.md](releases/10.26.3/10.26.3-ISSUE-STATUS.md) — 10.26.3 issue
  verification.
- [10.26.2-ISSUE-STATUS.md](releases/10.26.2/10.26.2-ISSUE-STATUS.md) — 10.26.2 issue
  verification.
- [10.26.2-ISSUE-PLAN.md](releases/10.26.2/10.26.2-ISSUE-PLAN.md) — 10.26.2 draft issue plan.
- [10.26.1-ISSUE-STATUS.md](releases/10.26.1/10.26.1-ISSUE-STATUS.md) — 10.26.1 issue
  verification.
- [10.26.1-IMAGE-SIZE.md](releases/10.26.1/10.26.1-IMAGE-SIZE.md) — 10.26.1 image size audit.
- [9.26.3-ISSUE-STATUS.md](releases/9.26.3/9.26.3-ISSUE-STATUS.md) — 9.26.3 issue status.
- [9.26.2-ISSUE-STATUS.md](releases/9.26.2/9.26.2-ISSUE-STATUS.md) — 9.26.2 issue status.
- [9.26.1-ISSUE-STATUS.md](releases/9.26.1/9.26.1-ISSUE-STATUS.md) — 9.26.1 issue status.
- [9.26-TESTING.md](releases/9.26/9.26-TESTING.md) — 9.26 release validation.
- [9.26-DESKTOP-AUDIT.md](releases/9.26/9.26-DESKTOP-AUDIT.md) — 9.26 desktop stability
  audit.
- [9.26-ISSUE-STATUS.md](releases/9.26/9.26-ISSUE-STATUS.md) — 9.26 issue status.
- [8.26-TRIAGE.md](releases/8.26/8.26-TRIAGE.md) — 8.26 issue triage.

`releases/11.26.1/` holds that release's GitHub release text
(`RELEASE-NOTES.md`) and its Discussions announcement (`ANNOUNCEMENT.md`);
`releases/10.26.6/` holds that release's announcement and change list, and
`font-comparison/` holds the font comparison artwork.
