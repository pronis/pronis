# Sourced by install.sh: the *Messages* choice (D.76). off (default) installs
# nothing; own runs this box's Matrix server; friend only records the choice
# until step P1b builds it. Needs install.sh's run/note/step/fail, DRY, REPOS.
MESSAGES_FILE="$HOME/.config/hai/messages"

# MESSAGES_FLAG (from --messages) wins and is stored; with no flag the stored
# answer stands, and a missing or unreadable one means off.
messages_resolve() {
  MESSAGES="${MESSAGES_FLAG:-$(cat "$MESSAGES_FILE" 2>/dev/null || true)}"
  case "$MESSAGES" in off|own|friend) ;; *) MESSAGES=off ;; esac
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
  run "$matrix init"
  run "systemctl --user enable --now hai-tuwunel.service"
  run "$matrix owner"
  # Not run(): exit 3 means the one root step is still the owner's, which is a
  # note and not a failure; anything else is told the same way, never fatal.
  if [ "$DRY" = 1 ]; then
    echo "   would: $matrix federation   (prints the root step if tailscale needs it)"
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
}
