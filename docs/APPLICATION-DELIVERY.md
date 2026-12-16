# Application delivery

Spaced Linux uses native Debian packages for desktop integration and Flatpak
repositories for end-user applications. Three independently maintained pieces
meet at the ISO boundary:

- [`crhy/spacedwelcome`](https://github.com/crhy/spacedwelcome) publishes the
  `spaced-welcome` Debian package. It owns the Welcome executable, desktop and
  autostart files, application list, and installation workflow.
- [`crhy/spacedbazaar`](https://github.com/crhy/spacedbazaar) publishes the
  `io.github.crhy.SpacedBazaar` Flatpak and the signed first-party repository.
- this repository pins those release artifacts, installs them into the image,
  and supplies the desktop-wide Flatpak source policy. It does not copy either
  application's source code.

## Runtime topology

OS updates are a separate delivery path: the shipped Spaced Update source is
`overlays/usr/lib/spaced-linux/` in `crhy/spaced`, not the separate
`crhy/spacedupdate` repository. GitHub OS release detection must be paired
with publication to the signed `crhy/spaced-apt` repository. Welcome changes
need a Welcome release; Bazaar/application changes need publication to the
appropriate signed Flatpak origin. Refresh AppStream at both system and user
scope before computing available updates. When an app's version is missing,
compare the installed ref/origin/scope with the actual repository commit;
a GitHub release asset alone does not establish Flatpak availability. See
the [subsystem map](SUBSYSTEMS.md) and [post-release audit](10.26.6-POST-RELEASE-AUDIT.md).
A release-side peer-to-peer pilot can build signed private-torrent metadata for an
ISO, but no P2P client or repository transport is installed. It keeps every signature
and checksum check in this section mandatory: see [P2P repositories](P2P-REPOS.md).

The same split applies to the Welcome installation workflow: a Voxa greeter in
Welcome (#283) is owned by `crhy/spacedwelcome` and is blocked behind
[VOXA-GREETER-CONTRACT.md](VOXA-GREETER-CONTRACT.md), which names the repository
and the release that carries each milestone.

The image registers two signed remotes:

| Name | URL | Purpose |
|---|---|---|
| `flathub` | `https://dl.flathub.org/repo/` | General applications and shared runtimes |
| `spaced-github` | `https://crhy.github.io/spacedbazaar/flatpak-repo/` | Searchable CRHY/Spaced Linux applications |

The canonical first-party descriptor is
`https://crhy.github.io/spacedbazaar/spaced-github.flatpakrepo`. It must carry
the repository's base64-encoded public GPG key. Both its file checksum and the
primary key fingerprint are pinned before an ISO can be prepared.

`spaced-github` is a real Flatpak OSTree repository, not a GitHub API search
adapter. GitHub release assets do not provide a global application catalog,
dependencies, signatures, or update graph. The publishing job imports each
approved CRHY application release into the signed repository and regenerates
its AppStream metadata. SpacedBazaar can then discover these applications with
the same libflatpak search path it uses for Flathub.

The build registers both remotes system-wide. A MATE login helper also adds
them for each user because SpacedBazaar installs optional applications into the
user Flatpak installation. Registration always uses the packaged signed
descriptors; neither path disables GPG verification.

## Boot and first-login order

1. `scripts/iso/stage-external-artifacts.sh` downloads or accepts local
   overrides for Welcome, Monitor, and the `spaced-github` descriptor.
2. Every input is SHA-256 verified. The script also checks the Debian package
   name/version/architecture, descriptor repository URL, and signing-key
   fingerprint.
3. `spaced-welcome` is placed in live-build's local Debian package directory,
   and `spaced-meta` depends on it explicitly.
4. The verified remote descriptor is incorporated into
   `spaced-mate-default-settings`, so APT upgrades retain the source policy.
5. The live-build chroot hook registers both signed system remotes and installs
   no application or runtime into the live filesystem.
6. The standalone Welcome package installs SpacedBazaar and the optional app
   catalog for the user, and only does so after Calamares has completed.

Calamares copies the configured live root, including `/var/lib/flatpak`, into
the target. No systemd unit is involved; the only per-user setup is a normal
MATE XDG autostart helper.

## Release pins and local development

All default coordinates live in `config/external-artifacts.conf`. Release URLs
are derived from one repository, version, tag, and architecture mapping rather
than repeated in Welcome or shell scripts. The accepted mappings are:

- Debian `amd64` to Flatpak `x86_64`;
- Debian `arm64` to Flatpak `aarch64`.

An `UNRELEASED` tag, checksum, or fingerprint is intentional: it makes
`make prepare` stop instead of silently embedding an old release. Before an ISO
release, replace every gate with published values and run `make check` plus a
clean `make prepare`.

Concurrent local development uses explicit artifact paths and their calculated
checksums:

```sh
make prepare \
  SPACED_WELCOME_DEB=/absolute/path/spaced-welcome_0.1.0_all.deb \
  SPACED_WELCOME_SHA256=<sha256> \
  SPACED_GITHUB_REMOTE_FILE=/absolute/path/spaced-github.flatpakrepo \
  SPACED_GITHUB_REMOTE_SHA256=<sha256> \
  SPACED_GITHUB_GPG_FINGERPRINT=<40-hex-fingerprint>
```

The same version, tag, and URL variables may be overridden for a release
candidate. A local path never bypasses checksum, package metadata, or signing
key verification.

## Publishing and update contract

For every CRHY Flatpak release:

1. build and test both supported architectures where the application supports
   them;
2. export the signed ref into the central `spaced-github` repository;
3. regenerate signed summary, static deltas, and AppStream metadata;
4. publish the repository atomically;
5. publish bundles made with `flatpak build-bundle --repo-url` pointing to the
   central repository, so bundle installs retain an update origin;
6. verify search, install, launch, and update from a clean user installation.

Welcome should install first-party applications by app ID from
`spaced-github`, not by resolving a mutable GitHub “latest release” bundle.
Its task-oriented Help & Apps page launches exact `appstream://` locations in
the post-install SpacedBazaar, while Bazaar's curated view surfaces the same
Create, Work, and Play recommendations from Flathub.
SpacedBazaar itself is pinned for ISO reproducibility, then receives subsequent
versions from its configured Flatpak origin. The standalone Welcome package is
updated through the Spaced APT repository and the `spaced-meta` dependency.

## Required release tests

- Run `make check` and validate every YAML, JSON, shell, Python, and desktop
  file.
- Run `make prepare` with released pins; no override or `UNRELEASED` value may
  be necessary.
- In the chroot, verify both system remotes exist and that no application
  Flatpak is embedded.
- Boot the live ISO offline and confirm Welcome offers to install SpacedBazaar.
- Boot online and confirm both user remotes appear after login.
- Search for and install Voxa, Cards With Cats, Brutal Chess, and rhYciv from
  SpacedBazaar and from standalone Welcome.
- Open each Welcome Help & Apps choice and confirm SpacedBazaar navigates to
  the exact suggested application without starting an installation.
- Publish a newer test commit to a staging repository and confirm `flatpak
  update` upgrades an existing app without downloading a GitHub bundle.

## APT repository retention

The signed APT repository (`crhy/spaced-apt`, served at
`https://crhy.github.io/spaced-apt`) is a GitHub Pages site, which is limited
to 1 GB. `scripts/build-apt-repo.sh` only adds package files and regenerates
the signed indexes; it never deletes anything, so every published revision of
every package would otherwise stay in `dists/<suite>/main/binary-amd64/`
(and the Marco sources in `dists/<suite>/main/source/`) forever.

Retention policy: keep the newest 2 revisions of each package/architecture
combination, plus any older revision pinned by an exact `(= X)` dependency of
the newest `spaced-meta` in that suite (installed systems still resolve those
pins). `scripts/prune-apt-repo.sh` implements this with `dpkg
--compare-versions` ordering and a dry run by default:

```sh
bash scripts/prune-apt-repo.sh <repo-dir>                  # dry run
bash scripts/prune-apt-repo.sh --keep 2 --apply <repo-dir> # delete
```

`make apt-repo` runs the pruner with `--apply` (overridable through
`SPACED_APT_KEEP`, default 2) *before* `scripts/build-apt-repo.sh`, so the
regenerated, signed index never lists deleted files. The pruner itself never
regenerates or signs indexes and refuses to run on a dirty git checkout, on a
repository without `dists/`, or on a suite without `spaced-meta`.

Deleting files from the working tree does not shrink the `crhy/spaced-apt`
clone: git history still holds every deleted revision. The one-time history
reset below reclaims that space. It has been documented but NOT performed;
do not run it as part of a normal release.

One-time history reset for `crhy/spaced-apt` (manual, out of band):

1. Back up the repository (a full clone or bundle kept offline).
2. From a clean, current checkout, create an orphan branch with the current
   tree: `git checkout --orphan fresh-main`, `git add -A`,
   `git commit -m "..."`.
3. Force-push it over `main`: `git push --force origin fresh-main:main`.
4. Verify Pages serves the site and `apt-get update` accepts the signed
   index before deleting the backup.

Clients are unaffected because APT only reads the current signed index
(`InRelease`/`Packages`); no client depends on repository git history.
