#!/usr/bin/env bash
# hai-companions — install the companion apps the owner ticked on the setup card.
# No sudo, everything under $HOME.
#
#   machine/install/companions.sh --dry-run   # print what would happen, change nothing
#   machine/install/companions.sh             # do it
#   machine/install/companions.sh --update    # also reinstall every installed app older than its pin
#   machine/install/companions.sh --only ID   # that one app only; other ticked, missing apps are left alone
#   machine/install/companions.sh --update --only ID   # ID only, reinstalled when older than its pin
#
# The ticked ids come from ~/.config/pronis/companions and the pins (URL, sha256,
# destination) from companions.py's table, read back through `companions.py plan`:
# that table is the only place a pin is written. An app already on the box is left
# alone, unless --update finds it older than its pin (install.sh asks before that). A download whose sha256 differs stops that app with nothing unpacked and the
# script exits non-zero at the end; the other ticked apps still run. An app that needs
# sudo has its command printed, never run: nothing here calls sudo; its post_<id> step,
# which needs none, still runs. Unticking never
# uninstalls, so this script has no remove path.
#
# For a test: HAI_COMPANIONS_CATALOGUE names a JSON table replacing the real one,
# HAI_COMPANIONS_MIRROR replaces https://github.com in every release URL, and
# HAI_COMPANIONS_NO_SYSTEMD=1 skips the `systemctl --user` calls. None of them
# loosens the checksum comparison. HAI_PYTHON picks the interpreter.
#
# One run at a time on a box: a real run takes an exclusive flock on HAI_COMPANIONS_LOCK (default
# ${XDG_STATE_HOME:-~/.local/state}/hai/companions.lock) and waits for whoever holds it. git_sync's heal and the
# gateway's Marketplace run hold that same lock themselves (hai-surface marketplace.py) and set
# HAI_COMPANIONS_LOCK_HELD=1 so this script does not wait on its own parent. --dry-run takes no lock.
#
# HAI_COMPANIONS_PROGRESS=<file>: at each phase the script rewrites that file atomically (temp, then
# mv) as one line `id<TAB>phase<TAB>file<TAB>total_bytes`. Phases: download, verify, unpack, setup,
# done. `file` (the partial download on disk) and `total_bytes` (the HEAD probe, empty when the
# server says nothing) are filled only during download. The cockpit reads it to draw a progress bar.
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
PY="${PRONIS_PYTHON:-${HAI_PYTHON:-python3}}"
DRY=0
UPDATE=()
ONLY=""
while [ $# -gt 0 ]; do
  case "$1" in
    --dry-run) DRY=1 ;;
    --update) UPDATE=(--update) ;;
    --only)
      # An id is a catalogue key, never a flag or a path.
      [[ "${2:-}" =~ ^[a-z0-9][a-z0-9_-]*$ ]] || { echo "hai-companions: --only needs an app id" >&2; exit 2; }
      ONLY="$2"; shift ;;
    -h|--help) sed -n '2,7p' "$0" | cut -c3-; exit 0 ;;
    *) echo "hai-companions: unknown argument $1" >&2; exit 2 ;;
  esac
  shift
done

if [ "$DRY" = 0 ] && [ "${PRONIS_COMPANIONS_LOCK_HELD:-${HAI_COMPANIONS_LOCK_HELD:-0}}" != 1 ] && command -v flock >/dev/null; then
  LOCK="${PRONIS_COMPANIONS_LOCK:-${HAI_COMPANIONS_LOCK:-${XDG_STATE_HOME:-$HOME/.local/state}/hai/companions.lock}}"
  mkdir -p "$(dirname "$LOCK")"
  exec 8>"$LOCK"
  flock -x 8
fi

step() { echo; echo "== $*"; }
note() { echo "   $*"; }
bad() { echo "hai-companions: FAIL — $*" >&2; }

