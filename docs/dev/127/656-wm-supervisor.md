# #656: one supervisor for Compiz and its decorator - measured, kept apart

Measured on bigboy (Spaced 12.26.3 desktop, 2026-12-30):

| Process | PSS |
|---------|-----|
| spaced-window-manager (bash, supervises compiz) | 321 kB |
| spaced-window-decorator (bash, supervises gtk-window-decorator) | 301 kB |

Merging them saves one process and about 0.3 MB. Both supervise the core of
the desktop: the window manager restarts Compiz with its crash backoff and
boot-id marker, the decorator restarts on scale changes without replacing
Compiz. A shared supervisor would couple those two restart paths, and a
mistake there loses window frames or the whole desktop.

Decision: keep them apart. Revisit only if the process count target of #641
cannot be reached otherwise.
