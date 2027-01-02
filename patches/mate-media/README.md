# mate-media fix

`0001-stop-the-volume-slider-jumping-back.patch` is upstream's commit c0b1a58a
(https://github.com/mate-desktop/mate-media/pull/243, in mate-media 1.29.1),
unchanged. It keeps the slider of the speaker icon under the pointer (Spaced
issue #705).

The sound server reports a new volume a moment after it was set. The popup moved
its slider to every report, also while the user was dragging it. It now waits
until 0.3 seconds after the user's last change.

Checked with 1.26.2's slider on a private PulseAudio server whose answers were
delayed, one drag from 10 to 92 %: at 20 ms the slider jumped back 54 times
without the patch and never with it; at 50 ms 55 times, by up to 7 %, and never.
