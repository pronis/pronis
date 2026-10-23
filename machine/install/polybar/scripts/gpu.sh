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
dev=$(ls -d /sys/bus/pci/drivers/nvidia/0000:* 2>/dev/null | head -1)
[ -n "$dev" ] || { echo; exec sleep infinity; }
last=0 t=0
while :; do
  if [ "$(cat "$dev/power/runtime_status")" != active ]; then
    echo; sleep 2; continue
  fi
  who=$(find /proc/[0-9]*/fd -lname '/dev/nvidia*' 2>/dev/null | cut -d/ -f3 | sort -u |
        while read -r p; do cat "/proc/$p/comm" 2>/dev/null; done |
        grep -vx nvidia-smi | sort -u | paste -sd, -)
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
