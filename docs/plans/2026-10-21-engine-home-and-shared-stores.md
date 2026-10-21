# One engine home per box, and the engine's memory on both boxes

Each box's chat history, remembered facts and knowledge should be readable on the
other box, and on one box they should never split across two directories. The owner
decided (2026-10-21):

- **One home: `~/.openjarvis`.** The engine resolves its home as `$OPENJARVIS_HOME`,
  then `$XDG_DATA_HOME/openjarvis`, then `~/.openjarvis` (upstream `3e2f4bcd`,
  2026-06-15). Omarchy exports `XDG_DATA_HOME`, but systemd's user manager only
  learns it once the desktop session imports it. So a gateway started at boot wrote
  to `~/.openjarvis`, and one restarted later in the day wrote to
  `~/.local/share/openjarvis`. Every hai-os reader (`observe.py`, `stores.py`,
  `dream_ports.py`, `compose.py`'s personas, the cockpit's facts panel) already
  assumes `~/.openjarvis`, which is why the owner picked it over the XDG path.
- **Shared:** chat history (the engine's `sessions.db`), remembered facts
  (`memory_facts.jsonl`), the knowledge store and the document store. They cross as
  per-host dumps under `.hai-shared/stores/` and are imported by a background job.
  A live SQLite file never crosses Syncthing (D.36).
- **Not shared:** traces, telemetry, audit, approvals, agents. These describe what
  one box's engine did, and stay per box.

## Chunks

1. **Pin the home and merge the split.** `install.sh` writes
   `~/.config/environment.d/50-hai-openjarvis.conf` (`OPENJARVIS_HOME=$HOME/.openjarvis`),
   which the user manager reads at start, before the desktop imports `XDG_DATA_HOME`.
   It also runs `systemctl --user set-environment` so a live manager takes it without
   a re-login. `scripts/merge_engine_home.py` merges a stray home into the pinned
   one: row by row, integer ids reassigned by the destination, FTS indexes kept in
   step, facts appended without duplicates. It refuses to write while any process
   holds a file in either home.
   Done when the gateway's `/proc/<pid>/environ` carries `OPENJARVIS_HOME`, the merged
   counts equal the sums, and the cockpit lists the merged chat sessions.
2. **Dumps name their columns, and cover sessions and facts.** `background/stores.py`
   writes `INSERT INTO t(col, ...)` rather than positional `VALUES`: two stores whose
   columns sit in a different order (one migrated by `ALTER TABLE`, one created fresh)
   mis-load a positional dump, as the first import on 2026-10-21 showed. It adds
   `<host>-sessions.sql` (`sessions` plus `session_messages` without its integer id)
   and `<host>-facts.jsonl` (a copy of the facts file).
   Done when a test loads a dump into a store with a different column order.
3. **The import job.** `background/stores_import.py`, job `stores-import`, idle
   trigger, no gates (it reads text files and writes a few rows). For every other
   host's dumps it inserts the rows this home lacks: `INSERT OR IGNORE` on the text
   primary keys, a not-exists check on `(session_id, role, timestamp, content)` for
   messages, the document store's standalone FTS table fed alongside. Facts are
   appended under the engine's own `memory_facts.jsonl.lock` flock, matched on
   `(text, created_at)`. SQLite's own locking makes a write beside the running engine
   safe; a `busy_timeout` waits out the engine's write lock rather than failing.
   Done when two runs over the same dumps change nothing the second time, and the
   other box's sessions show in this box's cockpit.

## Status (2026-10-21)

- Chunk 1: landed on omarchy (merged counts match the sums). Still to check: the
  gateway's environ after a reboot, and the cockpit's session list once the
  composition is back up. The Galaxy Book needs `install.sh` re-run.
- Chunks 2 and 3: landed, and tested round-trip on omarchy's real dumps (a second
  pass added nothing). Until the Galaxy Book pulls them, its dumps are still
  positional, so `stores-import` rejects them and exits non-zero there.

## Limits

- A deletion does not cross: a session or fact removed on one box comes back from the
  other box's dump on the next import. Accepted for now. Revisit if the owner starts
  pruning facts on purpose.
- Imported rows reappear in this box's own dump, so each box's file grows to the union
  of both. The ignore rules make the echo a no-op.