PLAN="$("$PY" "$HERE/companions.py" plan "${UPDATE[@]}")"
# --only: keep the plan lines of that one app; the rest of the ticked apps stay as they are.
if [ -n "$ONLY" ]; then PLAN="$(awk -F'\t' -v id="$ONLY" '$2 == id' <<<"$PLAN")"; fi
FAILED=0
CUR=""
CACHE="$HOME/.cache/pronis/companions"
# not moved yet (migrate_pronis.py refuses a real `pronis` beside a real `hai`)
if [ -d "$HOME/.cache/hai" ] && [ ! -e "$HOME/.cache/pronis" ]; then CACHE="$HOME/.cache/hai/companions"; fi
TMP=""
cleanup() { if [ -n "$TMP" ]; then rm -rf "$TMP"; fi; }
trap cleanup EXIT

# Tab-separated fields of the plan line $1 -> $F (array).
TAB="$(printf '\t')"
fields() { IFS="$TAB" read -r -a F <<<"$1"; }

# A release on the box's own git server (a private repo) needs the login git already uses for that
# server. It reaches curl as a config on stdin, never on the command line; GIT_ASKPASS=false so
# a box with no stored login gets an anonymous request, never a password dialog.
auth() {
  local cred
  case "$1" in https://github.com/*) return 0 ;; esac
  cred="$(printf 'url=%s\n\n' "$1" | GIT_TERMINAL_PROMPT=0 GIT_ASKPASS=false SSH_ASKPASS=false \
    git credential fill 2>/dev/null | sed -n 's/^username=//p;s/^password=//p' | paste -sd: -)" || return 0
  case "$cred" in *:?*) printf 'header = "Authorization: Basic %s"\n' "$(printf %s "$cred" | base64 -w0)" ;; esac
}

# progress PHASE [FILE TOTAL]: rewrite the HAI_COMPANIONS_PROGRESS file for the app being installed.
progress() {
  local file="${PRONIS_COMPANIONS_PROGRESS:-${HAI_COMPANIONS_PROGRESS:-}}"
  [ -n "$file" ] || return 0
  printf '%s\t%s\t%s\t%s\n' "$CUR" "$1" "${2:-}" "${3:-}" >"$file.tmp"
  mv "$file.tmp" "$file"
}

size() {
  auth "$1" | curl -K - -sIL "$1" 2>/dev/null | tr -d '\r' | sed -n 's/^[Cc]ontent-[Ll]ength: //p' | tail -1
}

unpack() { # url sha dest unpack strip members file
  local dest="$HOME/$3" kind="$4" strip="$5" members="$6" file="$7"
  case "$kind" in
    zip) mkdir -p "$dest"; unzip -q -o "$file" -d "$dest" ;;
    tar)
      mkdir -p "$dest"
      local pats=() m
      if [ "$members" != "-" ]; then
        for m in $members; do if [ "$strip" -gt 0 ]; then pats+=("*/$m"); else pats+=("$m"); fi; done
      fi
      tar xf "$file" -C "$dest" --strip-components="$strip" --wildcards --no-wildcards-match-slash "${pats[@]}" ;;
    file) mkdir -p "$(dirname "$dest")"; cp "$file" "$dest"; chmod +x "$dest" ;;
    *) bad "unknown unpack kind $kind"; return 1 ;;
  esac
}

# What an app needs besides its files. Each is skipped when it is already there.
post_activitywatch() {
  # Wayland: aw-awatcher replaces both stock watchers, which only see X11 windows.
  local conf="$HOME/.config/activitywatch/aw-qt/aw-qt.toml" line='autostart_modules = ["aw-server-rust", "aw-awatcher"]'
  # An update replaced the aw-sync binary under a running daemon: only a restart runs the new one.
  if [ "${PRONIS_COMPANIONS_NO_SYSTEMD:-${HAI_COMPANIONS_NO_SYSTEMD:-0}}" != 1 ]; then systemctl --user try-restart hai-aw-sync.service || true; fi
  mkdir -p "$(dirname "$conf")"
  if [ ! -f "$conf" ]; then
    printf '[aw-qt]\n%s\n' "$line" >"$conf"
  elif grep -q '^autostart_modules' "$conf"; then
    note "$conf already sets autostart_modules — unchanged"
    return 0
  elif grep -q '^\[aw-qt\]' "$conf"; then
    sed -i "/^\[aw-qt\]/a $line" "$conf"
  else
    printf '\n[aw-qt]\n%s\n' "$line" >>"$conf"
  fi
  note "wrote autostart_modules to $conf"
}

