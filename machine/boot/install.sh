#!/bin/sh
# Installs the HAI OS systemd --user units and (re)loads the manager. No sudo:
# these are user units, per RULES.md ("no sudo" — this repo carries none).
# Does not enable or start anything by itself — that's the owner's call, made
# explicit below rather than folded into "install".
set -eu
UNITS_DIR="$(cd "$(dirname "$0")/units" && pwd -P)"
ROOT="$(cd "$(dirname "$0")/../.." && pwd -P)"
# The root link: one stable path to this checkout, wherever it sits, for the
# units and configs to name (machine/sync/git_sync.py ensure_root_link does the
# same each sync pass). Swapped in by rename, so it is never missing meanwhile.
# The share folder is still `hai` on a box migrate_pronis has not moved (it carries the link along); a real `hai`
# beside a `pronis` would make that move refuse, so every other box takes `pronis`.
SHARE="$HOME/.local/share/pronis"
if [ -d "$HOME/.local/share/hai" ] && [ ! -e "$SHARE" ]; then SHARE="$HOME/.local/share/hai"; fi
LINK="$SHARE/root"
mkdir -p "$(dirname "$LINK")"
# A real directory there (a unit once wrote into the missing link) is moved aside, never deleted.
if [ -e "$LINK" ] && [ ! -L "$LINK" ]; then mv "$LINK" "$LINK.stale.$$"; fi
ln -sfn "$ROOT" "$LINK.$$"
mv -Tf "$LINK.$$" "$LINK"
DEST="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
mkdir -p "$DEST"
# The `hai-*` links in units/ only keep a box that has not run this since the rename (its
# links name the old files) starting the same units; here each unit is linked by its own name.
for unit in "$UNITS_DIR"/*; do
  [ -L "$unit" ] && continue
  ln -sfn "$unit" "$DEST/$(basename "$unit")"
done
# An `Alias=` line in [Install] names the unit a second way (a rename keeps the old name
# working): linked here because a plain symlink install never runs `systemctl enable`, which would.
# Relative, inside $DEST: systemd treats only such a link as an alias. One into the checkout is
# loaded as a second unit from the same file (systemd 259, 2026-12-06), which would run it twice.
for unit in "$UNITS_DIR"/*; do
  [ -L "$unit" ] && continue
  sed -n 's/^Alias=//p' "$unit" | tr ' ' '\n' | while read -r alias; do
    [ -n "$alias" ] && ln -sfn "$(basename "$unit")" "$DEST/$alias"
  done
done

# "Load when needed" is the default: both llama backends unload after
# $LLAMA_IDLE_S idle seconds and reload on the next request, which lets the GPU
# power down. Only
# where the build knows the flag (an older one would refuse to start), and only
# when no sleep.conf exists yet: the cockpit's toggle writes one either way, so
# the owner's choice survives a re-run. Same drop-in as hai-surface/models.py.
# Same setting as hai-surface/models.py SLEEP_IDLE_S. 60, not 300: the 5-minute tail
# kept the NVIDIA card awake long after a few seconds of work (D.89).
LLAMA_IDLE_S="${PRONIS_LLAMA_SLEEP_IDLE_S:-${HAI_LLAMA_SLEEP_IDLE_S:-60}}"
# The server's own sleep fires 30 s after the proxy's exit (models.py SLEEP_AFTER_EXIT_S):
# a stop landing while it unloads deadlocks llama-server until systemd's SIGKILL.
LLAMA_SLEEP_S=$((LLAMA_IDLE_S + 30))
LLAMA_BIN="$(sed -n "s|^ConditionPathExists=%h|$HOME|p" "$UNITS_DIR/pronis-llama-server.service")"
# rename_box moves the drop-in folders to their pronis names: either one holds the owner's choice
if [ ! -e "$DEST/hai-llama-server.service.d/sleep.conf" ] && [ ! -e "$DEST/pronis-llama-server.service.d/sleep.conf" ] && [ -x "$LLAMA_BIN" ] \
    && "$LLAMA_BIN" --help 2>/dev/null | grep -q -- '--sleep-idle-seconds'; then
  for unit in hai-llama-server.service hai-llama-embed.service; do
    mkdir -p "$DEST/$unit.d"
    printf '[Service]\n# Written by machine/boot/install.sh: "load when needed" on by default.\nEnvironment="LLAMA_SLEEP_ARGS=--sleep-idle-seconds %s"\n' "$LLAMA_SLEEP_S" \
      > "$DEST/$unit.d/sleep.conf"
  done
  echo "load when needed: on (the cockpit's model menu turns it off)"
fi
# Each proxy's idle exit follows the server's choice (D.65, D.67), which also carries a box
# installed before the proxies had one: without it the backends never stop when idle.
for proxy in hai-llama-proxy.service hai-llama-embed-proxy.service; do
  if [ ! -e "$DEST/$proxy.d/sleep.conf" ] && [ ! -e "$DEST/pronis-${proxy#hai-}.d/sleep.conf" ] \
      && cat "$DEST/hai-llama-server.service.d/sleep.conf" "$DEST/pronis-llama-server.service.d/sleep.conf" 2>/dev/null | grep -q -- '--sleep-idle-seconds'; then
    mkdir -p "$DEST/$proxy.d"
    printf '[Service]\n# Written by machine/boot/install.sh: "load when needed" on.\nEnvironment="LLAMA_PROXY_ARGS=--exit-idle-time=%s"\n' "$LLAMA_IDLE_S" \
      > "$DEST/$proxy.d/sleep.conf"
  fi
done
# D.63: llama-server is started by hai-llama-proxy.socket on the first request.
# A box that enabled it before keeps a wants-symlink (systemd still follows one
# after the [Install] section is gone), which would load the model at login.
# Removed directly: `systemctl disable` on a linked unit deletes its own link.
rm -f "$DEST/hai.target.wants/hai-llama-server.service" "$DEST/pronis.target.wants/pronis-llama-server.service"
# D.67: the same for the embedder, which hai.target used to want directly.
rm -f "$DEST/hai.target.wants/hai-llama-embed.service" "$DEST/pronis.target.wants/pronis-llama-embed.service"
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
Exec=$ROOT/hai-surface/.venv/bin/hai-surface
SystemdService=hai-surface.service
EOF

echo "installed $(find "$UNITS_DIR" -type f | wc -l) units into $DEST"
echo "claimed org.freedesktop.Notifications in $DBUS_DEST"
echo "note: a packaged notifier already running keeps the name until it stops"
echo "      (systemctl --user mask --now dunst.service, to hand it over)"
echo "next: systemctl --user enable --now pronis.target"
echo "then: machine/boot/haictl.py status"
