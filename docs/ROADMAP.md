# Roadmap: improvements for later releases

This is the open half of the Spaced Linux 11.26.1 release audit of 2026-11-13: twelve audits produced 171 findings, 98 of them were fixed on the 11.26.1 branch, 3 are standing decisions by rhY, and the remaining 70 are collected here.
Priority `High` is an audit BLOCKER, or a MAJOR that affects safety, data or security; `Medium` is any other MAJOR; `Low` is a MINOR.
Rows are sorted High first inside each section, and every row names the file it is about.
The id in the first column (for example `a07-01`) is the row in the 11.26.1 audit report; two ids on one row mean two audits found the same problem.
An issue number is added to a row when the item is filed on GitHub, so the row and the issue stay linked.
Two findings are deliberately not listed as problems: the live image keeps root login over SSH with a documented password, and Samba file sharing listens from first boot.

## Security

| Priority | What | Why it matters | Where | Suggested change |
|---|---|---|---|---|
| High | `a07-01` - the live image and every ISO carry one set of SSH host keys. | openssh-server's keys are generated in the build chroot and never removed, so all live sessions of this ISO present the same keys and can be spoofed; installed systems already delete the inherited keys in 11.26.1, so only the live image is left. | `scripts/iso/99-cleanup.chroot:15`, `config/packages.yaml:178` | Delete `/etc/ssh/ssh_host_*` in the image cleanup hook and regenerate keys on the installed target with `ssh-keygen -A`, keeping the live smoke test working. |
| Low | `a08-12` - the repository signing key is taken from the first fingerprint in the shipped keyring. | During a key rotation the published index can be signed with a different key than the one clients hold, and the failure only appears on the client. | `scripts/build-apt-repo.sh:29`, `scripts/publish-apt-package.sh:26-28` | Require exactly one fingerprint record, or check the signing key against every published key before signing. |
| Low | `a02-8` - the `XDG_RUNTIME_DIR` fallback uses the predictable path `/tmp/runtime-<uid>` and never checks who owns it. | Another local user can pre-create or symlink that directory and then receive the session's PulseAudio, dconf and D-Bus files. | `overlays/etc/profile.d/spaced-xdg-runtime.sh:5` | Drop the fallback because libpam-elogind already provides `/run/user/<uid>`, or check ownership and create it with `install -d -m 700`, and cover the graphical session through `overlays/etc/X11/Xsession.d/`. |

## Installer and first boot

| Priority | What | Why it matters | Where | Suggested change |
|---|---|---|---|---|
| Low | `A06-4` - a leftover `/etc/fstab.orig.calamares` is never restored after the launcher is killed by an untrappable signal. | The live session then runs the rest of its life with no `/etc/fstab`, and the next launch refuses to put it back. | `overlays/usr/local/bin/install-spaced-linux:46` | Restore any pre-existing `/etc/fstab.orig.calamares` at the top of the script, before the rename. |
| Low | `A06-5` - the live installer launcher reports an early exit only on stderr. | The desktop launcher has no terminal, so a user who clicks Install and is refused sees nothing at all, which is the "click does nothing" report in issue #218. | `overlays/usr/local/bin/install-spaced-linux:6`, `overlays/etc/skel/Desktop/install-spaced-linux.desktop:9` | Show each early-exit message in a `zenity --error` dialog with an `xmessage` fallback, leaving the success path unchanged. |

## Updates and packages

| Priority | What | Why it matters | Where | Suggested change |
|---|---|---|---|---|

## Tests and release gate

