# HAI OS — backup, restore, export, delete

PRD R13. Odysseus ships `docs/backup-restore.md` as the template this matches:
restic to a second machine, a verify step that is not just "the command
exited 0," a restore drill actually run, and an export/delete story per store
instead of one blanket "back up `~`" answer. Docs only — nothing here has been
executed; every command is written for a cold reader to run, not run by this
task.

## The stores, and where each one actually lives

| Store | Path | What it is |
|---|---|---|
| Vault | `~/Documents/vault` | Obsidian markdown, the owner's own notes — primary, hand-authored data. Synced to the other box by Obsidian's own sync server, not Syncthing. |
| Public fork | `~/Documents/GitHub/loci` | Quartz build publishing the vault's `publish: true` subset to `hurleveur.github.io`. Derived from the vault; `./deploy.sh` is the only thing that makes an edit live. |
| anneal db | `~/.levain/.levain/memory.db` (+ `-wal`, `-shm`) | Cross-session self-model (anneal-memory MCP server), SQLite/WAL. Synced by Syncthing; single-writer invariant — see `~/.claude/syncthings.md` and `~/.claude/CLAUDE.md`'s anneal notes for why a second process must never open it live. |
| KnowledgeStore | `~/.openjarvis/knowledge.db` (`$OPENJARVIS_HOME`/`knowledge.db` if set, `EvolveJarvis/src/openjarvis/connectors/store.py:162`, `core/paths.py:82-99`) | SQLite. A **derived index** over ingested sources (vault notes, texting corpus, deep-research documents), not itself primary data — rebuildable by re-ingesting. |
| Texting corpus | Rendered notes under the vault's `Data Mining/` (real conversations) or a synthetic fixture vault (tests); indexed into KnowledgeStore under `texting:<platform>` sources | Raw platform exports (WhatsApp `msgstore.db.crypt*`, Signal's local db, …) live outside every repo and are read once by `hai-texting`'s adapters — `RULES.md`'s texting-privacy rule keeps a task's sandbox from ever opening one. |
| The fork | `~/Documents/GitHub/hai-os/EvolveJarvis`, branch `evolve` | Git repo, `origin` = `Hurleveur/EvolveJarvis` (public), `upstream` = `open-jarvis/OpenJarvis`. `PATCHES.md` and `PROGRESS.md` are gitignored there — they exist only on disk, on both boxes via the Syncthing folder (RULES.md, since the worktree dropped 2026-09-04), never in git history. |
| Sidecars | `~/Documents/GitHub/hai-os/hai-surface`, `hai-context`, `hai-senses`, `hai-voice`, `hai-texting`, `hai-research`, `hai-hands` | Git repos, each its own `main`. Code + tests only; no runtime data lives in a sidecar's own tree. |
| This repo | `~/Documents/GitHub/hai-os` | Git repo — rules, machine/, background/, policy, the week report. |

Everything above except the public fork/sidecars' GitHub copies and the vault's
Obsidian-sync copy sits under `$HOME`, so one `restic backup ~` covers the
private originals of every store in a single pass — the granularity below
(export/delete per store) is about *what a given operation actually reaches*,
not about needing a separate backup job per store.

## restic: home backup to the other box

The repository target (host, path, whether it's reached over Tailscale or a
plain LAN address) and the password's storage location are the owner's own
call — name them when this is set up, don't assume a value. The commands below
use placeholders for both.

**One-time setup**, run once per box:

```sh
# password file: 0600, never in this repo, never echoed to a log
RESTIC_PASSWORD_FILE=~/.config/restic/password
RESTIC_REPOSITORY=sftp:<other-box-tailscale-name>:/srv/restic/<this-box-hostname>

restic init
```

**Backup** (cron/systemd-timer candidate once this is wired up; not built by
this task — see `RULES.md` D4 for the supervision layer this would plug into):

```sh
restic backup ~ \
  --exclude-file=~/.config/restic/excludes \
  --tag home
```

An excludes file matters here — without one, restic also walks every
`.venv/`, `node_modules/`, `__pycache__/`, and `.cache/` under `$HOME`, which
costs time and repo space without protecting anything a `uv sync` / `npm
install` can't regenerate. A starting excludes list:

```
**/.venv
**/node_modules
**/__pycache__
**/.cache
**/.pytest_cache
~/.cache
```

