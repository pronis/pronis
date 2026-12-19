# Pronis — backup, restore, export, delete

PRD R13. This page follows the template of Odysseus's `docs/backup-restore.md`: restic to a second machine, a verify step that is more than "the command exited 0," a restore drill, and an export/delete story per store instead of one blanket "back up `~`" answer. Nothing here has been executed; every command is written for a cold reader to run.

For selected folders, phone exports or a SQLite database, see the optional [Backup & Recovery graphical guide](../../machine/backup/recovery.md). It uses separate encrypted repositories and does **not** capture the whole home or configure a server. The examples below are separate manual procedures, not steps for the addon.

## The stores, and where each one actually lives

| Store | Path | What it is |
| --- | --- | --- |
| Vault | `~/Documents/vault` | Obsidian markdown, the owner's own notes — primary, hand-authored data. Synced to the other box by Obsidian's own sync server, not Syncthing. |
| Public fork | `~/Documents/GitHub/loci` | Quartz build publishing the vault's `publish: true` subset to `hurleveur.github.io`. Derived from the vault; `./deploy.sh` is the only thing that makes an edit live. |
| anneal db | `~/.levain/.levain/memory.db` (+ `-wal`, `-shm`) | Cross-session self-model (anneal-memory MCP server), SQLite/WAL. Synced by Syncthing; single-writer invariant — see `~/.claude/syncthings.md` and `~/.claude/CLAUDE.md`'s anneal notes for why a second process must never open it live. |
| KnowledgeStore | `~/.openjarvis/knowledge.db` (`$OPENJARVIS_HOME`/`knowledge.db` if set, `engine/src/openjarvis/connectors/store.py:162`, `core/paths.py:82-99`) | SQLite. A **derived index** over ingested sources (vault notes, texting corpus, deep-research documents), not itself primary data — rebuildable by re-ingesting. |
| Texting corpus | Rendered notes under the vault's `Data Mining/` (real conversations) or a synthetic fixture vault (tests); indexed into KnowledgeStore under `texting:<platform>` sources | Raw platform exports (WhatsApp `msgstore.db.crypt*`, Signal's local db, …) live outside every repo and are read once by `texting`'s adapters — `RULES.md`'s texting-privacy rule keeps a task's sandbox from ever opening one. |
| The fork | `~/.local/share/pronis/root/EvolveJarvis`, branch `main` | Git repo, `origin` = `pronis/engine` (public), `upstream` = `open-jarvis/OpenJarvis`. `PATCHES.md` and `PROGRESS.md` are gitignored there — they exist only on disk, on both boxes via the Syncthing folder (RULES.md), never in git history. |
| Sidecars | `~/.local/share/pronis/root/surface`, `context`, `senses`, `voice`, `texting`, `research`, `hands` | Git repos, each its own `main`. Code + tests only; no runtime data lives in a sidecar's own tree. |
| This repo | `~/.local/share/pronis/root` | Git repo — rules, machine/, background/, policy, the week report. |

Everything above except the public fork/sidecars' GitHub copies and the vault's Obsidian-sync copy sits under `$HOME`, so one `restic backup ~` covers the private originals of every store in a single pass. The per-store granularity below (export, delete) is about _what a given operation actually reaches_, not about needing a separate backup job per store.

## restic: home backup to the other box

The repository target (host, path, whether it is reached over Tailscale or a plain LAN address) and the password's storage location are the owner's own call. Name them when you set this up; do not assume a value. The commands below use placeholders for both.

**One-time setup**, run once per box:

```sh
# password file: 0600, never in this repo, never echoed to a log
RESTIC_PASSWORD_FILE=~/.config/restic/password
RESTIC_REPOSITORY=sftp:<other-box-tailscale-name>:/srv/restic/<this-box-hostname>

restic init
```

**Backup** (a cron or systemd-timer candidate once wired up, not built yet; see `RULES.md` D4 for the supervision layer it would plug into):

```sh
restic backup ~ \
  --exclude-file=~/.config/restic/excludes \
  --tag home
```

Use an excludes file. Without one, restic also walks every `.venv/`, `node_modules/`, `__pycache__/`, and `.cache/` under `$HOME`, which costs time and repo space and protects nothing a `uv sync` or `npm install` cannot regenerate. A starting excludes list:

```
**/.venv
**/node_modules
**/__pycache__
**/.cache
**/.pytest_cache
~/.cache
```

**Live-SQLite caveat**: `anneal-memory serve` and `EvolveJarvis` hold their databases open (WAL mode). A backup that runs while either is writing snapshots `.db` and `-wal` at slightly different instants, because restic does not pause a writer. Pick one of two ways to handle it when you wire this up:

- Stop `anneal-memory serve` before the backup window. Live recall is lost for that window.
- Accept an eventually-consistent snapshot and rely on SQLite's own WAL replay to reconcile it on restore. This works for a clean shutdown's WAL. `~/.claude/syncthings.md` documents the one case where WAL replay reports success while the b-tree is corrupt; the same failure mode applies to a restic snapshot taken mid-write, not just to Syncthing.

## Verify

`restic backup` exiting 0 proves the walk finished, not that the data restic wrote reads back. Two checks, at different cost:

```sh
restic check                       # structure: every blob a tree points at exists in the repo
restic check --read-data-subset=10%  # + read back 10% of actual pack data, catch bit rot early
```

Run the first after every backup and the second on a slower cadence (weekly is a reasonable start). Reading 100% of the repo every day costs bandwidth for a guarantee the restore drill (below) already gives you on the pieces that matter.

## Restore drill

A `check` that restores nothing does not prove `restic restore` works end to end. Run the restore on a known-small target so the drill is cheap:

```sh
mkdir -p /tmp/restic-restore-drill
restic restore latest --target /tmp/restic-restore-drill --path ~/.openjarvis

diff -rq ~/.openjarvis /tmp/restic-restore-drill/home/<user>/.openjarvis
rm -rf /tmp/restic-restore-drill
```

A silent `diff -rq` means the restored tree matches the live one byte for byte. Widen `--path` to `~/.levain/.levain` or the vault root for the same drill against a different store.

A full `~` restore is the real disaster-recovery case. Do it once by hand (a new box, or a spare disk) rather than routinely: it is slow, and the smaller drills exercise the same `restic restore` code path.

## Export, per store

- **Vault**: plain markdown on disk. Copy the directory, or `tar czf vault-export.tar.gz -C ~/Documents private`. No tool needed; this _is_ the primary format.
- **anneal db**: `sqlite3 "file:$HOME/.levain/.levain/memory.db?mode=ro&immutable=1" ".dump" > anneal-export.sql` The read-only immutable URI comes from `~/.claude/CLAUDE.md`'s anneal notes, so the export never touches the live WAL. This is a full relational dump. There is no per-episode or per-session export tool today, a gap rather than a decision, if you ever want a narrower export.
- **KnowledgeStore**: `sqlite3 ~/.openjarvis/knowledge.db ".dump" > knowledge-export.sql` exports the raw index. The more useful export is usually the source it was built from, the vault notes and the distilled per-person notes under `Data Mining/`, since KnowledgeStore is a derived index (see below), not the corpus itself.
- **Engine stores, cross-box**: `background/stores.py` (job `stores` in `jobs.toml`) dumps this box's `knowledge_chunks`, `documents`, `sessions` and `session_messages` rows (named columns, never the live `.db`) and copies `memory_facts.jsonl` to `.hai-shared/stores/<hostname>-{knowledge,documents, sessions}.sql` and `<hostname>-facts.jsonl` on every idle pass, since a live SQLite file cannot itself cross a sync (see above). The other box's files come in on their own: the `stores-import` job (`background/stores_import.py`) inserts the rows this box lacks, with the engine running (it waits out the engine's write lock), and appends the facts it does not have. Nothing to stop or run by hand, and a second pass adds nothing.
  - The job prints one line per store with the rows added. A malformed dump is skipped by file name and makes the job exit non-zero. A store the engine has not created yet is skipped until it exists.
  - **A deletion does not cross.** A session, document or fact removed on one box comes back from the other box's dump on the next import, and the dumps only ever grow to the union of both boxes.
  - The import also writes imported documents into `documents_fts` (a standalone FTS5 table, `engine/src/openjarvis/tools/storage/sqlite.py:69`) under the document's own rowid, which is how the engine's search joins a hit back to its document. `knowledge_fts` is fed by the `knowledge_ai` trigger.
- **Texting corpus**: the rendered vault notes (per the vault export above) are the corpus; KnowledgeStore's `texting:<platform>` chunks are its index. Raw platform exports (the WhatsApp/Signal database files `texting`'s adapters read from) are the owner's to keep or discard outside any repo. `texting/RUNBOOK.md` never copies them anywhere itself.
- **The fork**: `git clone` (or a bundle, `git bundle create fork.bundle --all`) exports the commit history including the ledger commits. `PATCHES.md` and `PROGRESS.md` are gitignored, so copy those two files separately if the export needs them.
- **Sidecars / this repo**: `git clone` (or bundle) per repo. Nothing else to export: code and tests only.

