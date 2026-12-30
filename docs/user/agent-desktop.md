# Agentic desktop: install an agent, customize with it, plan/test/undo

Spaced ships Voxa, the voice assistant ([integration boundary](../dev/VOXA-INTEGRATION.md),
[greeter contract](../dev/VOXA-GREETER-CONTRACT.md)); it does not yet ship a root-level AI
agent. Issue [#444](https://github.com/crhy/spaced/issues/444) records the reviewed
direction for one, and this page is about what you can do today: run a third-party
coding agent as your own user, have it customize the desktop, and keep every change
reversible with Spaced Update restore points ([#449](https://github.com/crhy/spaced/issues/449)).

The steps follow the ErdOS guide's "Working with coding agents" pattern, adapted to
Spaced. Every command is marked **tested** (run on a Spaced Linux 12.26.2 install,
read-only or on its error path) or **untested** in [Verification](#verification).

## Before you install

- Spaced's signed APT repository (crhy.github.io/spaced-apt) and its signed Flatpak
  catalog (SpacedBazaar) do not package a coding agent yet. You install one with the
  vendor's own installer, which is separate from Spaced's APT repository.
- The agent runs as you, with your account's permissions. Nothing runs as root on the
  agent's behalf; system tools still ask for your password.
- A hosted agent service receives your prompts, file contents and command output.
  Keep passwords, keys and private documents out of the project folder.
- Installing the program does not include a subscription; check the vendor's pricing
  before sign-in.
- In a live USB session, changes do not survive the reboot. Install to a disk first,
  or expect to redo the work.

## Install a coding agent

1. Open **MATE Terminal** from the Accessories menu. Keep it open; you will run the
   verification steps in it.
2. Download the installer as a file so you can read it before running it. The ErdOS
   guide lists the current vendor addresses; check the vendor's site for changes:

   ```sh
   mkdir -m 700 ~/agent-setup && cd ~/agent-setup
   curl -fsSL https://opencode.ai/v2/install -o opencode-install.sh
   ```

   Stop if the download fails, shows a web page, or comes from an unexpected address.
3. Read the script in a text editor, then run it as yourself, without sudo:

   ```sh
   bash opencode-install.sh
   ```

   Claude Code installs the same way from `https://claude.ai/install.sh` (untested).
4. Verify the program starts:

   ```sh
   opencode --version
   ```

   If the command is missing, try the install directory the vendor names
   (`~/.opencode/bin/opencode --version`, or `~/.local/bin/claude --version`).
5. Start it in an empty project folder and send one test request, typed inside the
   agent, not the shell:

   > Show me the current working directory and explain what is in it. Stay in this
   > directory. Do not change any files or install anything.

   A version number confirms the program starts. A reply to the test request confirms
   the service is reachable. Sign-in happens on first run, in a browser.

### Open the agent from the desktop menu

The agent is a command-line program, so a menu entry is a launcher that opens a
terminal running it. A `.desktop` file in `~/.local/share/applications/` is picked up
by Main Menu (mozo), Spaced's menu editor; removing that file is the whole undo.
(untested — the menu-refresh step depends on your session.)

## Customize the desktop with an agent

Spaced has one customization surface that is reversible with a single command: the
16 Spaced themes. `spaced-switch-theme <theme-id>` applies a whole desktop — GTK and
icon theme, wallpaper, panel layout and color, terminal palette — in one settled
step; the default for new installs is Spaced Clear. **tested** (usage and error paths;
theme ids read from `/usr/share/spaced-themes/themes.json`):

```sh
spaced-switch-theme win11-dark
```

Switch back with:

```sh
spaced-switch-theme spaced-clear
```

The same choice is available without the command line: Appearance Preferences writes
the theme key, and the desktop's theme watcher runs `spaced-switch-theme` for you
(see [MATE-theming.md](../dev/MATE-theming.md)).

Give the agent a bounded, reversible brief and keep the undo command for yourself:

> Switch this desktop to the Spaced Win11 Dark theme by running
> `spaced-switch-theme win11-dark`. Do not change any file under /etc. Tell me the
> exact command to switch back before you run anything.

Menu changes are equally reversible when they stay in your account: an agent can add
a launcher by writing a `.desktop` file in `~/.local/share/applications/`, and
undoing it is deleting that file. **Main Menu** (mozo) edits which applications the
menu shows graphically (untested for agent-driven edits).

Anything the agent wants to put under `/etc`, or install as a package, belongs in an
approved plan first — see below.

## Plan, test and undo

Spaced Update takes a Timeshift restore point before every upgrade
("Spaced update: <date>, <n> packages"), keeps the newest 3 update restore points
plus the "Fresh install" point taken at first boot, and never touches home folders
(**tested**: in `spaced-update-helper` and `tests/test_update_restore_point.py`). If
a snapshot fails, Spaced Update asks and you may choose "Update without a restore
point". Installs are ext4, so these are rsync-mode snapshots: you can restore from a
running Spaced or a live session, but you **cannot boot into a snapshot**. There is
no "Undo last update" button yet — that is planned for 1.26 under #449. If an update
leaves the machine unbootable, Spaced starts the previous kernel entry by itself and
shows a notice at login pointing at Timeshift.

The plan-test-undo loop for an agent-driven change:

1. Ask for the plan before any change:

   > List exactly which files you will change or create, and how to undo each one.
   > Do not change anything yet.

2. Before a change you could not undo with one command, take your own restore point
   (**untested** end-to-end; the command form matches Spaced Update's own):

   ```sh
   sudo timeshift --create --comments "Before agent customization" --tags O --yes --scripted
   ```

   Listing restore points needs admin too: `sudo timeshift --list` (**tested** —
   refuses to run without it).
3. Test the smallest part first and look at it: for a theme switch, watch the
   desktop change; for a menu change, open Main Menu. Keep the terminal open so you
   can run the undo.
4. Undo what you do not want:
   - Account-level changes: delete or restore the files the agent recorded. New
     files are undone by deletion; edited files by restoring the original the agent
     copied aside.
   - System-level changes: open **Timeshift** from the menu (System Restore
     Utility), select the restore point, Restore, and restart. If the desktop will
     not start, boot a live USB session and restore from there.
5. Keep a note of the last configuration you knew was good and the exact recovery
   steps, so the next session does not start from memory.

### If a change breaks the desktop

- The terminal still works: undo from a terminal inside the running desktop
  (`spaced-switch-theme spaced-clear` restores the default theme). **tested**
  (command availability).
- The desktop will not start: GRUB keeps the previous kernel under "Advanced
  options"; boot it, or boot a live USB, restore the snapshot, and restart. (untested
  in this session.)

## What Spaced does not promise yet

- No booting into a snapshot: installs are ext4 and restore points are rsync
  snapshots. The btrfs/AB-slot idea lives under #449 as later work.
- No "Undo last update" button in Spaced Update yet; #449 plans it for 1.26.
- No shipped root-level AI agent. #444 records the reviewed design: opt-in,
  read-only diagnosis first; a narrowly scoped privileged helper with typed,
  allowlisted operations and explicit confirmation; and absolutely no unrestricted
  root execution path for model-generated shell text. Voxa's current v1 boundary
  excludes root actions ([VOXA-INTEGRATION.md](../dev/VOXA-INTEGRATION.md)).

## Verification

Tested on a Spaced Linux 12.26.2 install (this repository's development machine),
read-only or on error paths only, on 2026-12-16:

- `spaced-switch-theme` exists; with no argument it prints usage and exits 2; with
  an unknown id it exits 1 ("Unknown Spaced Linux theme"). Theme ids and the
  Spaced-Clear default confirmed from `/usr/share/spaced-themes/themes.json` and
  `90_spaced-linux.gschema.override`.
- `mozo` (Main Menu), `timeshift` and `timeshift-launcher` are installed; the
  timeshift CLI refuses to run without admin access.
- `opencode --version` (1.19.6, `~/.opencode/bin/opencode`) and
  `claude --version` (2.1.323, `~/.local/bin/claude`) both start and report.
- The first-boot "Fresh install" snapshot script and its init script are present on
  an installed system; the restore-point comment format, 3-snapshot retention and
  the "Update without a restore point" offer are confirmed in
  `overlays/usr/lib/spaced-linux/spaced-update-helper`, `spaced-update.py` and
  `tests/test_update_restore_point.py`.

Untested (no VM run for this page):

- Downloading and running either vendor installer on a clean Spaced VM, and the
  first-run browser sign-in.
- The visual result of a theme switch on rhY's live desktop, and the mozo
  menu-refresh flow for a new `.desktop` file.
- An end-to-end Timeshift snapshot-and-restore cycle (it needs a test disk; the
  development machine's own disk was left untouched).
- The current vendor installer URLs, taken from the ErdOS guide at the time of
  writing; check the vendor's site for changes.