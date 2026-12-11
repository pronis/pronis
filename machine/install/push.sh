# Sourced by install.sh: the phone push channel (D.128 amendment, 2026-11-14).
# --push on runs ntfy in Docker on loopback, published to the tailnet by
# `tailscale serve`, with one account for the owner; off (default) installs
# nothing. The choice is stored in ~/.config/pronis/push and kept by a re-run.
# Needs install.sh's run/note/step, DRY, HERE.
NTFY_TAG="${PRONIS_NTFY_TAG:-${HAI_NTFY_TAG:-v2.33.1}}"
NTFY_PORT="${PRONIS_NTFY_PORT:-${HAI_NTFY_PORT:-18712}}"

push_resolve() {
  # Under install.sh's $CFG, so it follows the folder move (box_folders).
  PUSH_FILE="$CFG/push"
  NTFY_DIR="$CFG/ntfy"
  # What notify-mail.sh reads: where to publish, the topic and the publishing token.
  PUSH_ENV="$CFG/push.env"
  PUSH="${PUSH_FLAG:-$(cat "$PUSH_FILE" 2>/dev/null || true)}"
  case "$PUSH" in on|off) ;; *) PUSH=off ;; esac
}

push_install() {
  echo
  note "push — ntfy on 127.0.0.1:$NTFY_PORT, tailnet https :$NTFY_PORT: $PUSH"
  if [ -n "${PUSH_FLAG:-}" ] && [ "$(cat "$PUSH_FILE" 2>/dev/null || true)" != "$PUSH" ]; then
    run "mkdir -p $HOME/.config/hai && printf '%s\\n' $PUSH > $PUSH_FILE"
  fi
  if [ "$PUSH" != on ]; then
    # Only an explicit --push off tears down; a box that never turned it on probes nothing.
    [ "${PUSH_FLAG:-}" = off ] || return 0
    # Stop publishing, so notify-mail.sh goes back to mail alone.
    if [ -e "$PUSH_ENV" ]; then run "rm -f $PUSH_ENV"; fi
    if command -v docker >/dev/null 2>&1; then
      for _name in ntfy hai-ntfy; do have_container "$_name" && run "docker rm -f $_name"; done
    fi
    return 0
  fi
  if ! command -v docker >/dev/null 2>&1 || ! docker info >/dev/null 2>&1; then
    note "WARNING: docker is missing or not reachable by this user; push stays off and alerts go by mail"
    return 0
  fi
  [ -s "$NTFY_DIR/owner.env" ] \
    || run "umask 077 && mkdir -p $NTFY_DIR/data && python3 -c 'import secrets;print(\"NTFY_PASSWORD=\" + secrets.token_urlsafe(18))' > $NTFY_DIR/owner.env"
  WANT="$({ cat "$HERE/ntfy/server.yml"; echo "$NTFY_TAG $NTFY_PORT"; } | sha256sum | cut -d' ' -f1)"
  # The account and its tokens live in the data folder, which the new container mounts as the old one did.
  swap_container hai-ntfy ntfy ntfy.settings "$WANT" "$NTFY_DIR/data" \
    "docker exec ntfy ntfy user list" \
    "docker run -d --name ntfy --restart unless-stopped --label ntfy.settings=$WANT --log-driver none --user $(id -u):$(id -g) --cap-drop ALL --security-opt no-new-privileges -v $HERE/ntfy/server.yml:/etc/ntfy/server.yml:ro -v $NTFY_DIR/data:/var/lib/ntfy -p 127.0.0.1:$NTFY_PORT:8080 binwiederhier/ntfy:$NTFY_TAG serve" || true
  # The name that serves now: the plain one, or the old one when the new one did not answer (D.195).
  NTFY_NAME=ntfy
  [ "$DRY" = 1 ] || have_container ntfy || NTFY_NAME=hai-ntfy
  [ "$DRY" = 1 ] && { echo "   would: add the ntfy account owner, its topic and a publishing token to $PUSH_ENV"; push_publish; return 0; }
  for _ in 1 2 3 4 5 6 7 8 9 10; do docker exec $NTFY_NAME ntfy user list >/dev/null 2>&1 && break; sleep 1; done
  docker exec $NTFY_NAME ntfy user list 2>&1 | grep -q '^user owner ' \
    || run "docker exec --env-file $NTFY_DIR/owner.env $NTFY_NAME ntfy user add owner >/dev/null"
  # The topic name is random so it is not guessable, and it is not a secret: the account is.
  [ -s "$NTFY_DIR/topic" ] \
    || run "python3 -c 'import secrets;print(\"hai-\" + secrets.token_hex(6))' > $NTFY_DIR/topic"
  topic="$(cat "$NTFY_DIR/topic")"
  run "docker exec $NTFY_NAME ntfy access owner $topic rw >/dev/null"
  if ! grep -q '^NTFY_TOKEN=tk_' "$PUSH_ENV" 2>/dev/null; then
    # The token goes straight from ntfy into the 0600 file, never to the terminal.
    run "umask 077 && docker exec $NTFY_NAME ntfy token add owner 2>&1 | grep -o 'tk_[a-z0-9]*' | sed 's/^/NTFY_TOKEN=/' > $PUSH_ENV.new && grep -q tk_ $PUSH_ENV.new && printf 'NTFY_URL=http://127.0.0.1:%s\\nNTFY_TOPIC=%s\\n' $NTFY_PORT $topic >> $PUSH_ENV.new && mv $PUSH_ENV.new $PUSH_ENV"
  fi
  push_publish
  note "on the phone: the ntfy app (F-Droid), server https://$(tailscale status --json 2>/dev/null | python3 -c 'import json,sys;print(json.load(sys.stdin)["Self"]["DNSName"].rstrip("."))' 2>/dev/null || echo '<this box>.ts.net'):$NTFY_PORT,"
  note "  topic $topic, user owner, password in $NTFY_DIR/owner.env (docs/talk.md, 'Being told when an approval waits')"
}

# Same rule as the guest door: tailnet only, never funnel.
push_publish() {
  if ! command -v tailscale >/dev/null 2>&1; then
    note "tailscale is not installed — push reaches only this box"
  elif tailscale serve status --json 2>/dev/null | grep -q "\"Proxy\": \"http://127.0.0.1:$NTFY_PORT\""; then
    note "ntfy already published to the tailnet — unchanged"
  elif [ "$DRY" = 1 ]; then
    echo "   would: tailscale serve --bg --https=$NTFY_PORT http://127.0.0.1:$NTFY_PORT"
  elif tailscale serve --bg --https="$NTFY_PORT" "http://127.0.0.1:$NTFY_PORT" >/dev/null 2>&1; then
    note "ntfy published to the tailnet"
  else
    note "WARNING: tailscale serve refused — the phone cannot reach push until it is published."
    note "  sudo tailscale set --operator=\$USER   then re-run this installer"
  fi
}
