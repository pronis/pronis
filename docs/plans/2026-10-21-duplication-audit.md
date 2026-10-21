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
  one, which both scripts call.
