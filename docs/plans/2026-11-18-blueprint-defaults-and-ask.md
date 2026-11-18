# Blueprint: real defaults, and "Ask an AI" about a selection

Owner's ask (2026-11-18): the blueprint's default build should be what HAI OS actually ships by default, each default explained; and a selection on the blueprint can be sent to the owner's preferred AI chat as a Markdown file, with a button that asks how much effort it would take to build a system that way. The blueprint never repeats documentation: it points at it.

## Decisions taken (suggested by Claude, the owner can overturn)

- `tag:'default'` changes meaning from "the August 2026 blueprint pick" to "a fresh HAI OS install runs this" (install.sh, `engine_config.keys()` defaults, the units `SYSTEM.md` names). August picks that are not shipped become `alt` (or `watch` when unbuilt). The preset "Blueprint default" becomes "HAI OS default" and is the preset selected on open; "This box" stays, second, for what this composition runs beyond the defaults.
- Each default option carries `why:[...]`: pointers only, a `DECISIONS.md` D-number or a library id (`DOC` table), never copied text. The inspector shows them as links beside "Open the details".
- "Your preferred AI chat" is the Terminal panel's ask setting (`window.askAgent()`, Claude Code by default), the same agent a notice's "Look into this" opens. The prefill is capped at 700 characters (`tmux.PREFILL_MAX`), so the selection travels as a file and the prefill names its path.
- The file is written by the gateway, not the page: the page's frame is sandboxed on an opaque origin. New socket message `library.ask` (cockpit only), file under `$XDG_STATE_HOME/hai/asks/`, server-chosen name, size cap.
- Standalone (the page opened from disk or the vault copy, no cockpit): the button downloads the `.md` and copies the question, for any chat.

## Status

All four chunks landed on 2026-11-18 (D.143): hai-surface a66851c for the ask path, hai-os for the page, docs and this plan. The owner then approved cutting the options' older prose to one line each plus pointers to the vault research notes; done the same day (one-line texts written by a Sonnet subagent from the old prose, checked by Claude; the transform scripts and the lines are in the vault's `HAI OS Research/scripts/blueprint-prose-cut-2026-11-18/`).

## Chunks

1. **Defaults audit** (Sonnet subagent, read-only). For each of the 16 slots: the options a fresh install runs by default, with evidence (file:line in install.sh, engine_config.py, SYSTEM.md, a unit file) and the D-number or library id that explains why. Options that do not exist on the page yet are named. Done check: every slot has an answer or "nothing by default", each with evidence.
2. **Ask path** (`hai-surface`: `cockpit/reader.js`, `cockpit/library.js`, `handlers/library.py`, `library.py`, tests; `docs/hai-os-blueprint.html`: the button and the Markdown builder). Done check: a test writes and refuses (oversize, non-string, wrong id); the blueprint's Markdown builder checked in headless Chrome; the cockpit opens a terminal with the prefill naming the written file.
3. **Defaults applied** (`docs/hai-os-blueprint.html`, `hai-surface/tests/test_library.py`). Tags moved, `why` pointers, preset renamed and default; test that every `why` id resolves (D-number exists in `DECISIONS.md`, library id in `DOC`). Done check: test green, screenshot of the opened page.
4. **Docs**: the blueprint's library blurb and the explanation of the presets and the Ask button in the page that documents it.
