# Sourced, never run: `journal_tee <tag>` copies everything the sourcing script
# prints from then on into the user journal (`journalctl --user -t <tag>`), and
# still to the terminal, so a run started from a cockpit tab can be read after
# the tab closes. stdin is left alone: prompts and hidden input work as before.
# Children no longer see a terminal on stdout. Only a run on a terminal is
# copied: a unit's output is in the journal already, and a test's is captured.
# A box without systemd-cat runs as before, unlogged.
journal_tee() {
  [ -t 1 ] || return 0
  command -v systemd-cat >/dev/null 2>&1 || return 0
  _journal_fifo="$(mktemp -u "${TMPDIR:-/tmp}/journal-tee.XXXXXX")"
  mkfifo -m 600 "$_journal_fifo" || return 0
  tee /dev/stderr <"$_journal_fifo" | systemd-cat -t "$1" &
  exec >"$_journal_fifo" 2>&1
  rm -f "$_journal_fifo"
  # Close our ends and let the copy drain before the tab closes and hangs it up.
  trap 'exec >&- 2>&-; wait' EXIT
}
