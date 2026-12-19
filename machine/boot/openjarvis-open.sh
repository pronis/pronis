#!/bin/sh
# openjarvis-open — start the engine if it is down, then open its web UI.
#
# The UI is the EvolveJarvis frontend, served by the engine at `/` from
# `src/openjarvis/server/static` (gitignored). build-webui.sh builds it, as the
# guest app's view with advanced pages on (VITE_GUEST_MODE=1), and rebuilds it
# whenever the frontend's source changed since the last build, so it never lags
# the engine. The page gets the cockpit's token once through `?token=`. Backs the
# cockpit's `openjarvis` terminal entry (surface/terminals.toml).
# Every run is in the journal: journalctl --user -t openjarvis-open
set -eu
. "$(dirname "$0")/journal-tee.sh"
journal_tee openjarvis-open
ENGINE="$(cd "$(dirname "$0")/../.." && pwd)/EvolveJarvis"
URL="${PRONIS_OPENJARVIS_URL:-http://127.0.0.1:8000}"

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
first=0
[ -f "$STATIC/index.html" ] || first=1
"$(dirname "$0")/build-webui.sh" "$STATIC" VITE_GUEST_MODE=1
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
TOKEN_FILE="${PRONIS_OPENJARVIS_TOKEN_FILE:-$HOME/.config/pronis/tokens/cockpit}"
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
    OPEN="$XDG_RUNTIME_DIR/pronis/openjarvis-open.html"
    (umask 077 && mkdir -p "$XDG_RUNTIME_DIR/pronis" && printf '<!doctype html><script>location.replace("%s/?token=%s%s")</script>\n' "$URL" "$TOKEN" "$MODEL" >"$OPEN")
  else
    OPEN="$URL/?token=$TOKEN$MODEL"
  fi
fi
echo "opening $URL"
# The browser's own chatter stays out of the journal, and a browser it starts
# never holds the log open after this script ends.
xdg-open "$OPEN" >/dev/null 2>&1 || echo "xdg-open failed — open $URL by hand"
