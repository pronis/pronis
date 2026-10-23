#!/bin/sh
# Machine power draw for polybar.
# On battery: the gauge's voltage x current, which sees the whole machine (CPU, GPU,
# screen, Wi-Fi). On mains the gauge reads 0, so it falls back to Intel's psys RAPL
# domain (intel-rapl:1, platform power as the firmware meters it), averaged over 1 s;
# reading it needs the udev rule that makes energy_uj world-readable (root-only by
# default). Without that rule mains prints "AC".
bat=/sys/class/power_supply/BAT1
if [ "$(cat $bat/status)" = Discharging ]; then
  awk -v v="$(cat $bat/voltage_now)" -v i="$(cat $bat/current_now)" 'BEGIN { printf "%.1fW\n", v * i / 1e12 }'
  exit
fi
psys=/sys/class/powercap/intel-rapl:1
if ! a=$(cat $psys/energy_uj 2>/dev/null); then
  echo AC
  exit
fi
sleep 1
b=$(cat $psys/energy_uj)
# The counter wraps at max_energy_range_uj.
awk -v a="$a" -v b="$b" -v max="$(cat $psys/max_energy_range_uj)" \
  'BEGIN { d = b - a; if (d < 0) d += max; printf "%.1fW\n", d / 1e6 }'
