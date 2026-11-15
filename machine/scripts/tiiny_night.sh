#!/bin/sh
# Bench the Tiiny all night: one round per model in turn, each round a fresh plan (lane and
# coder-only variants over TASKSET), run by tiiny_cell.py, until STOP_AT (local HH:MM) or a
# file named `stop` appears in DIR.
# Usage: tiiny_night.sh DIR TASKSET STOP_AT MODEL [MODEL...]
# Run it as a user unit so it outlives the terminal:
#   systemd-run --user --unit tiiny-night sh machine/scripts/tiiny_night.sh DIR TASKSET 07:00 Qwen/A Qwen/B
# Before each round it waits until the Tiiny answers (401 or 200), the gate is up and nobody
# but the bench (principal `gateway`) has used the Tiiny for 5 minutes (CLAUDE.md: a model box
# waits for the owner and peers).
set -u
DIR=$1; TASKSET=$(realpath "$2"); STOP_AT=$3; shift 3
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
DB=$HOME/.local/share/hai/context/transcripts.sqlite3
BOX=$(cd "$ROOT/machine/scripts" && "$ROOT/EvolveJarvis/.venv/bin/python" -c 'import tiiny_probe; print(tiiny_probe.read_box("tiiny")[0].rstrip("/"))')
mkdir -p "$DIR"
late() { [ "$(date +%H%M)" -ge "$(echo "$STOP_AT" | tr -d :)" ] && [ "$(date +%H)" -lt 12 ]; }
round=0
while true; do
  for model in "$@"; do
    [ -e "$DIR/stop" ] && { echo "stop file, ending $(date +%T)"; exit 0; }
    late && { echo "past $STOP_AT, ending $(date +%T)"; exit 0; }
    round=$((round + 1))
    tag=$(echo "$model" | tr '/.' '--')
    cell="$DIR/r$(printf %02d $round)-$tag"
    mkdir -p "$cell"
    cat > "$cell/plan.toml" <<EOF
# tiiny_night round $round: $model, lane against the bare coder agent.
[plan]
name = "tiiny-night-r$round-$tag-$(date +%F)"
taskset = "$TASKSET"
results = "results.jsonl"
repeats = 1
self_comparison = false

[variants.lane-nosetup]
lane = { planner = "any-local", coder = "any-local", setup = false }

[variants.coder-only]
agent = "any-local"
baseline = "lane-nosetup"
EOF
    start=$(date +%s)
    while true; do
      code=$(curl -s -o /dev/null -w '%{http_code}' -m 5 "$BOX/api/v1/models/")
      gate=$(curl -s -o /dev/null -w '%{http_code}' -m 5 http://127.0.0.1:8000/livez)
      last=$(sqlite3 -readonly "$DB" "select max(started_at) from exchanges where upstream like '$BOX/%' and principal != 'gateway'")
      age=$(( $(date -u +%s) - $(date -u -d "${last%%.*}" +%s) ))
      # an earlier one-off bench (unit tiiny-*-bench) also runs as `gateway`
      other=$(systemctl --user list-units --state=active --no-legend 'tiiny-*-bench*' | wc -l)
      if [ "$other" = 0 ] && { [ "$code" = 401 ] || [ "$code" = 200 ]; } && [ "$gate" = 200 ] && [ "$age" -ge 300 ]; then break; fi
      [ $(( $(date +%s) - start )) -ge 7200 ] && { echo "gave up waiting at $(date +%T): tiiny $code, gate $gate"; exit 3; }
      sleep 30
    done
    echo "round $round $model starting $(date +%T)"
    (cd "$ROOT" && EvolveJarvis/.venv/bin/python machine/scripts/tiiny_cell.py "$model" "$cell/plan.toml") > "$cell/run.log" 2>&1
    echo "round $round $model exit $? at $(date +%T)"
  done
done
