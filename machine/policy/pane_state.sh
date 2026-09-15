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
case "$1" in
  working|waiting|done) tmux set-option -p -t "$TMUX_PANE" @hai_state "$1" 2>/dev/null ;;
esac
exit 0
