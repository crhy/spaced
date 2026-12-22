# xorg-server: the rebased ABI-fixed source

Spaced rebuilds the X server on Devuan Ceres `2:21.1.26-1devuan1`, the
rebase that carries the upstream DamageRec driver ABI restoration
(xserver merge request 2355, which reverted the 21.1 cherry-pick that broke
the driver ABI). The restoration lives in the source itself, so this
directory ships no local patches: `scripts/iso/build-xorg-server.sh`
unpacks the pinned archives, verifies Devuan's own patch series applies and
that `DamageRec` no longer carries `pListHead`, and builds the result as
`2:21.1.26-1devuan1+spaced12.26` (Spaced issues #298 and #401).

The source descriptor and its archives come from
`https://pkgmaster.devuan.org/merged/pool/DEVUAN/main/x/xorg-server/`; their
SHA-256 hashes are pinned in `sources.sha256`. Build with
`scripts/iso/build-xorg-server.sh`; use `--prepare-only` to verify, unpack
and inspect the source without building.

A former `0001-revert-damage-abi-break.patch` was deleted in 12.26.4: the
rebase made it dead weight, and an unapplied patch in this directory once
misled maintainers into thinking the ABI fix was still local.