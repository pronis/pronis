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
# adds who asked it: surface's gpu.callers, the one copy the cockpit's GPU dot also reads
# (the ledger's `x-pronis-task` or principal, and the sockets that skip context). The
# backend idles out 90 s after its last request, so the last caller seen stays on the label
# until the holder leaves. Any other holder (a browser) is named alone: a caller, such as the
# embedder's on the integrated GPU, has nothing to do with it. A box without surface's venv
# shows the holder alone. A crashed driver answers "[GPU requires reset]" for the temperature.
py=$(dirname "$(readlink -f "$0")")/../../../../surface/.venv/bin/python
dev=$(ls -d /sys/bus/pci/drivers/nvidia/0000:* 2>/dev/null | head -1)
[ -n "$dev" ] || { echo; exec sleep infinity; }

callers() { "$py" -m surface.gpu 2>/dev/null; }

last=0 t=0 asked= crashed=
while :; do
  if [ "$(cat "$dev/power/runtime_status")" != active ]; then
    echo; sleep 2; continue
  fi
  who=$(find /proc/[0-9]*/fd -lname '/dev/nvidia*' 2>/dev/null | cut -d/ -f3 | sort -u |
        while read -r p; do cat "/proc/$p/comm" 2>/dev/null; done |
        grep -vx nvidia-smi | sort -u | paste -sd, -)
  case "$who" in
    *llama-server*)
      now_asking=$(callers)
      asked=${now_asking:-$asked}
      [ -n "$asked" ] && who="$who: $asked" ;;
    *) asked= ;;
  esac
  now=$(date +%s)
  if [ -n "$who" ] && [ $((now - last)) -ge 20 ]; then
    t=$(nvidia-smi --query-gpu=temperature.gpu --format=csv,noheader,nounits | head -1)
    last=$now
    crashed=
    case "$t" in
      *reset*|*Reset*) crashed=1 t=0 ;;
      ''|*[!0-9]*) t=0 ;;
    esac
  fi
  if [ -n "$crashed" ]; then
    echo "%{F#A54242}GPU crashed, reboot%{F-}"
  elif [ -z "$who" ]; then
    echo "%{F#707880}GPU on%{F-}"
  elif [ "${t:-0}" -ge "${1:-70}" ]; then
    echo "%{F#A54242}GPU ${t}° $who%{F-}"
  else
    echo "%{F#707880}GPU $who%{F-}"
  fi
  sleep 2
done
