#!/bin/sh
# Reads `gdbus monitor` lines for logind and restarts every loaded Matrix bridge
# when the box wakes from sleep. After a 37-minute suspend on 2026-10-23 the
# Signal bridge kept failing its websocket ping and delivered nothing until a
# restart, so a wake is treated as a reconnect the bridges cannot be trusted to
# make on their own. The glob only matches loaded instances, so a network the
# owner never enabled is not started; --no-block lets each instance's own
# ExecStartPre wait for the network to come back.
while read -r line; do
  case "$line" in
    *PrepareForSleep*false*)
      echo "bridges-resume: woke from sleep, restarting the bridges"
      systemctl --user restart --no-block 'hai-bridge@*.service' ;;
  esac
done
