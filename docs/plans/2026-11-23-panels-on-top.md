# Panels on top, and Research folded into Talk

Agreed with the owner on 2026-11-23. Home and Cockpit should read as fewer, calmer pages: Research stops being a separate panel under Talk, Prospects' settings stop being a panel at the bottom of Home, and both open on top of the screen when asked for, through one mechanism any element (and an addon, D.152) can use.

## What the owner decided

- Talk's heading gets a **Research** button. It opens the Research panel on top of the screen: every research run, whoever started it, with its own question box (deep, think) kept as it is.
- **Talk's left list** shows the talks plus only the research runs the owner started on purpose (Talk's `research` switch, or the Research panel's own box). A run hai started itself through its `research` tool is not in that list; it is reached through the button.
- Hai can already start deep research: the `research` tool takes `depth: extended` (hai-research `plugin.py`). Nothing to build there.
- The **news drawer stays** as it is (it shows what the prospecting jobs produced). Only the Prospects panel, which holds their settings, moves on top; Home's Sources link opens it.
- No design spec; this plan is the written record.

## Shape

- **One overlay host**, `hai-surface/cockpit/overlay.js`. `openPanel(surface)` moves the panel's existing `section[data-surface]` into a `<dialog>` made for it and shows it; closing puts the section back exactly where it was (same parent, same `hidden`, `class` and `style`). One copy of each panel, its own JS unchanged. Dialogs stack (top layer); Escape and a backdrop click close the top one. Any element with `data-open-panel="<surface>"` opens one, so the header, a setup card or an addon needs no code of its own. `registerPanel(section)` parks a section built after load (an addon under `/addons/<id>/`) so it can be opened the same way. `window.haiPanels` exposes both to classic scripts.
- The reader (a renderer of documents) and Messages (a native Cinny view placed over its dialog's frame, D.81) keep their own dialogs: neither is a panel being lifted.
- **Who started a research** is recorded on the page: hai-research's `Page` gains `asked_by` (frontmatter `asked_by: owner`), set by `ask --asked-by owner` and kept by every later run on the same page, so a page the owner asked for stays his. `list` returns it, plus the file's modification time so it sorts beside talks. hai-surface passes `--asked-by owner` only when the run came from the cockpit principal. Pages written before this have no field and are not in Talk's list (the owner sees them all through the button).
- **Talk's list** merges the talks with the owner's research pages by time. A research row is marked as such and opens the Research panel on top at that page.
- **Layout**: `research` leaves the Cockpit page and `prospects` leaves Home in `layout-default.json`; both stay valid surfaces a person can still place through edit mode. The owner's own saved layout on this box is updated to match.

## Chunks

Each chunk ends with its own check passing and a commit; the next starts only after.

1. **Overlay host** (hai-surface): `cockpit/overlay.js`, its CSS in `style.css`, the import in `app.js`, the module in `selftest.py`'s whitelist and `gate-inputs`. Done when a selftest leg opens `research` through `data-open-panel`, sees the section inside an open dialog, closes it with Escape, and finds the section back in `#grid` with its old `hidden` state. Then tell the addons session (D.152) the API is in. Done (hai-surface 5a09e4b).
2. **Research origin** (hai-research): `Page.asked_by` in `render`/`parse`, `ask --asked-by`, kept across runs, `list` carries `asked_by` and `modified`. Done when hai-research's tests cover the round trip, the flag, and a later run without the flag keeping `owner`. Done (hai-research cf1ef8d; `ask` returns `asked_by`/`modified` too, d841342).
3. **Gateway passes it** (hai-surface): `research.run(..., asked_by=)`, set from `client.principal == COCKPIT` in `handlers/agents.py`. Done when `tests/test_research.py` asserts the argv for a cockpit run and its absence for a gateway one. Done (hai-surface b9f59ad).
4. **Talk's list and button** (hai-surface): the Research button in Talk's heading (`data-open-panel="research"`), `research.js` exporting the listing and a way to show one page, `talk.js` merging the owner's research rows. Done when the selftest sees an owner research row in `#talk-list`, not an agent one, and clicking it opens the Research overlay on that page. Done (hai-surface 7221732). The button sits under New talk in Talk's side column as **All research**, not in the heading, beside the list it completes; `modes.js` jump() lifts a surface no page places, so Activity lines reach Research.
5. **Layout and Home** (hai-surface): default layout without `research` on Cockpit and `prospects` on Home; Home's Sources link opens Prospects on top; the owner's saved layout on this box updated. Done when the selftest's Sources click shows Prospects in an open dialog. Done (hai-surface 7c53a8b). Talk takes the freed height (w9 h24), the right column stacks approvals, vault, memory.
6. **Docs** (hai-surface): `docs/talk.md`, the research and prospects pages, `cockpit/LAYOUT.md`; the gate (`./.conductor-check`) passes; hai-surface restarted; the owner looks at the running cockpit. Docs done (hai-surface 17b8664, hai-os docs).

## Not in this plan

- Moving Messages or the reader onto the host (reasons above).
- Changing what the news drawer shows.
