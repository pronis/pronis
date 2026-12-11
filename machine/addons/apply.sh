#!/bin/sh
# Finish an addon change made in the marketplace: clone what is enabled but missing, write the
# generated files and link the units, then offer the one restart that makes the engine load it.
#
#   machine/addons/apply.sh
#
# Only the gateway needs the restart: the engine plugins and the gateway's PYTHONPATH are read
# when it starts. The cockpit reads panels per request (a few seconds cached) and the background
# runner reads the jobs files per run, so hai-surface keeps running. Idempotent: every step is
# safe to repeat, and an answer other than y leaves the restart for the owner.
set -eu

HERE="$(cd "$(dirname "$0")" && pwd)"
PY="${PRONIS_PYTHON:-${HAI_PYTHON:-python3}}"

"$PY" "$HERE/addons.py" clone
"$PY" "$HERE/addons.py" apply

printf 'Restart hai-gateway now so the engine loads the change? [y/N] '
answer=""
read -r answer || true
case "$answer" in
  y|Y|yes|YES) systemctl --user restart pronis-gateway.service && echo "hai-gateway restarted." ;;
  *) echo "Not restarted: run 'systemctl --user restart pronis-gateway.service' when ready." ;;
esac
