# Release steps: the one release command

`make release VERSION=<month.year[.n]>` (`scripts/release.sh`) is the one sanctioned
release entrypoint (issue #450). It runs every step and gate below, in this order,
for any version, so nothing depends on which per-release script someone remembers
to copy. The per-release scripts (`build-rc-*.sh`, `release-gates-*.sh`,
`installed-gates-*.sh`) are now stubs that print `use: make release VERSION=...`.

Version-specific facts — which older releases a version's signed repository must
upgrade from — live in `config/releases.yaml`, never in script copies. The pinned
component artifacts (Welcome, Spaced Monitor, the GitHub remote descriptor) are
pinned once for the whole build in `config/external-artifacts.conf` and verified
by `scripts/release-preflight.sh`; they are not repeated per release.

Two modes:

- `DRY_RUN=1` prints every step and the command each one would run, without
  building anything, so a release can be reviewed before an hour of building.
- `VDI=1` adds the optional try-out VirtualBox disk image step (`vdi`).

Root steps run through the Makefile's `ROOT_RUN` (sudo or pkexec); the driver
never prompts for a password itself.

## What the 11.26.4 release ran

The list below is recorded from `scripts/build-rc-11264.sh`,
`scripts/release-gates-11264.sh`, `scripts/installed-gates-11264.sh` and
`scripts/release-preflight.sh`, before those per-release scripts were stubbed
(issue #450 step 1). The 11.26.4 release ran the same steps as manual script
copies; the command runs them from this one list.

1. **preflight** — `make release-preflight`: `scripts/check.sh` (version
   consistency and the package-set guards), the unit tests, and
   `scripts/release-preflight.sh` (the pinned release inputs: Welcome, Monitor
   and GitHub-remote tags, SHA-256 digests and the GPG fingerprint; an
   `UNRELEASED` value is rejected). The 11.26.4 RC script ran `check.sh` and
   the unit tests directly; the command uses the release-preflight target, the
   prerequisite the Makefile's release entrypoint has always depended on.
2. **clean** — `make clean`: remove the generated build data for this release.
3. **iso** — `make lb-build`: build the packages and the live ISO, then write
   `build/iso/spaced-linux-<version>-amd64.iso` and its `.sha256` (bare file
   name).
4. **iso-smoke-kvm** — boot the ISO headlessly in KVM (BIOS): live SSH and the
   complete MATE desktop (session, panel, Caja, Compiz).
5. **iso-smoke-kvm-efi** — the same boot under UEFI (OVMF).
6. **network-services-gate** — SMB/GVfs sharing and IPP printing across two
   live ISOs (rhY: "make sure windows networking works and networked printers
   are discoverable"). `samba-network-gate` is a compatibility alias for the
   same gate.
7. **vbox-smoke** — boot the ISO in VirtualBox (BIOS and EFI, VBoxSVGA) and
   launch the installer without installing.
8. **vbox-smoke-default** — VirtualBox with VirtualBox's own graphics
   controller; exit 3 means Compiz cannot start on it (#218): recorded, not
   hidden. Any other non-zero exit is a failure.
9. **apt-repo** — rebuild the signed update repository into `./spaced-apt`
   (from `crhy/spaced-apt`), keeping the newest revisions; verifies the release
   package payload, APT trust and the upgrade packages.
10. **published-upgrade-network-gate** — once per `upgrade_from` entry in
    `config/releases.yaml`: download that older release's published ISO,
    upgrade it from the signed candidate repository, and repeat the real
    two-machine SMB/GVfs and IPP test on the upgraded guests.
11. **install-encrypted** — `scripts/vm/qemu/install-encrypted.sh <iso>`: the
    real installer with an encrypted root (#420).
12. **install-reuse-home** — `scripts/vm/qemu/install-reuse-home.sh <iso>`:
    the installer with a reused `/home` (#413).
13. **reboot-loop** — `scripts/vm/qemu/reboot-loop.sh <iso> 5`: five elogind
    reboots (#409).
14. **vdi** (optional, `VDI=1`) — `scripts/vm/build-tryout-vdi.sh <iso>`: the
    download-and-try VirtualBox disk image. The script lives on branch
    `strata/sp-vdi-spaced-tryout-image`; when it is not in the checkout the
    step says so and skips. Its `.sha256` must carry the bare file name (the
    11.26.4 one recorded a local path), which the step rewrites before the
    image ships.
15. **checksums** — `sha256sum -c` on the ISO in `build/iso`: the checksum
    that ships must verify (docs/RELEASE-CHECKLIST.md step 3). For 11.26.4 the
    ISO `.sha256` was written by the build; verifying it was a checklist step.
16. **release-notes** — the release-notes draft: fold the CHANGELOG's
    Unreleased sections into the new version's section and record only the
    evidence actually obtained (docs/RELEASE-CHECKLIST.md steps 6-7). The
    command prints the pointers; writing the notes stays the release editor's
    act, never automated.

The build steps (preflight, clean, iso, checksums) abort the run on failure;
the gates are recorded and the run continues past a failure so one run reports
every gate, and the command exits non-zero if any gate failed.

## The step ids, in run order

`scripts/release.sh` prints exactly these ids, in this order; a dry run lists
every one of them (tests/test_sp450_release.py checks it against this block).

```
preflight
clean
iso
iso-smoke-kvm
iso-smoke-kvm-efi
network-services-gate
vbox-smoke
vbox-smoke-default
apt-repo
published-upgrade-network-gate
install-encrypted
install-reuse-home
reboot-loop
vdi
checksums
release-notes
```