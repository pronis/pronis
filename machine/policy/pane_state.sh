#!/bin/sh
# Marks the tmux pane this agent runs in as working, waiting or done, for the
# cockpit's tab row: hai-surface's terminal.py reads the pane option
# `@hai_state` back alongside the pane's title and draws it as a dot.
#
# The one writer of that option. Claude Code's hooks call it directly
# (claude_hooks.json); omp's call it through pane_state.js. Outside tmux there
# is no tab to mark, and a hook that fails must never stand in the agent's way,
# so every path exits 0.
[ -n "$TMUX_PANE" ] || exit 0
printf '%s %s %s\n' "$(date -Ins)" "$TMUX_PANE" "$1" >> "${HAI_PANE_STATE_LOG:-$HOME/.local/state/hai/pane_state.log}" 2>/dev/null
case "$1" in
  working|waiting|done) tmux set-option -p -t "$TMUX_PANE" @hai_state "$1" 2>/dev/null ;;
  # The conversation this pane is actually in, from the hook event on stdin.
  # Claude Code mints the id itself and a resume can come back under a new one
  # (a session it still considers running is resumed as a copy), so the id the
  # tab was launched with goes stale. terminal.py reads `@hai_session` back and
  # rewrites sessions.json with it, which is what keeps the tab resumable after
  # a reboot.
  session)
    id=$(sed -n 's/.*"session_id"[[:space:]]*:[[:space:]]*"\([0-9a-fA-F-]*\)".*/\1/p' | head -n 1)
    [ -n "$id" ] && tmux set-option -p -t "$TMUX_PANE" @hai_session "$id" 2>/dev/null
    ;;
esac
exit 0
