#!/bin/sh
# The wired uplink for polybar: the interface traffic to the internet leaves by.
# internal/network's interface-type=wired takes the first wired NIC it finds, which can be
# a point-to-point USB link (a model box) rather than the LAN, so the route decides here.
# Prints nothing while Wi-Fi carries the route (the wlan module shows that) and "offline"
# with no route at all.
route=$(ip -4 route get 1.1.1.1 2>/dev/null) || { echo "%{F#707880}offline"; exit; }
dev=$(echo "$route" | awk '{ for (i = 1; i < NF; i++) if ($i == "dev") print $(i + 1) }')
src=$(echo "$route" | awk '{ for (i = 1; i < NF; i++) if ($i == "src") print $(i + 1) }')
if [ -d "/sys/class/net/$dev/wireless" ]; then
  echo
else
  echo "%{F#F0C674}$dev%{F-} $src"
fi
