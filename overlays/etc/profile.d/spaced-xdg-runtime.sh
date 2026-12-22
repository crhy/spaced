# shellcheck shell=sh
# Spaced Linux: ensure a writable XDG_RUNTIME_DIR.
# sysvinit provides no logind, so sessions without an elogind PAM session
# never get one automatically; dconf needs it or `gsettings set` silently
# fails (the desktop stays on built-in defaults). libpam-elogind provides
# /run/user/<uid> for every PAM session, so the fallback uses the same path
# and never the predictable per-uid path under /tmp, which another local user
# could pre-create or symlink (a02-8). install -d -m 700 refuses to adopt a
# directory it does not own; || true keeps a failed creation from breaking
# the session.
if [ -z "${XDG_RUNTIME_DIR:-}" ]; then
    XDG_RUNTIME_DIR="/run/user/$(id -u)"
    export XDG_RUNTIME_DIR
fi
if [ ! -d "$XDG_RUNTIME_DIR" ]; then
    install -d -m 700 "$XDG_RUNTIME_DIR" 2>/dev/null || true
fi
