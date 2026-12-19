#!/bin/sh
# The addon install hook (pronis machine/addons): the worker runs restic only from /usr/bin (routes.binary),
# and installing it needs sudo, so the installer names it beside the other system packages it cannot install.
# PRONIS_RESTIC exists for the test, which cannot remove the box's own restic.
[ -e "${PRONIS_RESTIC:-/usr/bin/restic}" ] && exit 0
echo "WARNING: restic is missing; Backup & Recovery cannot make a backup until it is installed"
echo "  sudo pacman -S restic"
echo "  sudo apt install restic"
echo "  sudo dnf install restic"
