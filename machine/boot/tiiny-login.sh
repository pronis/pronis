#!/bin/sh
# Unlocks a locked Tiiny with the login its CLI already stores. After every power-on the box
# keeps its data encrypted and answers 502 until `tiiny login` runs; with a stored login that
# needs no password (the CLI calls /api/v1/account/unlock_with_auth_key), so nothing waits on
# the owner typing it (seen 2026-11-14: the box stayed locked until he ran it by hand).
# Run by pronis-tiiny-login.timer. Never types a password: without a stored login it does
# nothing, and stdin is /dev/null, so a password prompt fails instead of counting a wrong try
# (three lock the box out).
set -u
TIINY="${PRONIS_TIINY_CLI:-${HAI_TIINY_CLI:-$HOME/.local/tiiny/bin/tiiny}}"
CONF="${PRONIS_TIINY_CONFIG:-${HAI_TIINY_CONFIG:-$HOME/.local/tiiny/config.json}}"
[ -x "$TIINY" ] || exit 0
grep -q '"authKey": *"[^"]' "$CONF" 2>/dev/null || exit 0
# "Device locked" is also what the CLI prints while the box is still booting (it reads 502
# either way); a login then answers "Already logged in" and changes nothing.
case "$(timeout 20 "$TIINY" status </dev/null 2>&1)" in
  *"Device locked"*)
    echo "tiiny-login: the box is locked, unlocking it with the stored login"
    timeout 60 "$TIINY" login </dev/null ;;
esac
exit 0
