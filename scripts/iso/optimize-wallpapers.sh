#!/bin/bash
# Run only when preparing a new spaced-wallpapers package revision.
# Canonical shipped artwork lives only in overlays/usr/share/backgrounds/spaced.
# Full-resolution source history remains available in Git.
set -euo pipefail
cd "$(dirname "$0")/../.."
export MAGICK_THREAD_LIMIT=2
wallpapers=overlays/usr/share/backgrounds/spaced
# 4K screens draw the desktop at 3840 px wide, so the cap is 3840 and quality
# 85 keeps each wallpaper at about 1-2.5 MB (measured 2026-12-12).
for source in "$wallpapers"/*.jpg; do
    magick "$source" -resize '3840x3840>' -strip -quality 85 "$source"
done
# Preserve wallpaper selections in existing user profiles without duplicating
# image bytes in the ISO payload.
for name in spaced-orbit-4k SpacedBack SpacedBackLight; do
    ln -sfn "$name.jpg" "$wallpapers/$name.png"
done
