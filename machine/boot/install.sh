#!/bin/sh
# Installs the HAI OS systemd --user units and (re)loads the manager. No sudo:
# these are user units, per RULES.md ("no sudo" — this repo carries none).
# Does not enable or start anything by itself — that's the owner's call, made
# explicit below rather than folded into "install".
set -eu
UNITS_DIR="$(cd "$(dirname "$0")/units" && pwd)"
DEST="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
mkdir -p "$DEST"
for unit in "$UNITS_DIR"/*; do
  ln -sf "$unit" "$DEST/$(basename "$unit")"
done
systemctl --user daemon-reload
echo "installed $(ls "$UNITS_DIR" | wc -l) units into $DEST"
echo "next: systemctl --user enable --now hai.target"
echo "then: machine/boot/haictl.py status"
