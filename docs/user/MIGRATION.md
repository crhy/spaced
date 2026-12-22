# Migrating from Devuan, Debian, Ubuntu or a derivative (issue #417)

Spaced Linux is a Devuan Ceres-based sysvinit distribution. This guide covers
moving an existing install to Spaced while keeping your home directory, and the
two read-only tools that tell you what the move would change before you commit
to it. Neither tool installs, queues or changes anything; both always exit 0.

## Check readiness before migrating

Run `spaced-migration-check` on the old system, before migrating:

```bash
spaced-migration-check
```

It reads `/etc/os-release`, the init system, the apt sources under
`/etc/apt/`, and `/var/lib/dpkg/status`, and reports:

- the distro, its version, the init system, the package manager and the desktop;
- the apt source files found, and for each repository what happens to it. The old
  distribution's own repositories (Debian, Ubuntu, Mint, MX Linux and so on) are
  marked `WILL BE DISABLED`: the migration disables them in their files and uses
  Devuan Ceres (sysvinit) mirrors instead. Third-party repositories are marked
  `kept`. The signed Spaced repository is added. Run `apt update` first, so the
  check can read who publishes each repository;
- the installed packages Spaced would act on: what it adds (`spaced-meta` and
  the MATE/lightdm/compiz/flatpak stack), what it removes (`systemd*` is pinned
  to -1 and removed; `systemd-standalone-sysusers` and
  `systemd-standalone-tmpfiles` are the kept exceptions).

The verdict is one of:

- **migratable** — an apt system on sysvinit (Devuan, Debian, Ubuntu, Mint and
  derivatives). The sources move to Devuan Ceres plus the Spaced repository, the
  Spaced stack is installed, and systemd packages are removed.
- **not-migratable-in-place** — a systemd host. Spaced is sysvinit-only and
  never converts a running systemd system in place. The path is a fresh Spaced
  install that reuses your data partition as /home: in Calamares choose
  "Replace a partition", then "Reuse <partition> as home partition". The systemd
  system itself is left untouched.
- **already-spaced** — nothing to migrate.
- **not-supported** — not a Devuan/Debian/Ubuntu derivative, or not an
  apt/dpkg system.

`--root PATH` and `--os-release PATH` point the check at another tree; they are
for testing, not for migrating.

## Find out which applications will not come back

The migration keeps your home, so the applications in it are yours to keep or
replace. On the old system, record what its menu offered:

```bash
spaced-migration-report --snapshot
```

That writes `$HOME/.local/share/spaced-linux/migration-inventory.txt`, which
survives the reused-home install. On Spaced, run `spaced-migration-report` and
it compares the inventory with the current menu and the Spaced application set,
printing one line per lost application: why it is missing (`Spaced does not ship
it`, `Spaced ships it as <pkg> but it is not installed`, or `only in Flathub`)
and the exact command to get it back (`sudo apt install …` or
`flatpak install --user flathub …`). `--quiet` prints only the count.

## What is still undecided

The Bazaar install queue (its format and when it runs — the issue suggests the
first Welcome run), the uninstall list and the reverse migration to plain
Devuan, where the migration assistant is published, and wiring a migration step
into `install-spaced-linux` are open decisions on issue #417. Only the two
read-only tools above ship so far.

See [UPGRADE.md](UPGRADE.md) for updating an installed Spaced system, and
[MIRRORS.md](MIRRORS.md) for the Spaced mirror.