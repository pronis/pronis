#!/bin/sh
# Blocks an ExecStartPost until a dependency answers, so a wedged process
# fails the unit (Restart=on-failure then retries) instead of leaving a
# downstream service silently talking to a dead port — the concrete
# per-service health check PRD R12 asks for. "strict" requires a 2xx; "any"
# only requires the port to accept a connection and speak HTTP (for a
# WebSocket-only service that has no health path but still answers a plain
# GET with a 4xx).
set -eu
url="$1"
timeout_s="${2:-20}"
mode="${3:-strict}"

# Asked five times a second: a unit that starts on demand keeps a person waiting for this answer.
elapsed=0
while :; do
  if [ "$mode" = "strict" ]; then
    curl -fsS -o /dev/null "$url" 2>/dev/null && exit 0
  else
    curl -sS -o /dev/null "$url" 2>/dev/null && exit 0
  fi
  elapsed=$((elapsed + 1))
  if [ "$elapsed" -ge "$((timeout_s * 5))" ]; then
    echo "wait-healthy: $url not answering ($mode) after ${timeout_s}s" >&2
    exit 1
  fi
  sleep 0.2
done
