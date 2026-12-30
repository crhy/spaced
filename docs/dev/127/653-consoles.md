# #653: virtual consoles on demand - measured, not worth it

Measured on bigboy (Spaced 12.26.3 desktop, 2026-12-30), `smaps_rollup`:

| Process | PSS |
|---------|-----|
| getty tty1 .. tty6 | 155-159 kB each, 0.94 MB together |

The six login prompts sleep in a blocking read and wake nothing while idle.
sysvinit has no way to start a getty when you switch to a console, so "on
demand" needs a resident watcher of our own. Even a small one costs about what
it saves (a Python watcher is ~10 MB; a C one ~0.3 MB plus a package to build),
and every saved prompt is a console that shows no login on Ctrl+Alt+F3..F6.

Decision: keep the six prompts. The memory and wake-up targets of #641 are
won elsewhere. Revisit only if the process count target cannot be met any
other way; then dropping tty4..tty6 from /etc/inittab saves 3 processes and
0.47 MB at the cost of those three consoles.
