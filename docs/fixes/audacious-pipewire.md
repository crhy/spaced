# Audacious (Flathub) on Spaced: PipeWire output is picked and plays nothing

sp01. Symptom (rhY's Spaced desktop, 2026-12-04): the Audacious Flatpak
`org.atheme.audacious` printed "Error opening output stream" and stayed
silent while VLC played fine. Its registry
`~/.var/app/org.atheme.audacious/config/audacious/plugin-registry` had
`output /app/lib/audacious/Output/pipewire.so` `enabled 1` and
`pulse_audio.so` `enabled 0`; switching those two settings to
`pulse_audio.so` fixed it.

## Confirmed: the Flatpak always picks pipewire.so on a PulseAudio-only system

Measured on this machine (Spaced, flatpak 1.18.6) with a throwaway `HOME`
and XDG dirs — rhY's own `~/.var/app/org.atheme.audacious` config was never
read by the test or touched:

- Host sound state: `pactl info` → `Server Name: pulseaudio`;
  `$XDG_RUNTIME_DIR` contains `pulse` and **no** `pipewire-0` socket
  (Spaced ships PulseAudio-only: no pipewire/wireplumber packages).
- Installed app (from the deployment metainfo and `active/metadata`):
  `org.atheme.audacious` 4.6.2 (release 2026-10-19), runtime
  `org.kde.Platform/x86_64/6.11`, sandbox `sockets=pulseaudio;wayland;x11`
  (no PipeWire socket), commit `3f652186ae22ea512af31b3f093d85b5f210549ad6268f3d3a01a5b0af2f95eb`.
- `flatpak install -y --user flathub org.atheme.audacious` into the
  throwaway `XDG_DATA_HOME`, then
  `flatpak run --user org.atheme.audacious --headless` (fresh config), quit
  with SIGTERM. The written `plugin-registry` contains
  `pipewire.so` → `enabled 1`, `pulse_audio.so` → `enabled 0`.
  Reproduced without exception on a clean config.

Why — code of the shipped version (sources:
`https://distfiles.audacious-media-player.org/audacious-4.6.2.tar.bz2` and
`audacious-plugins-4.6.2.tar.bz2`; GitHub:
`https://github.com/audacious-media-player/audacious`,
`https://github.com/audacious-media-player/audacious-plugins`;
Flathub app: `https://flathub.org/apps/org.atheme.audacious`):

- With no saved registry, output plugins start disabled
  (audacious-4.6.2 `src/libaudcore/plugin-registry.cc:81-84`), and
  `start_required()` probes them
  (`src/libaudcore/plugin-init.cc:127-153`), skipping only the
  lowest-priority ones (`plugin_get_priority(p) == 10`). The list is sorted
  by `10 - op->priority`, then by name (`plugin-registry.cc:530,447`).
- Both plugins declare priority 8:
  `PipeWireOutput() : OutputPlugin(info, 8)`
  (audacious-plugins-4.6.2 `src/pipewire/pipewire.cc:65`) and
  `PulseOutput() : OutputPlugin (info, 8)`
  (`src/pulse/pulse_audio.cc:48`) — a tie, so "PipeWire Output" sorts before
  "PulseAudio Output" alphabetically and is probed first.
- Decisive asymmetry: `PipeWireOutput::init()`
  (`src/pipewire/pipewire.cc:336-353`) only allocates and frees a
  `pw_thread_loop` — "try to create main loop to test if pipewire is
  available" — which succeeds with no server; it never connects. The
  connection happens later in `init_core()` (line 383 `pw_context_connect`,
  reached from `open_audio`, line 321), i.e. only when playback starts, and
  the failure surfaces as the core's "Error opening output stream"
  (audacious-4.6.2 `src/libaudcore/output.cc:288`).
- The PulseAudio plugin does the opposite: `PulseOutput::init()`
  (`src/pulse/pulse_audio.cc:559-568`) opens a test stream and returns
  false when no server answers — so probing would fall through to it if
  PipeWire's init had failed.

So the core's fallback machinery is fine; the PipeWire plugin simply never
fails its `init()`.

## Drafted upstream issue (NOT posted, 2026-12-05)

Repository: audacious-media-player/audacious-plugins (the plugin, not the
core; `gh search issues --repo audacious-media-player/audacious-plugins
pipewire` finds no match; flathub/org.atheme.audacious has only #27, the
reverse case, closed 2023).

> **Title:** pipewire: `init()` never checks for a running server, so
> Audacious selects PipeWire output on PipeWire-less systems and then
> plays nothing
>
> **Audacious (plugins) version:** 4.6.2 (also current Flathub build of
> `org.atheme.audacious`, commit 3f652186ae22)
>
> **Steps:** install `org.atheme.audacious` (4.6.2) on a Linux system that
> runs PulseAudio without PipeWire (no `$XDG_RUNTIME_DIR/pipewire-0`; the
> sandbox exports only `sockets=pulseaudio`). With a fresh config, start
> Audacious once, then play any file.
>
> **Observed:** on first start the written `plugin-registry` enables
> `Output/pipewire.so` (`enabled 1`) and disables `pulse_audio.so`; playback
> shows "Error opening output stream" and nothing is audible while other
> players work. Reproduced verbatim with a throwaway HOME (log available).
>
> **Expected:** Audacious falls back to the PulseAudio output when no
> PipeWire server answers. `PipeWireOutput::init()`
> (src/pipewire/pipewire.cc:336) only allocates a `pw_thread_loop` to "test
> if pipewire is available", which succeeds with no server, so
> `start_required()` (src/libaudcore/plugin-init.cc:127) always accepts it
> ahead of PulseAudio (both declare priority 8; PipeWire wins the name
> tie). The PulseAudio plugin by contrast opens a real test stream in
> `init()` and is skipped when no server answers.
>
> **Fix direction:** make `init()` actually connect once — e.g.
> `pw_context_connect()` (plus a `pw_core_sync` round-trip) on a temporary
> loop, returning false on failure — so the existing probe loop moves to
> `pulse_audio.so`; alternatively have the core treat an output plugin that
> cannot connect as failed at probe time.

Posting (if ever) is rhY/Claude's call, not this task's.

## Spaced workaround (this commit)

At every login, before any app runs, `etc/X11/Xsession.d/28spaced-audacious-pipewire-fallback`
starts `usr/lib/spaced-linux/spaced-audacious-pipewire-fallback`
(detached, POSIX sh). It touches the registry only when ALL of: no
`$XDG_RUNTIME_DIR/pipewire-0` socket exists, the Audacious Flatpak registry
exists, and its `pipewire.so` entry is `enabled 1`. It then backs the
registry up (`plugin-registry.spaced-backup-<timestamp>`) and rewrites only
the two `enabled` lines (pipewire → 0, pulse_audio → 1), logging one line to
`~/.cache/spaced/audacious-pipewire-fallback.log`. PipeWire present,
registry already sane, or no Audacious → it changes nothing and logs
nothing. Idempotent: a fixed registry is never rewritten again.
Shipped in `spaced-mate-default-settings` (SETTINGS_PATHS) as 11.26.4-3.
`tests/test_audacious_pipewire_fallback.py` covers all four cases plus the
fragment wiring with fixtures. Upstream fix (above) makes the workaround
moot; existing broken users are repaired at next login.
