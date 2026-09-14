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

# The desktop's notification name. Two packaged files in /usr/share/dbus-1/
# services claim it (org.knopwob.dunst.service, org.kde.plasma.Notifications
# .service), so whichever the bus finds first is activated at login and wins the
# name before hai-surface asks for it — which is what happened on 2026-09-14,
# leaving the daemon retrying every 5s while dunst drew every notification and
# the avatar saw none. The per-user directory takes precedence over both.
# Written rather than symlinked: a .service file has no %h, so the Exec line has
# to carry this box's real home.
DBUS_DEST="${XDG_DATA_HOME:-$HOME/.local/share}/dbus-1/services"
mkdir -p "$DBUS_DEST"
cat > "$DBUS_DEST/org.freedesktop.Notifications.service" <<EOF
[D-BUS Service]
Name=org.freedesktop.Notifications
Exec=$HOME/Documents/GitHub/hai-os/hai-surface/.venv/bin/hai-surface
SystemdService=hai-surface.service
EOF

echo "installed $(ls "$UNITS_DIR" | wc -l) units into $DEST"
echo "claimed org.freedesktop.Notifications in $DBUS_DEST"
echo "note: a packaged notifier already running keeps the name until it stops"
echo "      (systemctl --user mask --now dunst.service, to hand it over)"
echo "next: systemctl --user enable --now hai.target"
echo "then: machine/boot/haictl.py status"
