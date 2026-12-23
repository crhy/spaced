# shellcheck shell=sh
# Commands a user installs for themselves (Claude Code, pipx, uv, ...) go to ~/.local/bin. Debian's ~/.profile adds
# it, but the graphical login never reads that file, so every terminal answered "command not found". The folder is
# added before it exists, because the first installer creates it after login. It goes last: a personal copy of
# python3 must not replace the one the desktop itself runs on.
if [ -n "${HOME:-}" ] && [ "$(id -u)" -ne 0 ]; then
    case ":$PATH:" in
        *":$HOME/.local/bin:"*) ;;
        *) PATH="$PATH:$HOME/.local/bin"; export PATH ;;
    esac
fi
