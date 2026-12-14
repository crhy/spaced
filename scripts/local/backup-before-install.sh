#!/bin/bash
# Save the current desktop state privately before the local install: the
# published rollback .debs (the exact bytes currently installed) and a dump of
# the desktop configuration. Everything lands in $ROLLBACK_DIR on the data
# drive; nothing here is committed or logged to GitHub.
set -euo pipefail
ROLLBACK_DIR="${ROLLBACK_DIR:-/media/rhy/data/s1227b-rollback}"
mkdir -p "$ROLLBACK_DIR/debs" "$ROLLBACK_DIR/desktop-config"
cd "$ROLLBACK_DIR/debs"
apt-get download spaced-themes=12.26.2-1 spaced-mate-default-settings=12.26.2-1 \
    mate-control-center=1.28.1-1+spaced12.26.2 mate-control-center-common=1.28.1-1+spaced12.26.2
dconf dump /org/mate/panel/ > "$ROLLBACK_DIR/desktop-config/panel.dconf"
dconf dump /org/mate/Marco/ > "$ROLLBACK_DIR/desktop-config/marco.dconf" 2>/dev/null || true
{ gsettings list-recursively org.mate.interface
  gsettings list-recursively org.mate.Marco; } > "$ROLLBACK_DIR/desktop-config/gsettings.txt"
xrdb -query > "$ROLLBACK_DIR/desktop-config/xrdb.txt" 2>/dev/null || true
cp -a ~/.config/spaced/theme.json ~/.config/spaced/gtk-theme ~/.config/spaced/icon-theme \
    ~/.config/spaced/window-theme "$ROLLBACK_DIR/desktop-config/" 2>/dev/null || true
{ ls -la ~/.themes; ls -la ~/.local/share/themes; } > "$ROLLBACK_DIR/desktop-config/theme-dirs.txt" 2>/dev/null || true
sha256sum ./*.deb > "$ROLLBACK_DIR/debs/SHA256SUMS"
echo "Backup saved to $ROLLBACK_DIR"