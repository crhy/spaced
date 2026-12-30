# #655: one process for audio event handling - measured, not worth it

Measured on bigboy (Spaced 12.26.3 desktop after 7 days, 2026-12-30):

| Process | PSS | Wake-ups |
|---------|-----|----------|
| spaced-audio-restore (bash) | 509 kB | 6,603 voluntary in 7 days (about one per 90 s) |
| pactl subscribe | 624 kB | event driven |

The pair costs 1.1 MB and almost no wake-ups. Bash cannot wait on a second
event stream without polling, and a single process that speaks PulseAudio's
protocol itself (Python with a Pulse library) is about 10 MB, so merging them
would cost more than it saves. PulseAudio's own restore modules are not a
replacement: this fallback exists because some hardware and virtual sinks
reappear muted or at 0 %.

Decision: keep the pair. Revisit if PipeWire (#604) ever replaces PulseAudio,
since wireplumber can do this restore itself.
