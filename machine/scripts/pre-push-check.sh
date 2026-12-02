#!/bin/sh
# pre-push hook: refuse a push whose commits hold a value publish_public.py's rules name.
# A box without ~/.config/hai/publish (a friend's box) has nothing to check against.
[ -d "$HOME/.config/hai/publish" ] || exit 0
# Only GitHub holds the history as made; Forgejo, until the move, takes the private one the publish rewrites.
case "${2:-}" in https://github.com/*|git@github.com:*|ssh://git@github.com/*) ;; *) exit 0 ;; esac
here=$(dirname "$(readlink -f "$0")")
exec "$here/../../EvolveJarvis/.venv/bin/python" "$here/publish_public.py" --check-push