| Priority | What | Why it matters | Where | Suggested change |
|---|---|---|---|---|
| Medium | `#424` - the cross-OS benchmark matrix measures Spaced only. | [#424](https://github.com/crhy/spaced/issues/424) asks for KVM benchmarks against the 5-10 most popular OSes; the probe, runner and comparator now exist (`scripts/vm/bench/guest-probe.sh`, `run-bench.sh`, `compare.py`), but no other operating system's ISO is on the build machine and its network cannot fetch one, so every metric still has data for exactly one OS and `compare.py` refuses to rank any of them. | `scripts/vm/bench/matrix.conf`, `scripts/vm/bench/run-bench.sh`, `docs/VM-BENCHMARKS.md` | Fetch and verify each distro ISO by hand, add one `<label> <iso-path>` line per distro to `matrix.conf`, run `run-bench.sh` in the background and `compare.py` over the rows that land, then start the "adjust until 1st place" loop. See [docs/VM-BENCHMARKS.md](VM-BENCHMARKS.md). |
| Medium | `a10-04` - scripts that run as root or at every login and boot have no test at all. | A regression in the flatpak remote registration, the live session autostart, the LightDM greeter and session setup scripts, the first-boot snapshot or the installer time hooks is only found by booting an ISO. | `overlays/etc/xdg/autostart/spaced-enable-flatpak-remotes.desktop:5`, `overlays/etc/lightdm/lightdm.conf:5-6` | Add fake-environment unittests in the style of `tests/test_flatpak_theme_migration.py` (stub `flatpak`, `pkill`, `pgrep`), starting with the two autostart scripts. |
| Low | `a10-08` - no shellcheck anywhere in the gate. | Shipped bash is only syntax-checked, so quoting, unset-variable and unused-variable bugs ship silently. | `scripts/check.sh:1801` | Add a filtered shellcheck step after triaging the current diagnostics and turning the accepted ones into disable comments. |
| Low | `a10-09` - the website part of the gate is three string matches. | No link, anchor or asset existence check, so a page can ship with broken images and dead in-page anchors; this is how the missing solar-system image reached the site. | `scripts/check.sh:151` | Add a link, anchor and asset walk to `scripts/check.sh` or a `scripts/tests/test-website-links.sh` wired into `make check`. |
| Low | `a10-13` - two GTK prompt tests sleep a fixed 2 seconds before injecting input. | They cost 4.2 seconds of suite time and fail on a loaded machine, where the window may not be mapped when the key or click fires. | `tests/test_reboot_after_install.py:59` | Wait for the real window with `xdotool search --sync` (or poll for the active window) before sending the key or click. |
| Low | `a10-16` - the GPU driver manager entry point has no coverage. | Nothing refers to `spaced-gpu-driver-manager`, so a typo in its path or a lost executable bit ships and the menu item fails silently. | `overlays/usr/local/bin/spaced-gpu-driver-manager:2` | Add a small unittest or gate assertion that the shim is executable, that its `exec` target exists, and that the `.desktop` `Exec=` names an executable in `overlays`. |
| Low | `a10-17` - four test files only assert that source text contains a substring. | They pass when the logic is wrong and break on harmless reformatting; the worst case is the polkit rule test, which never checks that a non-live user is denied. | `tests/test_polkit_rules.py:47`, `tests/test_display_policy.py:219`, `tests/test_xkill_cursor.py:49`, `tests/test_calamares_home_reuse.py:112` | Convert them to execution: evaluate the polkit rule in a JavaScript stub harness, run the watch mode against a fake `gsettings monitor`, build the cursor and compare the output, and parse `etc/calamares/settings.conf` as YAML. |

## Documentation

| Priority | What | Why it matters | Where | Suggested change |
|---|---|---|---|---|
| Low | `a11 row 28` - user documentation, developer guides and per-release records sit in one flat `docs/` folder. | Twenty-four dated files sit beside the current guides, so the current release's status is hard to find and newcomers cannot tell what is still authoritative. | `docs/` (24 dated files) | Propose `docs/user/`, `docs/dev/` and `docs/releases/<line>/`, extending the existing `docs/releases/10.26.6/`, and move nothing before a release. |
| Low | `a11 row 29` - no Spaced package ships a copyright file. | An installed system has no copy of the licence the README states covers this code, so the licence exists only in the source repository. | `packages/spaced-meta/DEBIAN/control` | Add `packages/*/DEBIAN/copyright` with the rhY License 1.0 and the GPL-3.0-or-later fallback, leaving upstream artwork unchanged. |

## Website

| Priority | What | Why it matters | Where | Suggested change |
|---|---|---|---|---|
| Low | `W07` - no Content-Security-Policy is set for any path. | An injected or third-party script in a published page would run with the site's full origin rights, and the site currently has no inline script, no `style=` attribute and no third-party host, so a strict policy costs nothing. | `website/_headers:1-5` | Add a `Content-Security-Policy` line under `/*` with `default-src 'self'`, `img-src 'self' data:`, `style-src 'self'`, `script-src 'self'`, `frame-ancestors 'none'`, `base-uri 'self'` and `form-action 'self'`. |

## How to use this list

File a GitHub issue for one item before working on it, and put the issue number in the row so the
row and the issue stay linked. Fixes go on a branch, are proven by `make check` and a test that
fails without the change, and ship in the next release rather than as separate pull requests: see
[docs/notes/spaced-no-prs-batch-into-release.md](notes/spaced-no-prs-batch-into-release.md).
Findings already fixed for 11.26.1 are not repeated here; the release notes and `docs/FIXES.md`
record them.
