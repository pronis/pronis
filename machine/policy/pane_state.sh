#!/bin/sh
# Marks the tmux pane this agent runs in as working, waiting or done, for the
# cockpit's tab row: surface's terminal.py reads the pane option
# `@hai_state` back alongside the pane's title and draws it as a dot.
#
# The one writer of that option. Claude Code's hooks call it directly
# (claude_hooks.json); omp's call it through pane_state.js. Outside tmux there
# is no tab to mark, and a hook that fails must never stand in the agent's way,
# so every path exits 0.
[ -n "$TMUX_PANE" ] || exit 0
# Prints the cockpit tab this pane is, for an approval to name: the session,
# and only on the cockpit's own server (`tmux -L cockpit`, or `hai`, the socket an
# older surface used until setup's switch, read until R7), so a personal tmux
# session never passes for a tab of the same name. A read, so not logged.
if [ "$1" = name ]; then
  socket=${TMUX%%,*}
  case "${socket##*/}" in
    cockpit|hai) tmux display-message -p -t "$TMUX_PANE" '#S' 2>/dev/null ;;
  esac
  exit 0
fi
# Subagents running under this pane's agent: one file per `agent_id`, so two
# hooks firing at once cannot lose a count. surface's shutdown.py counts the
# fresh files; SessionStart empties the directory (a new process has none).
bg="${PRONIS_SUBAGENT_DIR:-$HOME/.local/state/pronis/subagents}/$TMUX_PANE"
printf '%s %s %s\n' "$(date -Ins)" "$TMUX_PANE" "$1" >> "${PRONIS_PANE_STATE_LOG:-$HOME/.local/state/pronis/pane_state.log}" 2>/dev/null
# A subagent started and not stopped, within surface's SUBAGENT_MAX_S (4 h),
# so one whose stop never came cannot hold the tab for good.
running() { [ -n "$(find "$bg" -type f -mmin -240 2>/dev/null | head -n 1)" ]; }
# A subagent's tool call fires this session's PostToolUse too, with its
# `agent_id` in the event. It says nothing about the main agent, and marking the
# tab working over it hid a question the main agent was waiting on (2026-11-24).
# The event is read once here: the branches below look at it again.
ev=; [ -t 0 ] || ev=$(cat)
agent=$(printf '%s' "$ev" | sed -n 's/.*"agent_id"[[:space:]]*:[[:space:]]*"\([A-Za-z0-9_-]*\)".*/\1/p' | head -n 1)
waiting_for=$(tmux show-option -pqv -t "$TMUX_PANE" @hai_waiting_for 2>/dev/null)
# claude_permission_hook.py saw its dialog answered: working again before the
# approved call ends, but only for the agent whose wait it is, and never over a
# turn that ended meanwhile.
if [ "$1" = answered ]; then
  [ "$agent" = "$waiting_for" ] &&
    [ "$(tmux show-option -pqv -t "$TMUX_PANE" @hai_state 2>/dev/null)" = waiting ] || exit 0
  set -- working
fi
if [ "$1" = working ] && printf '%s' "$ev" | grep -q '"agent_id"[[:space:]]*:'; then
  # Except the call right after its own approval was answered: the wait was
  # its, and nothing else would end it (the tab stayed orange, 2026-12-08).
  [ -n "$agent" ] && [ "$agent" = "$waiting_for" ] || exit 0
  tmux set-option -pu -t "$TMUX_PANE" @hai_waiting_for 2>/dev/null
  [ "$(tmux show-option -pqv -t "$TMUX_PANE" @hai_state 2>/dev/null)" = waiting ] || exit 0
fi
state=$1
# The turn ended while a background subagent still works: the tab stays
# working, and `@hai_held` lets the last subagent's stop finish it.
if [ "$state" = done ] && running; then
  state=working
  tmux set-option -p -t "$TMUX_PANE" @hai_held 1 2>/dev/null
elif [ "$state" = waiting ] && [ -n "$agent" ]; then
  # A subagent's approval: remembered so its answer can end the wait, and
  # `@hai_held` kept so the last subagent's stop still finishes the tab.
  tmux set-option -p -t "$TMUX_PANE" @hai_waiting_for "$agent" 2>/dev/null
