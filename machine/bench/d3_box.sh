#!/bin/sh
# d3.1-nano runs its own downloaded Python (trust_remote_code): inside bwrap, no network, no home, only its files.
# usage: d3_box.sh CASES_JSON OUT_DIR [gpu]
# PRONIS_D3_HOME (default ~/.cache/pronis-routing) holds the model as d3.1-nano/ and a venv/ with torch and transformers.
set -eu
H=${PRONIS_D3_HOME:-$HOME/.cache/pronis-routing}; UVPY=$HOME/.local/share/uv/python
D=$(dirname "$(readlink -f "$0")")
G=""; [ "${3:-}" = gpu ] && for d in /dev/nvidia*; do if [ -e "$d" ]; then G="$G --dev-bind $d $d"; fi; done
exec bwrap --unshare-all --die-with-parent --new-session \
  --ro-bind /usr /usr --symlink usr/lib /lib --symlink usr/lib64 /lib64 --symlink usr/bin /bin --ro-bind /etc /etc \
  --ro-bind /sys /sys --proc /proc --dev /dev $G --tmpfs /tmp \
  --ro-bind "$UVPY" "$UVPY" --ro-bind "$H/venv" "$H/venv" --ro-bind "$H/d3.1-nano" /m \
  --ro-bind "$D/d3_sort.py" /d3_sort.py --ro-bind "$1" /cases.json --bind "$2" /out \
  --setenv HOME /tmp --setenv HF_HUB_OFFLINE 1 --setenv HF_HOME /tmp/hf \
  "$H/venv/bin/python" -I /d3_sort.py /m /cases.json /out/results.jsonl
