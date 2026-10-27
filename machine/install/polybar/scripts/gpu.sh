#!/bin/sh
# NVIDIA card for polybar: nothing while it is runtime-suspended, "GPU on" while it is
# awake (it then draws ~6 W idle), the temperature in red from $1 °C (default 70).
# runtime_status is read from sysfs, which never wakes the card; nvidia-smi does, and
# keeps it awake for a few seconds, so it runs only when the card is already up and the
# module interval stays well above that (5 s polling kept it awake, 2026-10-07).
# Runs as a tail module (one loop, not a process per tick). While the card is up, the label
# names whoever holds /dev/nvidia* (an fd scan of /proc, which never touches the card), and
# nvidia-smi runs only while such a holder exists, at most every 20 s: with no holder the
# card is only waking or suspending, and asking would hold it up for ~17 s (2026-10-16).
# The holder is usually llama-server, which says nothing about why it is up, so the label
# adds who asked it. Calls through hai-context (:18701) are read from its exchange ledger:
# the `x-hai-task` a caller sent (morning, inbox, research, a scheduler job's id), else its
# principal, for every local call in the last 100 s, so a call shorter than this loop's
# 2 s tick is still named. Callers of the backend or the embedder (:18703, :18706) that
# skip hai-context are named from their sockets: a scheduler job by its id, a HAI unit by
# its name, anything else by its command. The backend idles out 90 s after its last
# request, so the last caller seen stays on the label until the holder leaves.
ledger=${HAI_CONTEXT_DB:-$HOME/.local/share/hai/context/transcripts.sqlite3}
dev=$(ls -d /sys/bus/pci/drivers/nvidia/0000:* 2>/dev/null | head -1)
[ -n "$dev" ] || { echo; exec sleep infinity; }

name() {
  job=$(tr '\0' '\n' < "/proc/$1/environ" 2>/dev/null | sed -n 's/^HAI_RUNNER_JOB=//p')
  [ -n "$job" ] && { echo "$job"; return; }
  unit=$(tail -1 "/proc/$1/cgroup" 2>/dev/null | sed 's|.*/||')
  case $unit in
    # Its own work: it counts a request's tokens on the backend before the exchange is
    # recorded, and that count is what wakes a sleeping backend (~40 s of load, 2026-10-27).
    hai-context.service) echo context ;;
    hai-*.service) unit=${unit#hai-}; echo "${unit%.service}" ;;
    *) cat "/proc/$1/comm" 2>/dev/null ;;
  esac
}

callers() {
  {
    # The last 20 rows bound the scan: the ledger holds every exchange ever recorded.
    sqlite3 -readonly "$ledger" "SELECT DISTINCT coalesce(json_extract(request_headers,
      '\$.\"x-hai-task\"'), principal, '?') FROM exchanges
      WHERE id > (SELECT max(id) - 20 FROM exchanges) AND upstream LIKE 'http://127.0.0.1:%'
      AND coalesce(finished_at, started_at) > strftime('%Y-%m-%dT%H:%M:%S', 'now', '-100 seconds')" \
      2>/dev/null
    ss -tnpH state established '( dport = :18703 or dport = :18706 )' |
      grep -o 'pid=[0-9]*' | cut -d= -f2 | sort -u |
      while read -r p; do name "$p"; done
  } | sort -u | paste -sd, -
}

last=0 t=0 asked=
while :; do
  if [ "$(cat "$dev/power/runtime_status")" != active ]; then
    echo; sleep 2; continue
  fi
  who=$(find /proc/[0-9]*/fd -lname '/dev/nvidia*' 2>/dev/null | cut -d/ -f3 | sort -u |
        while read -r p; do cat "/proc/$p/comm" 2>/dev/null; done |
        grep -vx nvidia-smi | sort -u | paste -sd, -)
  if [ -z "$who" ]; then
    asked=
  else
    now_asking=$(callers)
    asked=${now_asking:-$asked}
    [ -n "$asked" ] && who="$who: $asked"
  fi
  now=$(date +%s)
  if [ -n "$who" ] && [ $((now - last)) -ge 20 ]; then
    t=$(nvidia-smi --query-gpu=temperature.gpu --format=csv,noheader,nounits | head -1)
    last=$now
  fi
  if [ -z "$who" ]; then
    echo "%{F#707880}GPU on%{F-}"
  elif [ "${t:-0}" -ge "${1:-70}" ]; then
    echo "%{F#A54242}GPU ${t}° $who%{F-}"
  else
    echo "%{F#707880}GPU $who%{F-}"
  fi
  sleep 2
done
