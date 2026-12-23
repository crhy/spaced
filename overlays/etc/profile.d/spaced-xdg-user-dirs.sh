# shellcheck shell=sh
# Create the XDG user directories on first login, following the user's own config.
# Only for people: root and service accounts need no Music folder (issue #575).
if [ -n "${HOME:-}" ] && [ "$(id -u)" -ge 1000 ]; then
  if command -v xdg-user-dirs-update >/dev/null 2>&1; then
    xdg-user-dirs-update
  else
    config="${XDG_CONFIG_HOME:-$HOME/.config}/user-dirs.dirs"
    if [ -f "$config" ]; then
      while IFS= read -r line; do
        case "$line" in
          XDG_*_DIR=*) ;;
          *) continue ;;
        esac
        dir="${line#*=}"
        dir="${dir%\"}"; dir="${dir#\"}"
        # Expand the home forms user-dirs.dirs writes ($HOME, ${HOME}, and
        # \040 for spaces). POSIX sh has no ${var//...} and /bin/sh is dash,
        # so expand ${HOME} before $HOME, each once (a HOME that itself
        # contains a home form then cannot loop), then unescape \040 spaces.
        case "$dir" in
            *"\${HOME}"*) dir="${dir%%"\${HOME}"*}$HOME${dir#*"\${HOME}"*}" ;;
        esac
        case "$dir" in
            *"\$HOME"*) dir="${dir%%"\$HOME"*}$HOME${dir#*"\$HOME"*}" ;;
        esac
        while :; do
            case "$dir" in *"\\040"*) dir="${dir%%"\\040"*} ${dir#*"\\040"*}" ;; *) break ;; esac
        done
        if [ -z "$dir" ] || [ ! -d "$dir" ]; then mkdir -p "$dir"; fi
      done < "$config"
    fi
  fi
fi