post_syncthing() {
  local unit="$HOME/.config/systemd/user/syncthing.service"
  if [ ! -f "$unit" ]; then
    mkdir -p "$(dirname "$unit")"
    cat >"$unit" <<'EOF'
[Unit]
Description=Syncthing - Open Source Continuous File Synchronization
StartLimitIntervalSec=60
StartLimitBurst=4

[Service]
ExecStart=%h/.local/bin/syncthing serve --no-browser --no-restart
Restart=on-failure
RestartSec=1
SuccessExitStatus=3 4
RestartForceExitStatus=3 4
NoNewPrivileges=true

[Install]
WantedBy=default.target
EOF
  fi
  if [ "${PRONIS_COMPANIONS_NO_SYSTEMD:-${HAI_COMPANIONS_NO_SYSTEMD:-0}}" = 1 ]; then
    note "systemd skipped (HAI_COMPANIONS_NO_SYSTEMD)"
  else
    systemctl --user daemon-reload
    systemctl --user enable --now syncthing.service
  fi
}

post_obsidian() {
  local desk="$HOME/.local/share/applications/obsidian.desktop"
  [ -f "$desk" ] && return 0
  mkdir -p "$(dirname "$desk")"
  cat >"$desk" <<EOF
[Desktop Entry]
Name=Obsidian
Exec=$HOME/.local/bin/Obsidian.AppImage %u
Type=Application
Categories=Office;
MimeType=x-scheme-handler/obsidian;
EOF
}

post_actual() {
  local desk="$HOME/.local/share/applications/actual.desktop"
  [ -f "$desk" ] && return 0
  mkdir -p "$(dirname "$desk")"
  cat >"$desk" <<EOF
[Desktop Entry]
Name=Actual Budget
Exec=$HOME/.local/bin/Actual.AppImage --no-sandbox %U
Type=Application
Categories=Office;Finance;
EOF
}

post_thunderbird() {
  # The release tarball unpacks to ~/.local/thunderbird; the command and a menu entry (mailto handler) are not in it.
  local app="$HOME/.local/thunderbird" desk="$HOME/.local/share/applications/thunderbird.desktop"
  mkdir -p "$HOME/.local/bin" "$(dirname "$desk")"
  [ -e "$HOME/.local/bin/thunderbird" ] || ln -s "$app/thunderbird" "$HOME/.local/bin/thunderbird"
  [ -f "$desk" ] && return 0
  cat >"$desk" <<EOF
[Desktop Entry]
Name=Thunderbird
Exec=$app/thunderbird %u
Icon=$app/chrome/icons/default/default256.png
Type=Application
Categories=Network;Email;
MimeType=x-scheme-handler/mailto;
EOF
}

post_zed() {
  # What Zed's own install.sh does after unpacking: the command on the PATH and a menu entry.
  local app="$HOME/.local/zed.app" desk="$HOME/.local/share/applications/dev.zed.Zed.desktop"
  mkdir -p "$HOME/.local/bin" "$(dirname "$desk")"
  [ -e "$HOME/.local/bin/zed" ] || ln -s "$app/bin/zed" "$HOME/.local/bin/zed"
  if [ ! -f "$desk" ]; then
    sed -e "s|Icon=zed|Icon=$app/share/icons/hicolor/512x512/apps/zed.png|" \
      -e "s|Exec=zed|Exec=$app/bin/zed|" -e "s|TryExec=zed|TryExec=$app/bin/zed|" \
      "$app/share/applications/dev.zed.Zed.desktop" >"$desk"
  fi
  # The HAI tasks, now that ~/.config/zed can exist; zed_tasks.py merges, so a rerun changes nothing.
  mkdir -p "$HOME/.config/zed"
  "$PY" "$HERE/zed_tasks.py"
}