**Live-SQLite caveat**: `anneal-memory serve` and `EvolveJarvis` hold their
databases open (WAL mode). A backup that runs while either is writing takes
a snapshot of `.db` and `-wal` at slightly different instants — restic doesn't
know to pause a writer. Two ways to handle it, pick one when this is wired up:
stop `anneal-memory serve` before the backup window (loses live recall for
that window), or accept an eventually-consistent snapshot and rely on SQLite's
own WAL replay to reconcile it on restore (works for a clean shutdown's WAL;
`~/.claude/syncthings.md` documents the one case where WAL replay reports
success while the b-tree is actually corrupt — the same failure mode applies
to a restic snapshot taken mid-write, not just to Syncthing).

## Verify

`restic backup` exiting 0 proves the walk finished, not that the data restic
wrote is readable back. Two checks, at different cost:

```sh
restic check                       # structure: every blob a tree points at exists in the repo
restic check --read-data-subset=10%  # + read back 10% of actual pack data, catch bit rot early
```

Run the first after every backup, the second on a slower cadence (weekly is a
reasonable start) — reading 100% of the repo every day costs bandwidth for a
guarantee a full restore drill (below) already gives you on the pieces that
matter.

## Restore drill

A `check` that never restores anything doesn't prove `restic restore` works
end to end. Actually run it, on a known-small target so the drill is cheap:

```sh
mkdir -p /tmp/restic-restore-drill
restic restore latest --target /tmp/restic-restore-drill --path ~/.openjarvis

diff -rq ~/.openjarvis /tmp/restic-restore-drill/home/<user>/.openjarvis
rm -rf /tmp/restic-restore-drill
```

`diff -rq` silent = the restored tree matches the live one byte for byte. Widen
`--path` to `~/.levain/.levain` or the vault root for the same drill against a
different store; a full `~` restore is the real disaster-recovery case and is
worth doing once by hand (a new box, or a spare disk) rather than routinely —
it's slow and the point of the smaller drills is that they exercise the same
`restic restore` code path.

## Export, per store

- **Vault**: already plain markdown on disk — copy the directory, or `tar
  czf vault-export.tar.gz -C ~/Documents private`. No tool needed; this *is*
  the primary format.
- **anneal db**: `sqlite3 "file:$HOME/.levain/.levain/memory.db?mode=ro&immutable=1" ".dump" > anneal-export.sql`
  — the read-only immutable URI from `~/.claude/CLAUDE.md`'s anneal notes,
  so the export never touches the live WAL. This is a full relational dump;
  there is no per-episode or per-session export tool today — a gap, not a
  decision, if a narrower export is ever wanted.
- **KnowledgeStore**: `sqlite3 ~/.openjarvis/knowledge.db ".dump" > knowledge-export.sql`
  for the raw index, but the more useful export is usually the source it was
  built from — the vault notes and the distilled per-person notes under
  `Data Mining/` — since KnowledgeStore is a derived index (see below), not
  the corpus itself.
- **KnowledgeStore / document store, cross-box (D.36)**: `background/stores.py`
  (job `stores` in `jobs.toml`) dumps this box's `knowledge_chunks` and
  `documents` rows — never the live `.db` — to
  `.hai-shared/stores/<hostname>-{knowledge,documents}.sql` on every idle
  pass, since a live SQLite file cannot itself cross a sync (see above). To
  pull the *other* box's rows into this box's store: `sqlite3
  ~/.openjarvis/knowledge.db < .hai-shared/stores/<other-host>-knowledge.sql`
  (`~/.openjarvis/memory.db` for the `-documents.sql` half). Both tables key
  `id` on `uuid.uuid4()` per row (`EvolveJarvis/src/openjarvis/connectors/
  store.py:244`), so a real cross-box collision is not expected in practice;
  the dump's plain `INSERT` (not `INSERT OR REPLACE`) means one that *does*
  happen fails loudly with `UNIQUE constraint failed` and aborts the whole
  statement rather than silently overwriting a row — rerun after dropping the
  colliding line, don't force it through. Stop whatever holds the target db
  open (the engine) before importing: the same live-write caveat as the
  anneal db above, and this command opens the store read-write.
  **The two halves differ on full-text search, and only one repairs itself.**
  `knowledge.db` carries `AFTER INSERT/UPDATE/DELETE` triggers on
  `knowledge_chunks` (`knowledge_ai`, `knowledge_au`, `knowledge_ad`), so
  imported chunks are indexed as they land and nothing else is needed.
  `memory.db` has no triggers, and `documents_fts` is an ordinary FTS5 table
  holding its own copy of the text rather than one pointed at `documents`
  (`EvolveJarvis/src/openjarvis/tools/storage/sqlite.py:69`) — the engine
  writes both sides itself on `store()`. So imported documents land unfindable
  until the index is refreshed from the table, which is two statements and
  safe to repeat:
  ```sql
  DELETE FROM documents_fts;
  INSERT INTO documents_fts(content, source) SELECT content, source FROM documents;
  ```
  `INSERT INTO documents_fts(documents_fts) VALUES('rebuild')` is *not* the
  command here: that only works for an external-content FTS5 table, which this
  is not.
