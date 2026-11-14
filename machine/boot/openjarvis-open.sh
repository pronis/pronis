#!/bin/sh
# openjarvis-open — start the engine if it is down, then open its web UI.
#
# The UI is the EvolveJarvis frontend, served by the engine at `/` from
# `src/openjarvis/server/static` (gitignored). It is built here, as the guest
# app's view with advanced pages on (VITE_GUEST_MODE=1), and rebuilt whenever
# the frontend's source changed since the last build, so it never lags the
# engine. The page gets the cockpit's token once through `?token=`. Backs the
# cockpit's `openjarvis` terminal entry (hai-surface/terminals.toml).
# Every run is in the journal: journalctl --user -t openjarvis-open
set -eu
. "$(dirname "$0")/journal-tee.sh"
journal_tee openjarvis-open
ENGINE="$(cd "$(dirname "$0")/../.." && pwd)/EvolveJarvis"
URL="${HAI_OPENJARVIS_URL:-http://127.0.0.1:8000}"

if ! curl -fs "$URL/health" >/dev/null 2>&1; then
  echo "engine down — starting hai-gateway.service"
  systemctl --user start hai-gateway.service
  i=0
  until curl -fs "$URL/health" >/dev/null 2>&1; do
    i=$((i + 1))
    [ "$i" -le 60 ] || { echo "engine did not answer $URL/health in 60s"; exit 1; }
    sleep 1
  done
fi
echo "engine up"

STATIC="$ENGINE/src/openjarvis/server/static"
STAMP="$STATIC/.built-from"
# the frontend's committed tree plus any uncommitted edit under it: either one changing means a rebuild
SOURCE="$(git -C "$ENGINE" rev-parse HEAD:frontend)$(git -C "$ENGINE" status --porcelain -- frontend/src frontend/index.html frontend/package.json | sha1sum | cut -c1-12)"
first=0
[ -f "$STATIC/index.html" ] || first=1
if [ "$first" = 1 ] || [ "$(cat "$STAMP" 2>/dev/null)" != "$SOURCE" ]; then
  echo "web UI missing or older than the frontend source — building it"
  # node_modules is not synced between boxes, so a box can lack it or hold one
  # older than the lockfile (a dependency added since); npm records the installed
  # tree in node_modules/.package-lock.json. The frontend's .npmrc is
  # engine-strict and asks for an npm newer than node ships
  NPM='npx -y npm@^11.19.0'
  (cd "$ENGINE/frontend" && { [ node_modules/.package-lock.json -nt package-lock.json ] || $NPM ci --no-audit --no-fund; } && VITE_GUEST_MODE=1 $NPM run build)
  printf '%s\n' "$SOURCE" > "$STAMP"
fi
if [ "$first" = 1 ]; then
  # the engine mounts the bundle at startup only; a rebuild over one it already serves needs no restart
  echo "restarting hai-gateway.service to serve it"
  systemctl --user restart hai-gateway.service
  i=0
  until curl -fs "$URL/health" >/dev/null 2>&1; do
    i=$((i + 1))
    [ "$i" -le 60 ] || { echo "engine did not come back in 60s"; exit 1; }
    sleep 1
  done
fi

# Foreground: the pane closes with this script and takes a backgrounded
# xdg-open with it before the browser has the request.
# The engine 401s every /v1 call without a token. The cockpit's own principal: an
# owner page that does not write long-term memory (only `surface` does).
TOKEN_FILE="${HAI_OPENJARVIS_TOKEN_FILE:-$HOME/.config/hai/tokens/cockpit}"
OPEN="$URL/"
[ -r "$TOKEN_FILE" ] && OPEN="$URL/?token=$(cat "$TOKEN_FILE")"
echo "opening $URL"
# The browser's own chatter stays out of the journal, and a browser it starts
# never holds the log open after this script ends.
xdg-open "$OPEN" >/dev/null 2>&1 || echo "xdg-open failed — open $URL by hand"
