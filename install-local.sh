#!/usr/bin/env bash
# Install Open Road Trucker for just you on Sona or NixOS:  ./install-local.sh
# It appears in the menu under Games. To remove it: ./install-local.sh remove
# Your saved game is kept in ~/.local/share/open-road-trucker either way.
set -euo pipefail
cd "$(dirname "$0")"
SHARE=${XDG_DATA_HOME:-$HOME/.local/share}
APP=$SHARE/open-road-trucker/app
if [ "${1:-}" = remove ]; then
  rm -rf "$APP" "$SHARE/applications/open-road-trucker.desktop"
  echo "Open Road Trucker removed. Your saved game is still in $SHARE/open-road-trucker."
  exit 0
fi
mkdir -p "$SHARE/open-road-trucker" "$SHARE/applications"
# The built game is kept as a link in the app folder, so it isn't cleaned away.
nix-build default.nix -o "$APP" >/dev/null
sed "s|^Exec=.*|Exec=$APP/bin/open-road-trucker|" open-road-trucker.desktop > "$SHARE/applications/open-road-trucker.desktop"
command -v update-desktop-database >/dev/null && update-desktop-database "$SHARE/applications" 2>/dev/null || true
echo "Open Road Trucker installed. Find it in the menu under Games, or run $APP/bin/open-road-trucker"