- **Texting corpus**: the rendered vault notes (per the vault export above)
  are the corpus; KnowledgeStore's `texting:<platform>` chunks are its index.
  Raw platform exports (the WhatsApp/Signal database files `hai-texting`'s
  adapters read from) are the owner's to keep or discard outside any repo —
  `hai-texting/RUNBOOK.md` never copies them anywhere itself.
- **The fork**: `git clone` (or a bundle, `git bundle create fork.bundle
  --all`) exports the commit history including the ledger commits; `PATCHES.md`
  and `PROGRESS.md` are gitignored, so a fork export must copy those two files
  separately if they matter to the export.
- **Sidecars / this repo**: `git clone` (or bundle) per repo — nothing else
  to export, code and tests only.

## Delete, per store — index vs corpus

The one thing every other section here builds toward: **deleting a source or
a person does not mean the same thing in every store, and conflating them is
how "I deleted X" turns out to be false.**

- **KnowledgeStore is an index, not a corpus.** `hai_texting`'s own runbook
  states this directly: `store.delete_by_source("texting:whatsapp")` removes
  that platform's chunks from the index and "never touches the vault notes
  themselves" (`hai-texting/RUNBOOK.md`, "Dropping a source"). Re-running
  `ingest_vault` rebuilds the index from the notes that are still there.
  **Deleting from KnowledgeStore alone does not delete a person or a source
  — it only makes them unsearchable until the next ingest.**
- **The vault notes are the corpus.** Deleting a per-person or per-topic note
  file under `Data Mining/` (or anywhere in the vault) is the actual deletion
  of that distilled content — but it does not retroactively purge the chunks
  already indexed in KnowledgeStore; those persist, searchable, until
  `delete_by_source` (or a full re-ingest after the file is gone, which drops
  what render no longer produces) is run against them. **Deleting a person
  fully means both**: the vault note, and the matching KnowledgeStore rows.
  There is no single "delete this person everywhere" command today — a real
  gap, not a decision, and one this doc surfaces rather than papers over.
- **Raw texting exports** (the WhatsApp/Signal database files) are outside
  every repo and every store above; removing one only stops future
  re-ingestion from that export. Anything already rendered into vault notes
  or indexed into KnowledgeStore survives the raw export's deletion — by
  design (the raw export's whole job is to be read once, per `hai-texting`'s
  privacy boundary), but worth stating so "I deleted the export" is never
  mistaken for "I deleted what it produced."
- **anneal db**: no delete-by-person or delete-by-episode tool is
  surfaced by the MCP interface documented in `~/.claude/CLAUDE.md` (`record`,
  `recall`, `compress`, `save_continuity`, `spore_add`) — deleting a specific
  fact means editing the SQLite file directly, which collides with the
  single-writer invariant (`~/.claude/CLAUDE.md`: "never open the store from
  a second process while `anneal-memory serve` runs") and is out of scope for
  a task to do (`RULES.md`: "anneal-memory → never touch it"). Documented gap:
  anneal has no supported delete path today.
- **Public fork (`loci`)**: deleting a vault note does not remove its
  already-published HTML from `hurleveur.github.io` — `./deploy.sh` has to
  run again to make the removal live, and GitHub Pages may still serve a
  cached copy briefly after that.
- **The fork / sidecars on GitHub**: deleting the local clone never deletes
  the GitHub-hosted history (`Hurleveur/EvolveJarvis` and each sidecar remote)
  — that is a separate, deliberate action (deleting or making the remote
  repo private) and is the owner's call, not something a local delete implies.

## Sources read

- `~/Documents/vault/Work/Plans/HAI OS PRD.md` (R13) and `HAI OS
  Blueprint.md` (sync-and-backup default, restic to the other box).
- `EvolveJarvis/src/openjarvis/connectors/store.py` (`KnowledgeStore`,
  default path), `core/paths.py` (`get_config_dir`).
- `hai-texting/RUNBOOK.md` (§4-5: index vs. vault notes, `delete_by_source`),
  `hai-texting/DISTILLATION.md` (privacy boundary, raw export never leaves
  the box).
- `~/.claude/CLAUDE.md` and `~/.claude/syncthings.md` (anneal db path and
  single-writer/WAL caveats), read for facts already documented there, not
  duplicated in full.
- `RULES.md` (this repo) — texting privacy rule, fork gitignore rule,
  "anneal-memory → never touch it."
