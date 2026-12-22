# Panel recovery test candidate: #479 and #484

This is an **unreleased test candidate**, based on `strata/s1227c-spaced-revision-12262-2`.
Delivery after acceptance: `spaced-mate-default-settings` through APT. No OS
version bump is needed for these panel fixes. A subsequent 12.26.3 ISO can
include the same changes for new installations. Do not publish either before
rhY tests the candidate.

## What changed

- Save the complete applet dconf subtree, including nested preferences, before
  removing its ID. Restore settings before re-adding the ID. Keep the journal
  when restoration fails; retry at the next login or theme arrangement.
- Share this recovery and the theme switcher's lock between the login repair
  and theme arrangement. Reuse the parent's lock when invoked by a theme switch.
  Failed reads, saves or lock acquisition do not initiate an unsafe reload.
- Check applet processes belonging to the current user and desktop session.
  Capture both missing Wnck instances before restarting their shared factory.
- Keep Window List and Show Desktop in Hyprland. Migrate old saved applet
  stashes at login or the next theme change, retaining backups on failure.
  Intentionally removed applets without a stash are not added to custom panels.

The previous ID-only journal could re-add an ID after MATE had deleted all its
settings, then discard the only recovery marker. It also lost nested preferences
when rewriting settings. The new journal contains the settings themselves.

**#484 remains an acceptance check:** its reporter has not identified the theme
or supplied the failing session's state. Keeping the task list fixes a concrete
Hyprland failure path, but does not establish that this was the reported cause.
Process existence also cannot prove every instance in a running factory is
healthy, and the login helper does not monitor later runtime failures.

## Development validation

An isolated Xvfb/DBus MATE session with Marco and Caja passed these checks:

- Window List and Show Desktop remained embedded through four theme arrangements
  (`hyprland`, `win7`, `hyprland`, `linux`).
- After killing only that session's Brisk process, the repair helper restored
  the embedded menu.
- After killing that session's shared Wnck process, both applet instances returned.
- Clicking Caja's Window List button restored its minimized window.

Regression tests cover full settings recovery, nested preferences, actual
subprocess SIGTERM/SIGKILL interruptions, failed journal and settings writes,
old stashes, concurrent list edits, other desktop sessions and inherited locks.
These checks do not replace the hardware reboot and upgraded-profile acceptance
below. The local bundle's four files were checked against the candidate source.

## Install just the panel candidate on the test machine

These four files are a local test overlay, not an APT publication. The bundle is
at `build/panel-test/spaced-479-484-panel-test.tar.gz` in this worktree. This
installs only the panel fixes; the other release-candidate fixes remain separate.
Run the following as your normal desktop user in a terminal, with this worktree
available at the path below. Keep the printed backup directory for rollback.

```bash
cd /media/rhy/data/spaced-panel-fixes-wt
sha256sum -c build/panel-test/SHA256SUMS
backup="$HOME/spaced-panel-backup-$(date +%Y%m%d-%H%M%S)"
mkdir -p "$backup/root"
dconf dump /org/mate/panel/ > "$backup/panel.dconf"
cp -a "$HOME/.config/spaced/panel-stash" "$backup/panel-stash" 2>/dev/null || true
while IFS= read -r path; do
    if sudo test -e "/$path"; then
        sudo cp -a --parents "/$path" "$backup/root/" || break
    else
        printf '%s\n' "$path" >> "$backup/previously-absent"
    fi
done < build/panel-test/FILES
printf 'Backup: %s\n' "$backup"
```

Only after the backup commands complete without errors:

```bash
sudo tar --no-same-owner -xzf build/panel-test/spaced-479-484-panel-test.tar.gz -C /
/usr/local/bin/spaced-panel-applet-repair
```

Then log out and back in, and reboot for the boot-specific checks. No files have
been installed in your running desktop by the development/testing work itself.

## Acceptance checks

1. Reboot at least three times in the theme where the problem occurred. Brisk,
   volume, notification area, clock, Window List and Show Desktop should appear
   without switching themes. Confirm your launchers and panel placement survive.
2. Open Caja and a second application. Minimize each, then restore each by its
   **panel button**. Repeat with multiple Caja windows and after a reboot.
3. Switch to Hyprland and back to your normal theme. Repeat minimize/restore.
   Window List and Show Desktop must remain available even if Cairo-Dock is
   absent. Confirm the clock returns to its previous placement.
4. On an upgraded profile with an old `panel-stash/window-list.ini`, confirm
   Window List returns once. Customized panels without such a stash should
   not acquire applets you deliberately removed.
5. If anything is missing, save the active theme, these outputs and whether
   Alt+Tab can restore the minimized window before changing themes:

   ```bash
   gsettings get org.mate.panel object-id-list
   dconf dump /org/mate/panel/
   pgrep -a -u "$(id -u)" -f 'brisk-menu|wnck-applet|mate-panel|cairo-dock'
   ls -l "${XDG_STATE_HOME:-$HOME/.local/state}/spaced-panel-applet-repair/pending"
   ```

A corrupt old ID-only journal whose settings were already deleted cannot
reconstruct those settings. The helper retains that evidence and logs an error;
do not delete it before diagnosis.

## Rollback

Use the backup directory printed above. Close applications first: restoring the
panel dconf snapshot also restores its earlier layout and applet preferences.

```bash
backup="$HOME/spaced-panel-backup-REPLACE-WITH-TIMESTAMP"
sudo cp -a "$backup/root/." /
if [ -f "$backup/previously-absent" ]; then
    while IFS= read -r path; do sudo rm -f -- "/$path"; done < "$backup/previously-absent"
fi
dconf load /org/mate/panel/ < "$backup/panel.dconf"
if [ -d "$backup/panel-stash" ]; then
    mkdir -p "$HOME/.config/spaced"
    cp -a "$backup/panel-stash" "$HOME/.config/spaced/"
fi
```

Log out and back in after rollback. Keep any recovery journal if diagnosis is
needed. A later normal settings-package upgrade replaces this test overlay.
