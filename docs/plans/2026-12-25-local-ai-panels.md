# A local model adds cockpit panels

The owner's ask (2026-12-25): a local model, working through the coding lane or from Talk in the cockpit, can add a panel to the cockpit. That takes four things: a panel API that is small and clear enough for a small model to use, which every panel (core and addon) is moved onto; a way to start and check a new panel; a skill in the memoryfield that the lane and Talk actually load; and a replayable evaluation, run on command against the Tiiny, never in the gate.

Owner decisions (2026-12-25): the refactor covers the addon panels **and** the core panels in `index.html`; a panel a local model builds lives in a **box-local addon** (its own folder and git repository beside the other checkouts, a row in `~/.config/pronis/catalogue.local.toml`), never in core.

## What exists (read 2026-12-25)

- There is no panel class. A core panel is a `section[data-surface]` in `surface/cockpit/index.html`, with its frames routed by a 113-branch switch in `cockpit/app.js` to functions in its module. An addon panel is a loose module script (`cockpit/addons.js` mounts it) reaching the socket through `window.pronisSeam` (`cockpit/seam.js`); backup, prospects and texting each carry their own copies of `el`, `button`, a two-press arm, and a request/reply pair (`<id>.request` answered by `gw.private(..., "<id>.read", ...)`).
- The cockpit already has a declarative format a small model can write: an a2ui tree (`cockpit/PAGE_FORMAT.md`, `a2ui-catalog.json`, `a2ui.js`'s `a2uiNode`), a closed catalogue of components that never runs code and degrades without blanking. It has no button.
- `addons.py` accepts any string as a panel's `category`; the add picker knows seven (`CATEGORIES` in `cockpit/edit.js`) and lists any other name as its own heading after them, which the texting addon relies on (`Messages`).
- Surface imports addon handlers once at start (`__main__.py` → `addon_seam.load_handlers`): a new addon's handlers need a surface restart.
- Skills: the orchestrated lane searches the memoryfield ("skill for: <kind>") and its planner may name one; `prepare_task` picks one only for a task with a `prepare` field. Talk's `code` tool runs `coder.run_levels`, which loads no skill at all. Talk's `docs` tool leaves skill pages out. The lane's `interface` kind has a sonnet floor unless the run pins a tier.

## Design

- **Python: `@panel("<id>")`** (`surface/src/surface/panels.py`). It registers `<id>.request` for the cockpit only, runs the function in the background off the socket's turn, echoes the request's `id`, and turns an exception into `{"error": ...}`. The function takes `(action, message)` and returns a dict; `read` returns `{"tree": <a2ui>}` or plain data.
- **JS: `Panel`** (`surface/cockpit/panel.js`). It owns one section and provides `el`, `button`, `arm` (two presses, falls back after 5 s), `ask(action, payload)` (a Promise with a timeout setting), `on(frame, fn)` and `onType(type, fn)` (one registry that `app.js` dispatches through), `show(tree)` (a2ui rendering, buttons wired to `ask`), `error(text)` and a refresh cycle (on socket open, on reconnect, on `pronis:panel-open`, and every `every` seconds while it is on screen).
- **A panel with no `js`** in its manifest gets the generic `Panel`: it asks `read` and shows the tree. A local model's panel is then `addon.toml` plus one Python file.
- **a2ui gains `button`** (`label`, `action`, optional `payload`, optional `confirm` for a two-press control), plus `table` if a case needs it.

## Chunks

Each chunk lands on the `panels` branch of its repository (worktrees `~/.cache/worktrees/panels` for pronis, `~/.cache/worktrees/surface-panels` for surface), its gate green before the next starts. Delegated chunks go to Sonnet subagents with this doc as their brief; I verify each one.

1. **Panel API** (surface) — done, surface `panels` 2939abb4. Files: `src/surface/panels.py`, `cockpit/panel.js`, `cockpit/a2ui-catalog.json`, `cockpit/a2ui.js`, `cockpit/addons.js` (generic mount), `cockpit/seam.js` (registry), tests in `tests/` and `cockpit/selftest.py`, `cockpit/LAYOUT.md`. Done: a headless check mounts a no-js addon panel whose handler returns a tree with a button, presses it, and sees the updated tree; a raised handler shows its error line; gate green.
2. **Manifest** (pronis) — done. `js` optional for a grid panel, `title` added, the docs list the picker's headings and fix their example. A refused unknown category was dropped: texting's `Messages` panels would stop loading on every box; a new name is a heading of its own instead.
3. **Start and check a panel** — done: `machine/addons/new.py` (its own file, addons.py is past 1,200 lines); a repo with no remote is skipped by git_sync, a row with no pin is never moved by `addons.py sync`. (pronis + surface). `machine/addons/addons.py new <id>` writes a box-local addon (manifest, handler skeleton returning a tree, README), `git init`s and commits it, and adds the local catalogue row; `surface/cockpit/panelcheck.py <addon dir>` mounts the panel headless against a fake gateway that routes `<id>.request` to the addon's real handler in-process, opens it, fails on a console error, an empty body, an `a2ui-unknown` node or an unresolved binding, presses each button once, and writes a screenshot. Done: `new` then `panelcheck` passes on the skeleton; a deliberately broken handler fails with its line.
4. **Migrate the addon panels** (prospects, texting, backup): each onto `Panel`/`@panel`, their copied helpers deleted. Done: each addon's own gate and surface's gate green; each panel looked at on the running cockpit.
5. **Migrate the core panels**, in groups by module (Talk and compose; trust, ledger, approvals; jobs, checks, setup; morning; inbox, library, history; header, health, senses, marketplace, sharing, research, coder; the rest). Each group moves its `app.js` branches into `Panel.on` registrations in its own module. Done per group: selftest green, and at the end a test that every non-band `section[data-surface]` in `index.html` is owned by exactly one `Panel`, and `app.js` routes frames only through the registry.
6. **Skill** (memoryfield). `plugins/dev/skills/cockpit-panel/SKILL.md`: when to use it, `addons.py new`, the `@panel` and tree shapes, the button, `panelcheck` as the done-check, the restart and enable steps. Linked from `~/.claude/skills`, the field reseeded so search finds it.
7. **Skills are looked for, not left to chance** (pronis `background/`). `run_levels` searches the memoryfield for each level and has the model pick one skill from the fixed list or none, inlined like the planner's; the orchestrated lane does the same for every task without a skill, not only one with `prepare`. Talk gets an engine tool `panel_new` (asks the owner first) that runs `addons.py new` and returns the folder, so Talk's next `code` call works inside it. Done: tests on the real `skill_catalogue`/search seams with a fixture page; a live Talk turn as `evals` (stubbed `code`) calls `panel_new` then `code` in that folder.
8. **Evaluation on command** (pronis `machine/evals/panel_eval.py`, not collected by the gate). Cases: uptime and load; the last five commits of a repository; a counter with a button whose count survives a reload; free disk space with a warning badge. Arms: `lane` (scaffold into a temporary repos folder, run the lane on the local tier, grade with `panelcheck` plus a case check in code) and `talk` (a live turn as `evals` with stubbed tools: does it call `panel_new` and then `code` with levels that name the case; `--then-lane` runs those levels). Results as JSON; the first run written up under `docs/research/`. Runs only on an idle Tiiny, sized first.

## How it breaks (each a test or a named skip)

- A box still on the old page with the new surface, and the reverse: the generic mount only happens when `panel.js` exists; an old page ignores a manifest panel without `js` (skip: logged, no crash).
- A handler that hangs: `ask` times out and the panel says so; the gateway is not held (background).
- A handler that raises, returns a non-dict, or returns a tree with an unknown component.
- Two panels with the same id: the second is refused at mount (existing rule).
- A reply for a request from before a reconnect: matched by `id`, dropped when unknown.
- The addon enabled but surface not restarted: the panel mounts and its first `read` gets no answer; the panel says the gateway does not know it yet and to restart surface.
- The lane's branch never merged: the panel stays as `new` wrote it; the skill says how to merge.