post_anneal() {
  # The wheel this run unpacked, named by the plan's asset line (field 5 is its dest), not guessed from the folder.
  local dest
  dest="$(awk -F'\t' '$1 == "asset" && $2 == "anneal" {print $5}' <<<"$PLAN")"
  [ -n "$dest" ] || { bad "anneal: the plan names no wheel"; return 1; }
  command -v uv >/dev/null || { bad "anneal: uv is not on the PATH (install.sh needs it too)"; return 1; }
  # --force: levain's pipx link or an older uv install already owns ~/.local/bin/anneal-memory.
  uv tool install --quiet --force "$HOME/$dest"
  # levain's hooks run under its venv and fall back to its own anneal, which must not be older than the store.
  local levain="$HOME/.local/share/pipx/venvs/levain/bin/python"
  [ -e "$levain" ] || return 0
  uv pip install --quiet --no-deps --python "$levain" "$HOME/$dest"
}

post_polybar() {
  # Links, not copies: a tweak to the bar lands in the repo and reaches the other box.
  local dir="$HOME/.config/polybar" f desk="$HOME/.config/autostart/polybar.desktop"
  mkdir -p "$dir"
  for f in config.ini scripts; do
    if [ -e "$dir/$f" ] || [ -L "$dir/$f" ]; then note "$dir/$f already there — unchanged"; continue; fi
    ln -s "$HERE/polybar/$f" "$dir/$f"
    note "linked $dir/$f"
  done
  [ -f "$desk" ] && return 0
  mkdir -p "$(dirname "$desk")"
  cat >"$desk" <<'EOF'
[Desktop Entry]
Name=Polybar
Exec=polybar
Type=Application
EOF
}

post_cinny() {
  # The Messages addon installs Cinny itself (its pin, sha256 and bundle patch); this only asks it to.
  local dir="${PRONIS_REPOS:-${HAI_REPOS:-$(cd "$HERE/../.." && pwd)}}/hai-texting"
  [ -x "$dir/.venv/bin/python" ] || { bad "cinny: comes with the Messages addon; switch it on in the Marketplace"; return 1; }
  (cd "$dir" && .venv/bin/python -m hai_texting.cli matrix install-cinny) || { bad "cinny: hai-texting's install-cinny failed"; return 1; }
}

post_voice() {
  # voice's own environment, as install.sh's step 3 and git_sync's ENVIRONMENTS keep it;
  # 3.12 is install.sh's PYTHON_PIN (HAI_PYTHON here names an interpreter, not a version).
  local dir="${PRONIS_REPOS:-${HAI_REPOS:-$(cd "$HERE/../.." && pwd)}}/voice"
  [ -e "$dir" ] || dir="$(dirname "$dir")/hai-voice"
  command -v uv >/dev/null || { bad "voice: uv is not on the PATH (install.sh needs it too)"; return 1; }
  [ -f "$dir/pyproject.toml" ] || { bad "voice: no voice checkout at $dir"; return 1; }
  (cd "$dir" && UV_PROJECT_ENVIRONMENT=.venv-live uv sync --locked --inexact --quiet --python 3.12 --group live --group stt) \
    || { bad "voice: uv sync of $dir/.venv-live failed"; return 1; }
  # hai-wake.service belongs to the Voice addon: with it off the unit is not linked and this start fails harmlessly.
  if [ "${PRONIS_COMPANIONS_NO_SYSTEMD:-${HAI_COMPANIONS_NO_SYSTEMD:-0}}" != 1 ]; then systemctl --user start hai-wake.service || true; fi
}

