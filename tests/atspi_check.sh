#!/usr/bin/env bash
# Run the built game (result/) on a hidden screen with its own private
# accessibility bus, so a running Linda never hears it, then read and play
# it with AT-SPI. Quiet: no speech and no sound reach the speakers.
cd "$(dirname "$0")/.."
exec nix-shell -p xvfb-run at-spi2-core python3Packages.pyatspi python3Packages.pygobject3 dbus xdotool --run '
  T=$(mktemp -d)
  export XDG_DATA_HOME=$T/data XDG_CACHE_HOME=$T/cache GNOME_ACCESSIBILITY=1 NO_AT_BRIDGE=0
  export OPEN_ROAD_TRUCKER_QUIET=1 OPEN_ROAD_TRUCKER_SPEECH_LOG=$T/said.txt
  dbus-run-session -- xvfb-run -a -s "-screen 0 1280x900x24" bash -c "
    for p in \$(nix-build \"<nixpkgs>\" -A at-spi2-core --no-out-link 2>/dev/null); do \$p/libexec/at-spi-bus-launcher --launch-immediately >/dev/null 2>&1 & done
    sleep 2
    result/bin/open-road-trucker > $T/game.log 2>&1 &
    sleep 4
    python3 tests/atspi_check.py; r=\$?
    grep -i -E \"error|traceback\" $T/game.log | head -5
    exit \$r"'
