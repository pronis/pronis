#!/bin/sh
# openjarvis-open — start the engine if it is down, then open its web UI.
#
# The UI is the EvolveJarvis frontend, served by the engine at `/` from
# `src/openjarvis/server/static` (gitignored). It is built here, as the guest
# app's view with advanced pages on (VITE_GUEST_MODE=1), and rebuilt whenever
# the frontend's source changed since the last build, so it never lags the
# engine. The page gets the cockpit's token once through `?token=`. Backs the
# cockpit's `openjarvis` terminal entry (surface/terminals.toml).
# Every run is in the journal: journalctl --user -t openjarvis-open
set -eu
. "$(dirname "$0")/journal-tee.sh"
journal_tee openjarvis-open
ENGINE="$(cd "$(dirname "$0")/../.." && pwd)/EvolveJarvis"
URL="${PRONIS_OPENJARVIS_URL:-${HAI_OPENJARVIS_URL:-http://127.0.0.1:8000}}"

# Any HTTP answer is the engine running: /health is 503 while no model answers
# (a box with its local model off), and `serve --allow-engine-down` serves the page then.
health() { curl -s -o /dev/null -w '%{http_code}' "$URL/health" 2>/dev/null || true; }
up() { [ "$(health)" != 000 ]; }

if ! up; then
  echo "engine down — starting pronis-gateway.service"
  systemctl --user start pronis-gateway.service
  i=0
  until up; do
    i=$((i + 1))
    [ "$i" -le 60 ] || { echo "engine did not answer $URL/health in 60s"; exit 1; }
    sleep 1
  done
fi
if [ "$(health)" = 503 ]; then
  echo "engine up, but its own model (any-local) does not answer: the page opens on the cockpit's pick if it is a shared or box model"
else
  echo "engine up"
fi

STATIC="$ENGINE/src/openjarvis/server/static"
STAMP="$STATIC/.built-from"
# the frontend's committed tree plus any uncommitted edit under it: either one changing means a rebuild
SOURCE="$(git -C "$ENGINE" rev-parse HEAD:frontend)$(git -C "$ENGINE" status --porcelain -- frontend/src frontend/index.html frontend/package.json | sha1sum | cut -c1-12)"
first=0
[ -f "$STATIC/index.html" ] || first=1
if [ "$first" = 1 ] || [ "$(cat "$STAMP" 2>/dev/null)" != "$SOURCE" ]; then
  echo "web UI missing or older than the frontend source — building it"
  command -v npx >/dev/null 2>&1 || { echo "cannot build the web UI: node is missing (sudo apt install nodejs npm, or sudo pacman -S nodejs npm)"; exit 1; }
  # the frontend's engines.node is newer than some distros' nodejs (Ubuntu 24.04: 18); use nvm/mise/fnm's when PATH's is too old
  NODE_BIN="$("$(dirname "$0")/modern-node.sh")" || { echo "cannot build the web UI: node $(node -v) is older than the frontend's engines.node (engine/frontend/package.json); install a newer one without sudo: nvm install --lts"; exit 1; }
  PATH="$NODE_BIN:$PATH"
  # node_modules is not synced between boxes, so a box can lack it or hold one
  # older than the lockfile (a dependency added since); npm records the installed
  # tree in node_modules/.package-lock.json. The frontend's .npmrc is
  # engine-strict and asks for an npm newer than node ships
  NPM='npx -y npm@^11.19.0'
  # a good build prints its chunk-size and PWA warnings every time and they are upstream's; only a failed one is shown
  BUILD_LOG="$(mktemp)"
  if ! (cd "$ENGINE/frontend" && { [ node_modules/.package-lock.json -nt package-lock.json ] || $NPM ci --no-audit --no-fund; } && VITE_GUEST_MODE=1 $NPM run build) >"$BUILD_LOG" 2>&1; then
    cat "$BUILD_LOG"; rm -f "$BUILD_LOG"; echo "web UI build failed"; exit 1
  fi
  rm -f "$BUILD_LOG"
  echo "web UI built"
  printf '%s\n' "$SOURCE" > "$STAMP"
fi
if [ "$first" = 1 ]; then
  # the engine mounts the bundle at startup only; a rebuild over one it already serves needs no restart
  echo "restarting pronis-gateway.service to serve it"
  systemctl --user restart pronis-gateway.service
  i=0
  until up; do
    i=$((i + 1))
    [ "$i" -le 60 ] || { echo "engine did not come back in 60s"; exit 1; }
    sleep 1
  done
fi

# Foreground: the pane closes with this script and takes a backgrounded
# xdg-open with it before the browser has the request.
# The engine 401s every /v1 call without a token. The cockpit's own principal: an
# owner page that does not write long-term memory (only `surface` does).
TOKEN_FILE="${PRONIS_OPENJARVIS_TOKEN_FILE:-${HAI_OPENJARVIS_TOKEN_FILE:-$HOME/.config/pronis/tokens/cockpit}}"
OPEN="$URL/"
# The page opens on the model the cockpit picked; the engine's own default is `any-local`,
# which another box's model never is. Only a pick the engine routes: a `tier:` or `cloud:` one
# answers through coder.py or context instead.
PICK="$(python3 -c 'import json, sys
try: print(json.load(open(sys.argv[1])).get("model", ""))
except (OSError, ValueError, AttributeError): pass' "${XDG_STATE_HOME:-$HOME/.local/state}/pronis/surface/model.json" 2>/dev/null || true)"
case "$PICK" in shared/*|box/*) case "$PICK" in *[!A-Za-z0-9._/:-]*) PICK="" ;; esac ;; *) PICK="" ;; esac
MODEL="${PICK:+&model=$PICK}"
if [ -r "$TOKEN_FILE" ]; then
  TOKEN="$(cat "$TOKEN_FILE")"
  case "$TOKEN$URL" in *[\"\'\<\>\\]*) echo "token or URL holds a quote or bracket — not writing it into a page"; exit 1 ;; esac
  # A command line is readable by every local process and lands in crash reports
  # (a Brave crash report carried this token, 2026-11-13), so the browser gets a
  # user-only page that hands the URL over; printf is a shell builtin, so the token
  # never reaches an argv. A snap or flatpak browser cannot read the runtime dir,
  # so it alone still gets the token in its URL.
  HANDLER="$(xdg-mime query default text/html 2>/dev/null || true)"
  CONFINED=0
  for d in "${XDG_DATA_HOME:-$HOME/.local/share}" $(printf '%s' "${XDG_DATA_DIRS:-/usr/local/share:/usr/share}" | tr : ' '); do
    [ -n "$HANDLER" ] && [ -f "$d/applications/$HANDLER" ] || continue
    grep -qE '^Exec=.*(/snap/|snap run|flatpak)' "$d/applications/$HANDLER" && CONFINED=1
    break
  done
  if [ "$CONFINED" = 0 ] && [ -d "${XDG_RUNTIME_DIR:-}" ]; then
    OPEN="$XDG_RUNTIME_DIR/hai/openjarvis-open.html"
    (umask 077 && mkdir -p "$XDG_RUNTIME_DIR/hai" && printf '<!doctype html><script>location.replace("%s/?token=%s%s")</script>\n' "$URL" "$TOKEN" "$MODEL" >"$OPEN")
  else
    OPEN="$URL/?token=$TOKEN$MODEL"
  fi
fi
echo "opening $URL"
# The browser's own chatter stays out of the journal, and a browser it starts
# never holds the log open after this script ends.
xdg-open "$OPEN" >/dev/null 2>&1 || echo "xdg-open failed — open $URL by hand"