# True when app $1 ships a zip and this box has no unzip (a minimal Ubuntu VM lacks it).
needs_unzip() {
  command -v unzip >/dev/null && return 1
  local a
  while IFS= read -r a; do
    fields "$a"
    [ "${F[0]}" = asset ] && [ "${F[1]}" = "$1" ] && [ "${F[5]}" = zip ] && return 0
  done <<<"$PLAN"
  return 1
}

# Download and verify every asset of app $1 first, so a bad one leaves nothing unpacked.
install_app() {
  local id="$1" line n=0 files=() rows=() got
  if needs_unzip "$id"; then
    bad "$id: unzip is missing, so nothing was downloaded; install it (sudo apt install unzip, or sudo pacman -S unzip) and run this again"
    return 1
  fi
  while IFS= read -r line; do
    fields "$line"
    [ "${F[0]}" = asset ] && [ "${F[1]}" = "$id" ] || continue
    n=$((n + 1))
    local file="$TMP/$id-$n"
    note "downloading ${F[2]}"
    progress download "$file" "$(size "${F[2]}")"
    auth "${F[2]}" | curl -K - -fL --retry 3 -sS -o "$file" "${F[2]}" || { bad "$id: download failed: ${F[2]}"; return 1; }
    progress verify
    got="$(sha256sum "$file" | cut -d' ' -f1)"
    if [ "$got" != "${F[3]}" ]; then
      bad "$id: sha256 of ${F[2]} is $got, pinned ${F[3]} — nothing unpacked"
      return 1
    fi
    files+=("$file"); rows+=("$line")
  done <<<"$PLAN"
  progress unpack
  for n in "${!files[@]}"; do
    fields "${rows[$n]}"
    unpack "${F[2]}" "${F[3]}" "${F[4]}" "${F[5]}" "${F[6]}" "${F[7]}" "${files[$n]}" || return 1
  done
  progress setup
  if declare -F "post_$id" >/dev/null; then "post_$id"; fi
}

if [ -z "$PLAN" ] && [ -n "$ONLY" ]; then echo "hai-companions: $ONLY is not ticked, or not a known app" >&2; exit 2; fi
if [ -z "$PLAN" ]; then echo "hai-companions: nothing ticked — tick apps on the cockpit's setup card, or: machine/install/companions.py choose <ids>"; exit 0; fi
[ "$DRY" = 1 ] && echo "hai-companions: DRY RUN — nothing is downloaded or written"
if [ "$DRY" = 0 ]; then mkdir -p "$CACHE"; TMP="$(mktemp -d "$CACHE/run.XXXXXX")"; fi

while IFS= read -r line; do
  fields "$line"
  [ "${F[0]}" = app ] || continue
  id="${F[1]}" label="${F[2]}" have="${F[3]}" version="${F[4]}"
  step "$label $version"
  CUR="$id"
  if [ "$have" = 1 ]; then note "already installed — unchanged"; continue; fi
  if grep -q "^cmd${TAB}$id${TAB}" <<<"$PLAN"; then
    echo "   $label needs sudo; run it yourself in a terminal:"
    sed -n "s/^cmd${TAB}$id${TAB}/     /p" <<<"$PLAN"
    if [ "$DRY" = 0 ] && declare -F "post_$id" >/dev/null; then "post_$id" || FAILED=1; fi
    progress done
  elif [ "$DRY" = 1 ]; then
    if needs_unzip "$id"; then note "would stop: unzip is missing (sudo apt install unzip, or sudo pacman -S unzip)"; fi
    while IFS= read -r a; do
      fields "$a"
      [ "${F[0]}" = asset ] && [ "${F[1]}" = "$id" ] || continue
      s="$(size "${F[2]}")"
      note "would download ${F[2]} (${s:-unknown} bytes) into ~/${F[4]}"
    done <<<"$PLAN"
  elif ! install_app "$id"; then
    FAILED=1
  else
    note "installed"
    progress done
  fi
done <<<"$PLAN"

echo
if [ "$FAILED" = 1 ]; then echo "hai-companions: finished with failures" >&2; exit 1; fi
echo "hai-companions: done"
