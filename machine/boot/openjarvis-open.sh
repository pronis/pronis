#!/bin/sh
# openjarvis-open — start the engine if it is down, then open its web UI.
#
# The UI is the EvolveJarvis frontend, served by the engine at `/` from
# `src/openjarvis/server/static` (gitignored). A checkout that never built it
# answers 404 there, so this builds it once. Backs the cockpit's `openjarvis`
# terminal entry (hai-surface/terminals.toml).
set -eu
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

if [ ! -f "$ENGINE/src/openjarvis/server/static/index.html" ]; then
  echo "web UI not built — building it once"
  # node_modules is not synced between boxes, so a box can have neither; the
  # frontend's .npmrc is engine-strict and asks for an npm newer than node ships
  NPM='npx -y npm@^11.19.0'
  (cd "$ENGINE/frontend" && { [ -d node_modules ] || $NPM ci --no-audit --no-fund; } && $NPM run build)
  # the engine mounts the bundle at startup only, so a running one never sees it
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
echo "opening $URL"
xdg-open "$URL" || echo "xdg-open failed — open $URL by hand"
