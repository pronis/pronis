#!/bin/sh
# Samples the orb page's web process once a minute beside what the display was doing, to catch
# what starts its memory growth (docs/memory-use.md, "Still open"). Run as a transient unit:
#   systemd-run --user --unit=hai-orbsample machine/scripts/orbsample.sh [minutes, default 1440]
# Columns: time, orb pid, orb MB (Pss+SwapPss), orb CPU ticks, enabled outputs, dpms, locked, idle.
out="${PRONIS_ORBSAMPLE_OUT:-${HAI_ORBSAMPLE_OUT:-$HOME/.local/state/pronis/orbsample.tsv}}"

orb() {  # the window's web process with none of the other pages' threads
  W=$(systemctl --user show hai-window -p MainPID --value)
  for c in $(ps -o pid= --ppid "$W" 2>/dev/null); do
    [ "$(cat /proc/$c/comm 2>/dev/null)" = WebKitWebProces ] || continue
    cat /proc/$c/task/*/comm 2>/dev/null | grep -qE 'ServiceWorker|JITWorker|CryptoQueue' && continue
    echo "$c"; return
  done
}

session=$(loginctl list-sessions --no-legend | awk -v u="$(id -un)" '$3==u && $0 ~ /seat/ {print $1; exit}')
for _ in $(seq "${1:-1440}"); do
  p=$(orb)
  mb=$( [ -n "$p" ] && awk '/^Pss:|^SwapPss:/{s+=$2}END{printf "%d", s/1024}' "/proc/$p/smaps_rollup" 2>/dev/null)
  ticks=$( [ -n "$p" ] && awk '{print $14+$15}' "/proc/$p/stat" 2>/dev/null)
  outs=$(kscreen-doctor -o 2>/dev/null | sed 's/\x1b\[[0-9;]*m//g' | grep -cE '^[[:space:]]+enabled')
  dpms=$(kscreen-doctor --dpms show 2>/dev/null | awk '{print $NF}' | tr '\n' ',')
  hints=$(loginctl show-session "$session" -p LockedHint -p IdleHint --value 2>/dev/null | tr '\n' ' ')
  printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\n' "$(date +%FT%T)" "${p:-none}" "${mb:-0}" "${ticks:-0}" "$outs" "${dpms%,}" "$hints" >> "$out"
  sleep 60
done
