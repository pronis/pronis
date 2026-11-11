# Soft shutdown beside the shutdown drawer

Asked by the owner on 2026-11-11, for 2026-11-12. Not started.

## What

The cockpit's power drawer (`docs/surface.md`, "Shut down at" / "Turn on at") gets a third row: **Soft shutdown at**, the evening hour after which agents pack up for the day. It is the switch and hour already read by `~/.claude/hooks/context-rules.sh` from `~/.claude/pack-up.json` (`{"on": true, "hour": 19}`), which injects `rules/pack-up.md` (finish what is in flight, start nothing new, store state, end with the resume line). Today the only way to change it is editing that file by hand.

## Points to settle before building

- **Scope of the setting.** `~/.claude` syncs across both boxes over Syncthing, so `pack-up.json` is one value for both, while `shutdown.json` is per machine (`~/.config/hai/`). Either the row edits the shared file (one hour everywhere, labelled so) or the hook learns a per-host file. Owner's call.
- **Other boxes.** The hook and rule live in the owner's `~/.claude`; a box without them (a friend's) must not show the row, or must show it as unavailable. Off by default everywhere (CLAUDE.md, "Other boxes").
- **Writes.** Atomic (temp file, rename), through the same endpoint family as `hai-surface/src/hai_surface/shutdown.py`.

## Done-check

- Toggling the row in the running cockpit changes `pack-up.json`, and the next prompt in a Claude tab after the hour carries (or stops carrying) the pack-up rule.
- `docs/surface.md` power-drawer paragraph describes the row.
- Test on the endpoint that reads and writes the file, failing before the change.
