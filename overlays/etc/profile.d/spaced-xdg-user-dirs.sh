# Create the XDG user directories on first login, following the user's own config.
if [ -n "${HOME:-}" ]; then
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
        dir="${dir//\$HOME/$HOME}"
        dir="${dir//\$\{HOME\}/$HOME}"
        dir="${dir//\\040/ }"
        [ -n "$dir" ] && [ -d "$dir" ] || mkdir -p "$dir"
      done < "$config"
    fi
  fi
fi