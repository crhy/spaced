# Compiz start-up measurements

The tools behind [Compiz performance](../../../docs/dev/COMPIZ-PERFORMANCE.md). Each one starts Compiz on a private
display `:N` (never `:0`) with bigboy's profile from `../panel-race/compiz-profile/` and a private HOME and session bus,
kept under `build/compiz-perf/` (set `WORK` to put them elsewhere). Start the display with
`../panel-race/start-dummy-xorg.sh N`.

- `startup-cpu.sh N ROUNDS COMPIZ...`: CPU time until each build goes idle, the builds started alternately. Leave the first
  round out: it fills the compizconfig cache.
- `dump-options.sh N COMPIZ OUT`: every option's value and metadata through the dbus plugin. Two builds that set options
  up the same way give identical files.
- `profile-startup.sh N COMPIZ TAG`: one warm start under strace (`strace-TAG.out`) and one under callgrind
  (`callgrind-TAG.out`), written to the current directory. `STRACE` and `VALGRIND` pick other binaries.
- `open-summary.py STRACE`: the files a start opened, by kind, and the ones opened again and again.
- `xpath-lookups.c`: times the option lookups in the old `//option[...]` form and the `descendant::option[...]` form on an
  installed metadata file.
