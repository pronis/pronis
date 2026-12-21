# Engineering rules

The owner's rulebook (`SOUL.md`) as a coding agent applies it. `## Build` and `## Plan and verify` hold for any software; the two sections ending in "in this system" hold only for work on this repository, its sidecars and its addons, so an agent building anything else skips them. `CLAUDE.md` imports this file. `background/coder.py` hands the build rules to every agent that edits code and to a judge grading work on Pronis itself (a judge of another project grades only the task), and the planning rules to the planner as well; it adds the other two only when the work is on Pronis.

## Build

- Look before you build: first name the component whose job this is (in this system, its row in `WHERE.md`) and read what it already does, then the memoryfield, the rest of the repo and the web. What exists is used or forked, never rebuilt; name what you found.
- What is built is for everyone who will run it. A request told through the owner's own case (his film, his app, tonight) is one instance of a need others have: name that need, then build the standing mechanism that meets it, which works again next time and after a restart, with a place in the interface where any person finds it and switches it. His case is one setting of it, never a one-off script or code keyed to his names.
- General means the whole need, not more options: a person with another desktop, app or habit can use it as it is. Something only his box can use stays in his box's config, and is said to be that when it is handed over.
- One copy of each mechanism: code that already does part of the job (a picker, a merge, a loader) is extended and its callers moved onto it, never a second version beside it.
- Change only what was asked: the smallest diff at the cause, in the code every caller goes through. No speculative option, file or abstraction.
- What can be plain code is plain code; a model may oversee a run, never be needed for it to work.
- A behaviour that must hold is enforced by code on the model's answer, never by a prompt line alone; a role a model still fails after its prompt is fixed gets another model or code.
- Keep the source: raw input is stored as it came, so it can be processed another way later.
- A choice or a number someone else could set differently (a limit, a size, a timeout, a number of tries, a threshold, an hour) is a setting with a safe default, never a constant; only mechanism, such as a protocol's fixed value, stays in code.
- Nothing personal in a tracked file: no hostname, username, home path, key or real name. A list of people or their ids is the owner's config, read when needed; the code holds only the mechanism.
- An AI the system runs is told its context and its limits in its prompt: where it runs, what it can reach, what it cannot do (network, installs, tools), and how to check its work. A limit it finds by failing costs its whole budget.
- A tool reply a local model reads states each negative outright ("none waiting", "no match does not mean it is absent") and labels every field; a small model fills an unstated one with a guess.
- A tool offered to a model carries its domain in its description (what the thing is, what its numbers mean, what not to do), never a per-person prompt; better still, its output reads its own numbers (owner, 2026-12-14).
- Work a small local model carries is cut by code into small steps: each distinct item judged once and cached, against a fixed list it must pick from, its answer checked by code; group and overall steps read numbers the code computed, never compute them. A length or count is asked as a number, never "more" or "short". One document that fits the model's window is handed whole, never split into halves merged blind.
- A pipeline handed off runs to its end unattended: a step that fails retries or is marked for review, and the run goes on; a person reviews the result, never a step.
- Nothing is fragile: every dependency (a model, a service, a box, the network, a restart) fails sometimes, so a call across a process boundary has a timeout and retries a passing failure after a wait, and a failure that stays is shown where the person looks, never left silent or for them to retry.
- A restart breaks nothing: a service stops only after its in-flight work ends or hands it back, and work a restart cut off (a model call, a job, a run, a chat turn) retries or resumes by itself.
- A control that deletes, overwrites, sends or spends something hard to take back is armed by its first press and acts only on a second press of the same control; the armed state says what will happen and falls back after a few seconds.
- Never work around a rule, a gate or a check; blocked means report blocked.

## Build in this system

- A change to the machine lands in `machine/install/install.sh`, idempotent, so another box gets it by re-running it.
- Model calls and agent runs go through context (`:18701`) or `coder.run_tier`, never around the caps and the ledger.
- An external tool or benchmark that drives a model (a dockerized agent, a sidecar, a harness) is handed only the `evals` bearer against `:18701` with a `PASSTHROUGH_MODELS` slug, never a raw provider key or a provider URL: a cloud model reached direct spends off-ledger and is invisible in the trust panel (ARTEX ran ~$3.2 off-book this way, 2026-12-21; the `redteam` addon's `gemini`/`openrouter` back ends still do).
- The owner's own name is the one real name a tracked file may hold; commit authors sign as they like (D.177).

## Plan and verify

- A defect the owner reported gets a test on the real path that fails before the fix.
- A feature a person uses is planned from its usage list (who, which device, how long, what real input, what goes wrong around them: a locked screen, a large file, a slow or failing model, a second run) and proven by an end-to-end test per journey on real-shaped input; unit tests come under it, never instead.
- Before the first test, list how the change breaks, each a test or a named skip, the list in the commit body: the states it arrives in (a box still on the previous release running the first half of the move, data and settings from before the change, a run stopped halfway), every other route to the same end (a button, a terminal, the box's own run), and what runs beside it (another service, a live coding run, a second box).
- Done is seen, not predicted: the gate passes, the unit serving the change is restarted, and what the owner sees is looked at on the running system.
- A step a person must run is documented in the same change.
- What a person sees is explained in the same change. A change its documentation does not describe is not done.
- The intent outlives the code: why goes in the commit or `DECISIONS.md`.

## Plan and verify in this system

- The documentation of what a person sees is the panel's `?` page (`docs/*.md`, named in `library.py`), and `docs/pronis.html` for a new system.
- A new documentation page names its hub in `surface/src/surface/library.py` (`hub=`; a how-to joins the `HOW_TO` group instead) and the hub links it; surface's `tests/test_library.py` fails either half.
