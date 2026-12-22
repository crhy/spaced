# Spaced Linux — Project Instructions

## Purpose

Spaced Linux: a Devuan Ceres-based distribution with a MATE desktop, Flatpak-primary application model, and the Spaced Linux Dark theme with a 30 px bottom panel.

## Key Architecture

- **Base**: Devuan Excalibur → dist-upgrade to Ceres (rolling, sysvinit)
- **Desktop**: MATE + Compiz
- **Apps**: Flatpak/Flathub for user applications, native debs for system tools
- **Build**: KVM VM for development, live-build or manual rootfs for ISO
- **Installer**: Calamares

## Desktop Layout

Single panel, 30 px at the bottom by default. Mac OS X and Android move it to
the top and also enable the cairo-dock at the bottom; Ubuntu uses a 72 px panel
at the left. Default arrangement:
```
[Brisk Menu] [Window List] ........ [Notification Area] [Volume] [Clock] [Show Desktop]
```
The panel applet set is identical for every theme (see `docs/dev/matepanel.md`).
A new or changed theme follows the checklist in `docs/dev/THEME-POLISH.md`.

## Release versioning

A release line is named for the calendar **month and two-digit year** it opens
in. `9.26` is September 2026, `8.26` is August 2026. The number before the dot
is a month, never a major version, so it never exceeds 12 and wraps: the
release after `12.26` is `1.27`, not `13.26`. A line keeps its name if it slips
a day past its month — `7.26.5` was published on 1 August 2026.

Two components sit below the line name:

- A **patch release** adds a third component, as in `9.26.1`. This is a new OS
  version. `VERSION`, `config/iso.yaml`, `overlays/etc/os-release`,
  `overlays/etc/lsb-release`, the Calamares branding, the GRUB entries and the
  live-build ISO name must all agree, and `scripts/check.sh` enforces that.
  `VERSION_CODENAME` is the version with the dots removed, so `9.26.1` becomes
  `9261`.
- A **Debian package revision** adds `-N`, as in `9.26.1-3`. It delivers fixes
  to installed systems through the APT repository without changing the OS
  version, because `packages/spaced-meta/DEBIAN/postinst` strips the revision
  before writing `/etc/os-release`. Use it for a fix that does not warrant a
  new ISO. `scripts/build-apt-repo.sh` refuses to republish different bytes
  under a version that is already published, so any content change needs a new
  revision.

## User Preferences

- Keep it lean, fast-booting, and responsive
- No systemd — sysvinit only
- Implement only what's asked; no feature creep
- Prefer bash scripts over inline code
- Progressive disclosure — reference files only when needed

## Maintenance rules learned from releases

- Never edit a published release's `CHANGELOG.md` entry or its issue-status
  evidence. Record later fixes under a new revision section (for example
  `9.26.2-2`), and say where a change is delivered (APT package revision,
  Welcome release, or Bazaar Flatpak).
- `crhy/spacedwelcome` and `crhy/spacedbazaar` are separate repositories, and
  this repository holds no copy of their source. Commit, PR and release there;
  see `docs/dev/FIXES.md`.
- Publishing a patch release or package revision includes `make
  apt-repo-publish` to `crhy/spaced-apt`. Spaced Update offers any newer GitHub
  release tag, so a tag without APT packages makes every system loop on the
  upgrade (issue #209).
- A component released from its own repository is pinned in
  `config/external-artifacts.conf` and staged by
  `scripts/iso/stage-external-artifacts.sh`; a GitHub release tag with no
  archive entry leaves `apt install <component>` unresolvable. To publish one
  already-built package without a full `make apt-repo` build, use
  `scripts/publish-apt-package.sh`, which regenerates and re-signs the metadata
  with the pinned key and refuses to replace published bytes.
- Spaced Update ships from `overlays/usr/lib/spaced-linux/` in this repository
  (`spaced-update.py`, `spaced-update-helper`, `spaced-update-refresh`), with
  its tests under `tests/`. The separate `crhy/spacedupdate` tree is not what
  the distribution installs; work done only there does not ship (issue #277).
- Close an issue only after its fix is merged to `main` (and released, for
  component repositories), not when a branch is pushed.
- Release work runs the one gate: `scripts/release-gate.sh` (check.sh x3,
  printing-gate, screen-fit-gate, the full soak-gate, a fresh install from the
  built ISO to the desktop login, an upgrade from the previous published
  release in a VM, and the live-USB boot smoke). It refuses to start on a dirty
  working tree, because its report names one commit and must describe exactly
  that commit, and the previous release is the newest `v*` tag other than
  `v$VERSION`, never the candidate itself. It writes
  `build/release-gate/<version>/report.md`, and publication (`make
  apt-repo-publish`, `scripts/publish-apt-package.sh`) refuses to publish
  unless that report exists for the exact version and commit and says PASS.
  Never publish straight after a short run.
- Close issues only through `scripts/close-issues.sh <issue>...`: it closes an
  issue only when a merged commit on `main` references it and its acceptance
  check passes now, and the check comes only from `config/issue-acceptance.txt`
  read from the merged tree (`<issue>|<command>` per line, `#` comments), never
  from an issue comment or the uncommitted working copy. An issue with no entry
  stays open; "shipped, awaiting confirmation" is commented only when a merged
  commit exists and the newest comment does not already say it. Never `gh issue
  close` directly.
- Any background process started from a script that holds a `flock` must close
  the lock descriptor (`7>&-`), or it keeps the lock for its lifetime.
- Recurring root causes and their resolutions are recorded in `docs/dev/FIXES.md`.
- Unit tests run with `python3 -m unittest discover -s tests` (pytest is not
  installed).

## Commands

- Test config: `python3 -c "import glob, yaml; [yaml.safe_load(open(path)) for path in glob.glob('config/*.yaml')]"`
- Script syntax: `find scripts -name '*.sh' -exec bash -n {} +`
