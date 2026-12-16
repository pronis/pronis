#!/bin/sh
# Installs the pronis systemd --user units and (re)loads the manager. No sudo:
# these are user units, per RULES.md ("no sudo" — this repo carries none).
# Never starts anything. The full install on a new account also wires the
# snapshot timer into pronis.target; only starting that target arms it.
set -eu
UNITS_DIR="$(cd "$(dirname "$0")/units" && pwd -P)"
ROOT="$(cd "$(dirname "$0")/../.." && pwd -P)"
# The root link: one stable path to this checkout, wherever it sits, for the
# units and configs to name (machine/sync/git_sync.py ensure_root_link does the
# same each sync pass). Swapped in by rename, so it is never missing meanwhile.
SHARE="$HOME/.local/share/pronis"
LINK="$SHARE/root"
# Remember the installer’s former absolute paths before replacing either link.
# Sync may already have moved root; the old target still identifies its sibling units.
DEST="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
OLD_ROOT=$(readlink "$LINK" || :)
OLD_TARGET=$(readlink "$DEST/pronis.target" || :)
OLD_HAI_TARGET=$(readlink "$DEST/hai.target" || :)
NEW_BOX=0
if [ "${1:-}" = --new-box ] && [ ! -e "$LINK" ] && [ ! -L "$LINK" ]; then NEW_BOX=1; fi
mkdir -p "$(dirname "$LINK")"
# A real directory there (a unit once wrote into the missing link) is moved aside, never deleted.
if [ -e "$LINK" ] && [ ! -L "$LINK" ]; then mv "$LINK" "$LINK.stale.$$"; fi
ln -sfn "$ROOT" "$LINK.$$"
mv -Tf "$LINK.$$" "$LINK"
mkdir -p "$DEST"
# A private schedule may be a dangling link too. Only repair exact links to
# this checkout, an installer-proven previous checkout, or our relative alias.
managed_schedule() {
  [ -e "$1" ] || [ -L "$1" ] || return 0
  previous=$(readlink "$1") || return 1
  case "$previous" in
    "$name") [ "$1" = "$old" ] ;;
    /*/machine/boot/units/"$name"|/*/machine/boot/units/"${1##*/}")
      dir=${previous%/*}
      [ "$dir" = "$UNITS_DIR" ] || [ "$dir" = "$OLD_ROOT/machine/boot/units" ] ||
        [ "$dir/pronis.target" = "$OLD_TARGET" ] || [ "$dir/hai.target" = "$OLD_HAI_TARGET" ] ;;
    *) return 1 ;;
  esac
}

# Each unit is linked by its own name. Where this box still has the unit's old name, that name first becomes a relative
# link to the new one: systemd then takes a service running under it for the new unit, so nothing starts twice; setup
# removes the old links right after (machine/install/rename_box.py).
for unit in "$UNITS_DIR"/*; do
  name="$(basename "$unit")"
  old="$DEST/hai${name#pronis}"
  # Linking a newly shipped timer is not consent to unmask it or replace a local schedule.
  case "$name" in
    pronis-scheduler.*|pronis-observe.*)
      managed_schedule "$DEST/$name" && managed_schedule "$old" || continue ;;
  esac
  ln -sfn "$unit" "$DEST/$name"
  if [ -L "$old" ]; then ln -sfn "$name" "$old"; fi
done
# An `Alias=` line in [Install] names the unit a second way (a rename keeps the old name
# working): linked here because a plain symlink install never runs `systemctl enable`, which would.
# Relative, inside $DEST: systemd treats only such a link as an alias. One into the checkout is
# loaded as a second unit from the same file (systemd 259, 2026-12-06), which would run it twice.
for unit in "$UNITS_DIR"/*; do
  sed -n 's/^Alias=//p' "$unit" | tr ' ' '\n' | while read -r alias; do
    [ -n "$alias" ] && ln -sfn "$(basename "$unit")" "$DEST/$alias"
  done
done

# "Load when needed" is the default: both llama backends unload after
# $LLAMA_IDLE_S idle seconds and reload on the next request, which lets the GPU
# power down. Only
# where the build knows the flag (an older one would refuse to start), and only
# when no sleep.conf exists yet: the cockpit's toggle writes one either way, so
# the owner's choice survives a re-run. Same drop-in as surface/models.py.
# Same setting as surface/models.py SLEEP_IDLE_S. 60, not 300: the 5-minute tail
# kept the NVIDIA card awake long after a few seconds of work (D.89).
LLAMA_IDLE_S="${PRONIS_LLAMA_SLEEP_IDLE_S:-60}"
# The server's own sleep fires 30 s after the proxy's exit (models.py SLEEP_AFTER_EXIT_S):
# a stop landing while it unloads deadlocks llama-server until systemd's SIGKILL.
LLAMA_SLEEP_S=$((LLAMA_IDLE_S + 30))
LLAMA_BIN="$(sed -n "s|^ConditionPathExists=%h|$HOME|p" "$UNITS_DIR/pronis-llama-server.service")"
if [ ! -e "$DEST/pronis-llama-server.service.d/sleep.conf" ] && [ -x "$LLAMA_BIN" ] \
    && "$LLAMA_BIN" --help 2>/dev/null | grep -q -- '--sleep-idle-seconds'; then
  for unit in pronis-llama-server.service pronis-llama-embed.service; do
    mkdir -p "$DEST/$unit.d"
    printf '[Service]\n# Written by machine/boot/install.sh: "load when needed" on by default.\nEnvironment="LLAMA_SLEEP_ARGS=--sleep-idle-seconds %s"\n' "$LLAMA_SLEEP_S" \
      > "$DEST/$unit.d/sleep.conf"
  done
  echo "load when needed: on (the cockpit's model menu turns it off)"
fi
# Each proxy's idle exit follows the server's choice (D.65, D.67), which also carries a box
# installed before the proxies had one: without it the backends never stop when idle.
for proxy in pronis-llama-proxy.service pronis-llama-embed-proxy.service; do
  if [ ! -e "$DEST/$proxy.d/sleep.conf" ] \
      && cat "$DEST/pronis-llama-server.service.d/sleep.conf" 2>/dev/null | grep -q -- '--sleep-idle-seconds'; then
    mkdir -p "$DEST/$proxy.d"
    printf '[Service]\n# Written by machine/boot/install.sh: "load when needed" on.\nEnvironment="LLAMA_PROXY_ARGS=--exit-idle-time=%s"\n' "$LLAMA_IDLE_S" \
      > "$DEST/$proxy.d/sleep.conf"
  fi
done
# D.63: llama-server is started by pronis-llama-proxy.socket on the first request.
# A box that enabled it before keeps a wants-symlink (systemd still follows one
# after the [Install] section is gone), which would load the model at login.
# Removed directly: `systemctl disable` on a linked unit deletes its own link.
rm -f "$DEST/pronis.target.wants/pronis-llama-server.service"
# D.67: the same for the embedder, which pronis.target used to want directly.
rm -f "$DEST/pronis.target.wants/pronis-llama-embed.service"
if [ "$NEW_BOX" = 1 ]; then
  python3 "$ROOT/background/observe_timer.py" --new-box || echo "observe: check schedule with pronis status"
elif [ ! -e "$HOME/.local/state/pronis/observe-timer" ]; then
  echo "observe: keeping the shared runner; opt in with 'pronis observe-timer' after setup"
fi
systemctl --user daemon-reload

# The desktop's notification name. Two packaged files in /usr/share/dbus-1/
# services claim it (org.knopwob.dunst.service, org.kde.plasma.Notifications
# .service), so whichever the bus finds first is activated at login and wins the
# name before surface asks for it — which is what happened on 2026-09-14,
# leaving the daemon retrying every 5s while dunst drew every notification and
# the avatar saw none. The per-user directory takes precedence over both.
# Written rather than symlinked: a .service file has no %h, so the Exec line has
# to carry this box's real home.
DBUS_DEST="${XDG_DATA_HOME:-$HOME/.local/share}/dbus-1/services"
mkdir -p "$DBUS_DEST"
cat > "$DBUS_DEST/org.freedesktop.Notifications.service" <<EOF
[D-BUS Service]
Name=org.freedesktop.Notifications
Exec=$ROOT/surface/.venv/bin/pronis-surface
SystemdService=pronis-surface.service
EOF

echo "installed $(find "$UNITS_DIR" -type f | wc -l) units into $DEST"
echo "claimed org.freedesktop.Notifications in $DBUS_DEST"
echo "note: a packaged notifier already running keeps the name until it stops"
echo "      (systemctl --user mask --now dunst.service, to hand it over)"
echo "next: systemctl --user enable --now pronis.target"
echo "then: machine/boot/pronis_cli.py status"