## Delete, per store — index vs corpus

**Deleting a source or a person does not mean the same thing in every store, and conflating them is how "I deleted X" turns out to be false.**

- **KnowledgeStore is an index, not a corpus.** `texting`'s runbook states this: `store.delete_by_source("texting:whatsapp")` removes that platform's chunks from the index and "never touches the vault notes themselves" (`texting/RUNBOOK.md`, "Dropping a source"). Re-running `ingest_vault` rebuilds the index from the notes that are still there. **Deleting from KnowledgeStore alone does not delete a person or a source; it only makes them unsearchable until the next ingest.**
- **The vault notes are the corpus.** Deleting a per-person or per-topic note file under `Data Mining/` (or anywhere in the vault) is the actual deletion of that distilled content. It does not purge the chunks already indexed in KnowledgeStore: those stay searchable until `delete_by_source` (or a full re-ingest after the file is gone, which drops what render no longer produces) is run against them. **Deleting a person fully means both**: the vault note, and the matching KnowledgeStore rows. There is no single "delete this person everywhere" command today, a real gap rather than a decision.
- **Raw texting exports** (the WhatsApp/Signal database files) are outside every repo and every store above. Removing one only stops future re-ingestion from that export. Anything already rendered into vault notes or indexed into KnowledgeStore survives the export's deletion, by design: the export's whole job is to be read once, per `texting`'s privacy boundary. "I deleted the export" is not "I deleted what it produced."
- **anneal db**: the MCP interface documented in `~/.claude/CLAUDE.md` (`record`, `recall`, `compress`, `save_continuity`, `spore_add`) surfaces no delete-by-person or delete-by-episode tool. Deleting a specific fact means editing the SQLite file directly, which collides with the single-writer invariant (`~/.claude/CLAUDE.md`: "never open the store from a second process while `anneal-memory serve` runs") and is out of scope for a task to do (`RULES.md`: "anneal-memory → never touch it"). Anneal has no supported delete path today, a documented gap.
- **Public fork (`loci`)**: deleting a vault note does not remove its already-published HTML from `hurleveur.github.io`. `./deploy.sh` has to run again to make the removal live, and GitHub Pages may still serve a cached copy briefly after that.
- **The fork / sidecars on GitHub**: deleting the local clone never deletes the GitHub-hosted history (`Hurleveur/EvolveJarvis` and each sidecar remote). That is a separate, deliberate action (deleting or making the remote repo private) and is the owner's call, not something a local delete implies.

## Sources read

- `~/Documents/vault/Work/Plans/Pronis PRD.md` (R13) and `HAI OS Blueprint.md` (sync-and-backup default, restic to the other box).
- `engine/src/openjarvis/connectors/store.py` (`KnowledgeStore`, default path), `core/paths.py` (`get_config_dir`).
- `texting/RUNBOOK.md` (§4-5: index vs. vault notes, `delete_by_source`), `texting/DISTILLATION.md` (privacy boundary, raw export never leaves the box).
- `~/.claude/CLAUDE.md` and `~/.claude/syncthings.md` (anneal db path and single-writer/WAL caveats), read for facts already documented there and not duplicated in full.
- `RULES.md` (this repo) — texting privacy rule, fork gitignore rule, "anneal-memory → never touch it."

## Technical details

**The stores, and where each one actually lives.** For the fork, `PATCHES.md` and `PROGRESS.md` exist only on disk on both boxes via the Syncthing folder since the worktree was dropped (2026-09-04), as RULES.md records.

**Export, per store.** The engine stores' cross-box copy is D.36.
