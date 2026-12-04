#!/bin/sh
# pre-push hook, linked by install.sh. Two checks:
# 1. hai-os's main takes only bug fixes; anything else comes by pull request (CONTRIBUTING.md).
# 2. On a box holding the publish rules (~/.config/hai/publish), a push to GitHub carries none of their values.
here=$(dirname "$(readlink -f "$0")")
py="$here/../../EvolveJarvis/.venv/bin/python"
refs=$(cat)
# The same hook guards the sidecars, which keep their own ways: the main rule holds only where this script is tracked.
if [ "$(git rev-parse --path-format=absolute --git-common-dir)" = \
     "$(env -u GIT_DIR -u GIT_WORK_TREE git -C "$here" rev-parse --path-format=absolute --git-common-dir)" ]; then
  printf '%s\n' "$refs" | "$py" "$here/publish_public.py" --check-main || exit 1
fi
[ -d "$HOME/.config/hai/publish" ] || exit 0
# Only GitHub holds the history as made; Forgejo, until the move, takes the private one the publish rewrites.
case "${2:-}" in https://github.com/*|git@github.com:*|ssh://git@github.com/*) ;; *) exit 0 ;; esac
printf '%s\n' "$refs" | "$py" "$here/publish_public.py" --check-push
