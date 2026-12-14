#!/bin/sh
# Installs the pronis systemd --user units and (re)loads the manager. No sudo:
# these are user units, per RULES.md ("no sudo" — this repo carries none).
# Does not enable or start anything by itself — that's the owner's call, made
# explicit below rather than folded into "install".
set -eu
UNITS_DIR="$(cd "$(dirname "$0")/units" && pwd -P)"
ROOT="$(cd "$(dirname "$0")/../.." && pwd -P)"
# The root link: one stable path to this checkout, wherever it sits, for the
# units and configs to name (machine/sync/git_sync.py ensure_root_link does the
# same each sync pass). Swapped in by rename, so it is never missing meanwhile.
SHARE="$HOME/.local/share/pronis"
LINK="$SHARE/root"
mkdir -p "$(dirname "$LINK")"
# A real directory there (a unit once wrote into the missing link) is moved aside, never deleted.
if [ -e "$LINK" ] && [ ! -L "$LINK" ]; then mv "$LINK" "$LINK.stale.$$"; fi
ln -sfn "$ROOT" "$LINK.$$"
mv -Tf "$LINK.$$" "$LINK"
DEST="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
mkdir -p "$DEST"
# systemd treats both an empty unit file and a link to /dev/null as masked.
window_masked() {
  [ "$1" -ef /dev/null ] || { [ -f "$1" ] && [ ! -s "$1" ]; }
}

# This choice belongs to the account, not the environment of the setup process.
SESSION_DIR="$ROOT/machine/boot/session-units"
SESSION_MODE=no
if [ -f "${XDG_CONFIG_HOME:-$HOME/.config}/pronis/session-window" ]; then
  SESSION_MODE=yes
  for name in pronis.target pronis-window.service pronis-window-gnome.service pronis-window-session.service; do
    [ -s "$SESSION_DIR/$name" ] || { echo "missing session unit: $name" >&2; exit 1; }
  done
fi

# Each unit is linked by its own name. Where this box still has the unit's old name, that name first becomes a relative
# link to the new one: systemd then takes a service running under it for the new unit, so nothing starts twice; setup
# removes the old links right after (machine/install/rename_box.py).
set -- "$UNITS_DIR"/*
if [ "$SESSION_MODE" = yes ]; then
  set -- "$@" "$SESSION_DIR/pronis-window-session.service" "$SESSION_DIR/pronis-window-gnome.service"
fi
for unit do
  name="$(basename "$unit")"
  if [ "$SESSION_MODE" = yes ] && [ -f "$SESSION_DIR/$name" ]; then unit="$SESSION_DIR/$name"; fi
  old="$DEST/hai${name#pronis}"
  # The headless installer masks the window. A reinstall or the product
  # rename must not replace that choice with a runnable unit.
  case "$name" in
    pronis-window-session.service|pronis-window-gnome.service)
      if window_masked "$DEST/$name"; then continue; fi ;;
  esac
  if [ "$name" = pronis-window.service ]; then
    old_window=${old##*/}
    if window_masked "$old"; then
      # A canonical alias through the old name would break when it goes away.
      # Keep a real empty mask file; make symlink masks independent.
      if [ -L "$DEST/$name" ] || ! window_masked "$DEST/$name"; then
        ln -sfn /dev/null "$DEST/$name"
      fi
      continue
    fi
    if window_masked "$DEST/$name"; then
      if [ -L "$old" ]; then ln -sfn "$name" "$old"; fi
      continue
    fi
  fi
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
GNOME_WANTS="$DEST/gnome-session.target.wants"
GNOME_UNIT=pronis-window-gnome.service
AUTOSTART="${XDG_CONFIG_HOME:-$HOME/.config}/autostart"
HOOK="$AUTOSTART/pronis-window-session.desktop"
desktop_entry() {
  cat <<EOF
[Desktop Entry]
Type=Application
Name=Desktop session registration
OnlyShowIn=KDE;X-Cinnamon;
Exec=/usr/bin/python3 -I "$LINK/machine/boot/window_session.py" register
NoDisplay=true
EOF
}
if [ "$SESSION_MODE" = yes ]; then
  # Retire direct window enablement before the rename pass can carry it over.
  # As above, do not disable the unit itself. Leave dependency masks alone.
  for target in pronis.target hai.target default.target graphical-session.target; do
    folder="$DEST/$target.wants"
    [ -d "$folder" ] && [ ! -L "$folder" ] || continue
    for link in "$folder/pronis-window.service" "$folder/$old_window"; do
      [ -L "$link" ] || continue
      destination=$(readlink "$link") || { echo "cannot inspect $link; keeping it" >&2; continue; }
      if [ "$destination" != /dev/null ]; then rm -f "$link"; fi
    done
  done
  # The GNOME target owns this helper. It does not own the window or the composition.
  if [ -f "$SESSION_DIR/$GNOME_UNIT" ] && [ ! -L "$GNOME_WANTS" ]; then
    mkdir -p "$GNOME_WANTS"
    if [ ! -e "$GNOME_WANTS/$GNOME_UNIT" ] && [ ! -L "$GNOME_WANTS/$GNOME_UNIT" ]; then
      ln -s "../$GNOME_UNIT" "$GNOME_WANTS/$GNOME_UNIT"
    fi
  fi
  # Only register the login. Never let desktop autostart launch the avatar or
  # start the composition. Keep an existing entry (including Hidden=true).
  if [ ! -e "$HOOK" ] && [ ! -L "$HOOK" ]; then
    mkdir -p "$AUTOSTART"
    # Exec is a desktop-entry command, not shell text. Quote the stable path
    # and refuse characters needing an additional layer of escaping.
    case "$LINK" in
      *[!a-zA-Z0-9_./' '-]*) echo "cannot encode desktop hook path; skipping" >&2 ;;
      *)
        desktop_entry > "$HOOK"
        ;;
    esac
  fi
else
  # Only undo links installed by this checkout. Never remove masks or user overrides.
  if [ "$(readlink "$DEST/$GNOME_UNIT" || :)" = "$SESSION_DIR/$GNOME_UNIT" ] &&
     [ ! -L "$GNOME_WANTS" ] && [ "$(readlink "$GNOME_WANTS/$GNOME_UNIT" || :)" = "../$GNOME_UNIT" ]; then
    rm -f "$GNOME_WANTS/$GNOME_UNIT"
  fi
  for name in "$GNOME_UNIT" pronis-window-session.service; do
    if [ "$(readlink "$DEST/$name" || :)" = "$SESSION_DIR/$name" ]; then rm -f "$DEST/$name"; fi
  done
  if [ -f "$HOOK" ] && [ ! -L "$HOOK" ] && desktop_entry | cmp -s - "$HOOK"; then rm -f "$HOOK"; fi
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