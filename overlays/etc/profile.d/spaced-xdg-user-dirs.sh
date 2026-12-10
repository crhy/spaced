# Create standard XDG user directories on first login if they do not exist,
# following the names the user configured (xdg-user-dirs-update or user-dirs.dirs).
if [ -n "${HOME:-}" ]; then
  if command -v xdg-user-dirs-update >/dev/null 2>&1; then
    xdg-user-dirs-update
  elif [ -f "$HOME/.config/user-dirs.dirs" ]; then
    while IFS= read -r line || [ -n "$line" ]; do
      case "$line" in
        XDG_*_DIR=*) ;;
        *) continue ;;
      esac
      value=${line#*=}
      case "$value" in
        '"'*'"') value=${value#'"'}; value=${value%'"'} ;;
      esac
      case "$value" in
        '$HOME'/*) target="$HOME/${value#\$HOME/}" ;;
        /*) target="$value" ;;
        *) continue ;;
      esac
      if [ ! -d "$target" ]; then
        mkdir -p "$target"
      fi
    done < "$HOME/.config/user-dirs.dirs"
  else
    for dir in Desktop Documents Downloads Music Pictures Videos; do
      target="$HOME/$dir"
      if [ ! -d "$target" ]; then
        mkdir -p "$target"
      fi
    done
  fi
fi