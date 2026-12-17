#!/bin/sh
# reap — wait each pid out after TERM, escalate to KILL after a bounded wait.
#
# the smoke script's cleanup() used to fire one TERM and immediately rm -rf the
# work dir underneath whatever hadn't exited yet: a process that ignores
# TERM (measured live: EvolveJarvis's `jarvis serve`, still alive 202s
# after the trap, fds pointing into an already-deleted work dir) leaked
# past it, reparented to the user manager, needing a manual kill -9.
# reap() blocks until every pid is actually gone before the caller may
# safely remove the files it was using.
#
#   . reap.sh
#   reap "$pids" [timeout_s]      # default timeout_s: 5

reap() {
  pids="$1"
  timeout_s="${2:-5}"
  [ -n "$pids" ] || return 0

  for pid in $pids; do kill "$pid" 2>/dev/null || true; done

  waited=0
  while [ "$waited" -lt "$timeout_s" ]; do
    alive=""
    for pid in $pids; do
      kill -0 "$pid" 2>/dev/null && alive="$alive $pid"
    done
    pids="$alive"
    [ -n "$pids" ] || return 0
    waited=$((waited + 1))
    sleep 1
  done

  for pid in $pids; do kill -9 "$pid" 2>/dev/null || true; done
  # kill -9 is not instant reaping: wait for the kernel to actually tear
  # the process down so a caller's rm -rf right after still can't race it.
  n=0
  while [ "$n" -lt 30 ]; do
    alive=""
    for pid in $pids; do
      kill -0 "$pid" 2>/dev/null && alive="$alive $pid"
    done
    [ -n "$alive" ] || return 0
    pids="$alive"
    n=$((n + 1))
    sleep 0.1
  done
}
