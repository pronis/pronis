# Sourced by install.sh: the *Messages* choice (D.76). off (default) installs
# nothing; own runs this box's Matrix server; friend only records the choice
# until step P1b builds it. Needs install.sh's run/note/step/fail, DRY, REPOS.
MESSAGES_FILE="$HOME/.config/hai/messages"
# The networks to bridge (B5), space separated, checked by messages_choice.py.
BRIDGES_FILE="$HOME/.config/hai/bridges"

# MESSAGES_FLAG (from --messages) wins and is stored; with no flag the stored
# answer stands, and a missing or unreadable one means off.
messages_resolve() {
  MESSAGES="${MESSAGES_FLAG:-$(cat "$MESSAGES_FILE" 2>/dev/null || true)}"
  case "$MESSAGES" in off|own|friend) ;; *) MESSAGES=off ;; esac
  if [ "${BRIDGES_SET:-0}" = 1 ]; then BRIDGES="$BRIDGES_FLAG"; else BRIDGES="$(cat "$BRIDGES_FILE" 2>/dev/null || true)"; fi
}

# @jarvis (hai-surface jarvis_watch.py) is on only where the owner wrote `enabled = true`
# in jarvis.toml; a missing or unreadable file is off.
jarvis_enabled() {
  python3 -c 'import sys, tomllib; sys.exit(0 if tomllib.load(open(sys.argv[1], "rb")).get("enabled") is True else 1)' \
    "$HOME/.config/hai/jarvis.toml" 2>/dev/null
}

# Only under *own*, after the server is up. One that fails is told, never fatal.
bridges_install() {
  if [ "${BRIDGES_SET:-0}" = 1 ] && [ "$(cat "$BRIDGES_FILE" 2>/dev/null || true)" != "$BRIDGES" ]; then
    run "mkdir -p $HOME/.config/hai && printf '%s\\n' '$BRIDGES' > $BRIDGES_FILE"
  fi
  [ -n "$BRIDGES" ] || return 0
  failed=""
  for net in $BRIDGES; do
    case "$net" in *[!a-z0-9_]*) failed="$failed $net"; continue ;; esac
    if [ "$DRY" = 1 ]; then echo "   would: $matrix bridges enable $net"; continue; fi
    echo "   + $matrix bridges enable $net"
    sh -c "$matrix bridges enable $net" || failed="$failed $net"
  done
  [ -z "$failed" ] || note "bridge not enabled:$failed (see above); the rest are, re-run to retry"
}

messages_install() {
  step "5b/6  messages: $MESSAGES"
  if [ "$(cat "$MESSAGES_FILE" 2>/dev/null || true)" != "$MESSAGES" ]; then
    run "mkdir -p $HOME/.config/hai && printf '%s\\n' $MESSAGES > $MESSAGES_FILE"
  fi
  case "$MESSAGES" in
    off)
      note "off: no server installed, nothing joined. Turn it on: install.sh --messages own"
      return 0 ;;
    friend)
      note "an account on a friend's server is not built yet (step P1b); the choice is recorded, nothing installed"
      return 0 ;;
  esac
  matrix="$REPOS/hai-texting/.venv/bin/python -m hai_texting.cli matrix"
  run "$matrix install-binary"
  run "$matrix install-cinny"
  run "systemctl --user enable --now hai-cinny.service"
  run "systemctl --user enable --now hai-cinny-other.service"
  run "$matrix init"
  run "systemctl --user enable --now hai-tuwunel.service"
  run "$matrix owner"
  # The @jarvis reader syncs on a device of its own, so it never takes Cinny's room keys.
  if jarvis_enabled; then run "$matrix watch-token"; fi
  # Not run(): exit 3 means the one root step is still the owner's, which is a
  # note and not a failure; anything else is told the same way, never fatal.
  if [ "$DRY" = 1 ]; then
    echo "   would: $matrix federation   (prints the root step if tailscale needs it)"
    bridges_install
    return 0
  fi
  echo "   + $matrix federation"
  rc=0
  sh -c "$matrix federation" || rc=$?
  case "$rc" in
    0) ;;
    3) note "federation waits for that one root step; re-run this script after it" ;;
    *) note "federation was not published (see above); the server works locally, re-run to retry" ;;
  esac
  bridges_install
}