elif [ "$state" = working ] || [ "$state" = waiting ] || [ "$state" = done ]; then
  # A subagent's own call (the end of its wait) leaves the main agent's marks.
  if [ -z "$agent" ]; then
    tmux set-option -pu -t "$TMUX_PANE" @hai_waiting_for 2>/dev/null
    tmux set-option -pu -t "$TMUX_PANE" @hai_held 2>/dev/null
  fi
fi
case "$state" in
  # `@hai_state_at` marks when the state last changed, not when it was last
  # written: `working` is re-sent on every tool call. The cockpit keys a
  # finished tab's "seen" to it, so one finish is read once, across reloads.
  working|waiting|done)
    [ "$(tmux show-option -pqv -t "$TMUX_PANE" @hai_state 2>/dev/null)" = "$state" ] ||
      tmux set-option -p -t "$TMUX_PANE" @hai_state_at "$(date +%s%N)" 2>/dev/null
    tmux set-option -p -t "$TMUX_PANE" @hai_state "$state" 2>/dev/null
    ;;
  # The conversation this pane is actually in, from the hook event on stdin.
  # Claude Code mints the id itself and a resume can come back under a new one
  # (a session it still considers running is resumed as a copy), so the id the
  # tab was launched with goes stale. terminal.py reads `@hai_session` back and
  # rewrites sessions-<hostname>.json with it, which is what keeps the tab resumable after
  # a reboot.
  # A compaction is the agent busy outside a turn (a /compact after Stop), so
  # the tab reads working until it ends, then gets back the dot and stamp it
  # had: a finish already seen stays seen. One inside a turn finds the tab
  # working and saves nothing. Restored only if nothing marked it since.
  compact-start)
    cur=$(tmux show-option -pqv -t "$TMUX_PANE" @hai_state 2>/dev/null)
    [ "$cur" = working ] && exit 0
    tmux set-option -p -t "$TMUX_PANE" @hai_compact \
      "$cur $(tmux show-option -pqv -t "$TMUX_PANE" @hai_state_at 2>/dev/null)" 2>/dev/null
    tmux set-option -p -t "$TMUX_PANE" @hai_state_at "$(date +%s%N)" 2>/dev/null
    tmux set-option -p -t "$TMUX_PANE" @hai_state working 2>/dev/null
    ;;
  compact-end)
    saved=$(tmux show-option -pqv -t "$TMUX_PANE" @hai_compact 2>/dev/null)
    tmux set-option -pu -t "$TMUX_PANE" @hai_compact 2>/dev/null
    [ -n "$saved" ] && [ "$(tmux show-option -pqv -t "$TMUX_PANE" @hai_state 2>/dev/null)" = working ] || exit 0
    for opt in "@hai_state ${saved%% *}" "@hai_state_at ${saved#* }"; do
      if [ -n "${opt#* }" ]; then tmux set-option -p -t "$TMUX_PANE" ${opt%% *} "${opt#* }" 2>/dev/null
      else tmux set-option -pu -t "$TMUX_PANE" ${opt%% *} 2>/dev/null; fi
    done
    ;;
  subagent-start|subagent-stop)
    id=$agent
    [ -n "$id" ] || exit 0
    if [ "$1" = subagent-start ]; then
      mkdir -p "$bg" 2>/dev/null && : > "$bg/$id"
    else
      rm -f "$bg/$id" 2>/dev/null
      if [ "$(tmux show-option -pqv -t "$TMUX_PANE" @hai_held 2>/dev/null)" = 1 ] && ! running; then
        tmux set-option -pu -t "$TMUX_PANE" @hai_held 2>/dev/null
        exec sh "$0" done </dev/null
      fi
    fi
    ;;
  session)
    rm -rf "$bg" 2>/dev/null
    # Claude Code's id is a UUID, omp's the stem of its session file
    # (`<ISO stamp>_<id>`): the character set of transcripts.SAFE_ID either way.
    id=$(printf '%s' "$ev" | sed -n 's/.*"session_id"[[:space:]]*:[[:space:]]*"\([A-Za-z0-9][A-Za-z0-9._-]*\)".*/\1/p' | head -n 1)
    [ -n "$id" ] && tmux set-option -p -t "$TMUX_PANE" @hai_session "$id" 2>/dev/null
    ;;
esac
exit 0
