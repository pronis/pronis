#!/bin/sh
# Current Plasma activity name for polybar (tail module). Prints once, then again on each
# CurrentActivityChanged signal, so it costs nothing between switches. Prints nothing where
# no KDE ActivityManager runs, which hides the module.
svc=org.kde.ActivityManager
obj=/ActivityManager/Activities
name() {
  id=$(qdbus6 $svc $obj CurrentActivity 2>/dev/null) && qdbus6 $svc $obj ActivityName "$id" 2>/dev/null || echo
}
name
dbus-monitor --session "type='signal',interface='org.kde.ActivityManager.Activities',member='CurrentActivityChanged'" 2>/dev/null |
  while read -r line; do
    case $line in *member=CurrentActivityChanged*) name ;; esac
  done
