# The release gate

`scripts/release-gate.sh` is the one list of release tests. `make release
VERSION=<v>` runs `scripts/check.sh`, builds the ISO and the APT candidate from
the current commit, and then runs this gate. Publishing reads its report:
`build/release-gate/<version>/report.md` must name the exact commit, the ISO's
SHA-256 and say `verdict: PASS` (`scripts/release-gate-check-report.sh`
enforces it), so any commit after the gate starts means a new build and a new
gate.

## How to run it

```
SPACED_SUDO_PW=... make release VERSION=1.27          # build + gate, the normal way
KEEP_GOING=1 bash scripts/release-gate.sh               # the gate alone, on an ISO built from HEAD
DRY_RUN=1 bash scripts/release-gate.sh                  # list the steps
SPACED_GATE_LANES=0 bash scripts/release-gate.sh        # one step at a time (stops at the first failure)
```

The sudo password is read from the environment by an askpass helper that
`scripts/release.sh` creates for the run; it is never written to a file. The
working tree must be clean, and both `build/iso/<iso>.commit` and
`build/apt-repo.commit` must name HEAD.

## The lanes

Since 1.27 the steps run in four lanes side by side; each lane runs its own
steps in order and keeps going after a failure, so one run reports everything.
The gate takes about as long as its longest lane instead of the sum of all
steps (the last one-at-a-time gate, on the 1.27 candidate, took 2 h 50 min).

**Not yet safe for a release: 1.27 was gated one step at a time.** The first
lanes run on the 1.27 release commit failed for reasons that were the rig's,
not the system's: two pairs of VM scripts share an SSH port (2236:
`network-services-gate` and `multiuser-gate`; 2232: `published-upgrade-network-gate`,
`install-encrypted` and `install-reuse-home`, which all read
`SPACED_VM_SSH_PORT`), and four lanes of VMs on one 8-core host starved the
installs (Calamares' `dbus-uuidgen` 10-second limit, AccountsService's
`DeleteUser`). Until every script has its own port and the lanes are cut to
two, `make release` runs one step at a time (`SPACED_GATE_LANES=0`, about
2 h 35 min for 1.27). Running the gate script by itself still starts the lanes.

**host:** no VM.

| Step | What it proves |
|---|---|
| `check.sh (run 1)`, `(run 2)` | the whole source and unit test suite, ShellCheck, desktop-file validation, package and patch guards; twice, so a flaky test fails the release |
| `printing-gate` | every printing case (driverless, USB, test page, queue notifications), none skipped (`REQUIRE_ALL=1`) |
| `screen-fit-gate` | every GUI app fits a 1366x768 screen |
| `panel-logins` | 40 logins with the candidate Compiz and mate-panel on private displays, six applets each, none broken (#601) |

**live:** the live ISO.

| Step | What it proves |
|---|---|
| `iso-smoke-kvm`, `iso-smoke-kvm-efi` | BIOS and UEFI boot to the full desktop |
| `live-checks` | the live desktop as its user sees it: home ownership, Flatpak as the user (#496) |
| `network-services-gate` | two live machines share files over Samba and a printer |
| `published-upgrade-network-gate` | an install of the previous published release upgrades to the candidate through the signed APT repository |
| `reboot-loop` | five reboots from the MATE shutdown dialog, no elogind segfault (#409) |
| `idle-duplicates-gate` | no singleton background process runs twice (#424) |

**installed:** the real Calamares installer.

| Step | What it proves |
|---|---|
| `install-encrypted` | an encrypted install reaches the login |
| `install-reuse-home` | a reinstall keeps `/home` |
| `undo-update-gate` | two update/undo cycles through Spaced Update and Timeshift restore the packages, the probe and every home file exactly, then an interrupted update is undone too (`SPACED_UNDO_CYCLES=2`; #449, #660) |
| `boot-fallback-gate` | a failed kernel falls back to the last good one (#449) |

**people:**

| Step | What it proves |
|---|---|
| `multiuser-gate` | 19 checks: the Users app without password restrictions (#669), a standard and an administrator account, their rights and homes, logins, default theme and pinned apps, shared apps (#670), passwordless installs for admins only, switching users, deleting a user |
| `boot-streak (3 boots)` | three consecutive boots of that installed disk, each with a clean previous shutdown, the same kernel, the panel, X, a terminal, sound and network (#659) |
| `soak-gate (20 min, desktop in use)` | the soak test, see [SOAK-TEST.md](SOAK-TEST.md) |

## The longer runs behind the gate's short ones

The gate runs short versions; the same scripts run the long versions for a
release record:

```
bash scripts/vm/qemu/installed-boot-streak.sh DISK 100            # #659: 100 boots in a row
SPACED_STREAK_BREAK_AT=2 bash scripts/vm/qemu/installed-boot-streak.sh DISK 3   # proves a bad boot fails it
SPACED_UNDO_CYCLES=50 bash scripts/vm/qemu/undo-update-gate.sh ISO              # #660: 50 update/undo cycles
SPACED_REBOOT_TRIGGER=desktop bash scripts/vm/qemu/reboot-loop.sh ISO 100       # live reboots from the menu
```

`DISK` is any installed Spaced disk, for example the one the multi-user gate
leaves at `build/vm-tests/multiuser/<iso-name>/disk.qcow2`; the boot streak
boots an overlay of it and never writes it.

## Host notes

- The VM disks live under `build/vm-tests` (a symlink to a disk with room on
  the release machine); the soak needs 20 GB free (`SOAK_WORK_DIR`).
- On a machine that also runs other large programs, give the gate room: on
  2026-12-30 earlyoom killed two gate VMs when other test VMs ran beside it. Test
  VMs started by hand can be put first in line for the OOM killer with
  `choom -n 900 -- <command>`.
