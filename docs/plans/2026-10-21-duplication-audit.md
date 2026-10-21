# Duplication audit

The owner keeps finding the same mechanism built twice in HAI OS: several model
pickers before the one there is now, and on 2026-10-21 two ways of merging rows
between engine stores. Since then the rule against it is written down
(`machine/alignment/ENGINEERING.md` `## Build`, and the `writing-code` skill),
but that only stops new copies. This plan removes the ones already there.

Agreed 2026-10-21, not started.

## Chunks

1. **Find them.** Run `/ponytail-audit` over hai-os and each `hai-*` sidecar,
   and keep only its `reuse` findings (code duplicating a helper already in the
   repo). The audit is a model reading the tree, so each finding is checked by
   reading both copies before it goes on the list. One more pass the audit
   cannot do: it matches names, so also search by what the code touches (the
   same table, file or endpoint read in two places).
   Done when the list below names each pair, both paths, and which copy should
   stay.
2. **Merge one pair at a time.** Extend the copy that stays, move the other's
   callers onto it, and delete the other. Each pair is its own commit, with its
   repo's gate passing.

## Known pairs

- `scripts/merge_engine_home.py` `merge_db` and `background/stores_import.py`
  `_import_db`: both copy rows by column name, skip messages already present
  with a not-exists match, and keep `documents_fts` in step (`STANDALONE_FTS`
  and `FTS` are the same table). Suggested by Claude: one helper in
  `background/` that moves rows from an attached or staged table into the live
  one, which both scripts call. Since 2f0996d both feed the index under the
  document's rowid; the merged helper keeps that and its tests.

The ponytail audit of 2026-10-21 (`2026-10-21-audit-fixes.md`) ran chunk 1's
first pass. Its `reuse` findings below are as the auditors reported them, not
yet checked by reading both copies:

- **Atomic file write** (temp file, then `os.replace`): about 40 hand-written
  copies across `background/` (`runner.py` `_atomic_write`, `dream_ports.py`
  `_write_atomic`, `anneal_sync.py`, `observe.py` `_write`, `bridges_update.py`,
  `dream_tick.py`), hai-surface (`dnd.py`, `talks.py`, `state.py`, `soul.py`,
  `dreamfile.py` and more), hai-texting (`bridge_run.py`, `ingest.py`,
  `key_backup.py`), hai-senses `context_files.py`, hai-context `proposals.py`.
  Several use a fixed `.tmp` name, which two writers share. Writers that skip it
  and truncate in place: `machine/notify.py`, hai-research `wiki.py`,
  `scientist/plan.py`, `review.py`, hai-voice `transcribe_queue.py`, hai-surface
  `terminal.py`, `shutdown.py`, `dbus_daemon.py`, hai-context `memoryfield.py`.
- **Token and principal loading**: hai-context `config.py` (`read_tokens`,
  `token_for`, `read_token`), `machine/doctor/doctor.py` (the same three names),
  hai-surface `config.py`, hai-senses `config.py`, hai-texting `bridge_run.py`
  `_owner_token` and `key_backup.py`, `background/plugin.py` (twice in one file),
  hai-research `plugin.py` and `synth.py` (kept apart on purpose for the engine
  venv, pinned by `test_plugin`).
- **Secret-redaction patterns**: hai-context `egress.py` `PATTERNS`, hai-research
  `fence.py` (a tested copy), hai-research `vetter._SECRET_PATTERNS`, hai-texting
  `cloud_fence.py` `_EXCLUDED_PREFIXES`.
- **Server-sent-event parsing**: hai-context `store.py` `_tokens_in`, `cloud.py`
  `usage_of_answer`, `app.py` `assistant_reply`, each handling bad frames
  differently.
- **Git commit, pull and push**: hai-context `memoryfield.py` `_commit`,
  `background/dream_tick.py` `_git`, `machine/bench/run.py` and
  `reconstruct.py` `_git`, `machine/sync/git_sync.py`.
- **Notification send**: `machine/notify.py` `to_surface`,
  `machine/policy/omp_hook.js` `toSurface`, hai-surface `dbus_notify.py` and
  `matrix_notify.py`, hai-senses `dbus_notify.forward`.
- **Cap figures**: hai-context `cloud.py` `published_caps` reads,
  hai-surface `config.py` writes, `background/trust.py` holds the presets; the
  three field names repeat in each.
- **`dream.toml` merge**: `background/trust.py` `load_dream` and hai-surface
  `dreamfile.py` (acknowledged in its docstring).
- **JSON-reply and slug parsing in hai-research**: `_FENCE` three times
  (`synth.py`, `background/learn.py`, `scientist/distill.py`), `_slugify` twice.
