#!/bin/sh
# Mints the key both llama-server units ask of every caller (--api-key-file), once.
# Without it the model answered any local process and any web page the owner
# opened (it reflects every Origin with credentials), around hai-context's caps
# and ledger. The units run this as ExecStartPre because git_sync updates the
# symlinked units before install.sh is re-run, and a unit naming a key nobody
# minted would never start. Callers read the same file per request:
# hai-context (config.backend_key), hai-surface gpu.py, machine/evals/endpoint.py.
set -eu
key="${PRONIS_LLAMA_KEY_FILE:-${HAI_LLAMA_KEY_FILE:-$HOME/.config/pronis/credentials/llama}}"
[ -s "$key" ] && exit 0
umask 077
mkdir -p "$(dirname "$key")"
# Written under umask 077 and renamed, so the file is never briefly readable or half-written.
od -An -tx1 -N32 /dev/urandom | tr -d ' \n' >"$key.tmp"
mv "$key.tmp" "$key"
echo "llama-key: minted $key" >&2
