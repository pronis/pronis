# Coding lane: skills, ledger and track record — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the sections of `docs/coding-lane.md` marked _planned_: a planner that sees the memoryfield and each skill's track record, a skill inlined into the executor's instruction, a drafted skill staged by learn-first, one ledger row per attempt, a fold into one track-record page per skill, a no-skill control, a reasoning-effort field per tier, the no-tool-call guard, and a Skills tab behind the avatar with Approve.

**Architecture:** `background/coder.py` stays the runner and gains the skill catalogue, the ledger write and the control run; a new stdlib `background/track_record.py` folds every box's ledger into states, memoryfield pages and one summary JSON. Two small subcommands are added in the repos that own the heavy code: `hai-memory search` (hai-context, needs the embedder) and `hai-research skill-draft` (learn-first). The runner reaches both by subprocess, so `background/` stays on the standard library. hai-surface reads the summary JSON for the Skills tab and approves by moving a staged directory.

**Tech Stack:** Python 3.12 stdlib (background), hai-context and hai-research venvs, omp 18.1.17, hai-surface (Python + vanilla JS cockpit).

**Spec:** `docs/coding-lane.md` (sections 1–7 and "Approval in the avatar"), `DECISIONS.md` D.51.

## Global Constraints

- `background/` python: stdlib + openjarvis + pytest only (RULES.md); the heavy repos are reached by subprocess.
- A file under `.hai-shared/` is written by exactly one box: the ledger is `.hai-shared/usage/<hostname>.jsonl`.
- Every path the suite could write for real (`coder.RUNS`, the ledger, the skill roots, the memory binary) is redirected in `background/conftest.py`, never per test.
- A staged skill runs only inside the sandboxed coder; the lane never approves anything.
- Thresholds live in `tiers.toml [skills]`: `passes = { published = 1, curated = 1, drafted = 3 }`, `control_every = 5`, `context = ["class", "model", "runner"]`.
- A pass is `check == "pass"` and `verdict == "keep"`.
- Qwen3.8's template accepts only `low`, `medium`, `xhigh`; omp's default sends `high` (probed 2026-09-27), so the executor tier sets `thinking = "medium"`.
- Commit on `main` per repo with a pathspec; push after `git fetch` and a check of the ahead range.

## Review Focus

1. The memory search is down (embedder off, binary missing): the plan still runs, without skills, and says so in the planner prompt.
2. The planner names a skill that does not exist: the plan is sent back once, like an unknown tier.
3. Two boxes fold the same ledger: the page files come out byte-identical, so Syncthing sees no conflict.
4. A ledger line torn mid-write or from an older schema: the fold skips it and carries on.
5. Approve on a skill that is not _ready_, or whose name is already active: refused, nothing moved.

---

### Task 1: Tier `thinking` and the `[skills]` table

**Files:** Modify `background/coder.py` (`Tier`, `Catalogue`, `load_catalogue`, `argv_for`, `sandbox_argv`, `run_step`, `run_tier`), `background/tiers.toml`; Test `background/test_coder.py`.

**Interfaces — Produces:** `Tier.thinking: str = ""`; `SkillRules(passes: dict[str,int], control_every: int, context: tuple[str,...])`; `Catalogue.skills: SkillRules = SkillRules()`; `argv_for(..., thinking="")` appends `--thinking=<v>`.

- [ ] Test: `load_catalogue` on a toml with `thinking = "medium"` on an omp tier and a `[skills]` table round-trips both; `thinking` on a `claude` or `ctx` tier raises `CoderError`; an unknown `context` field or source raises; `argv_for(..., thinking="medium")` contains `--thinking=medium`, and without it contains no `--thinking`.
- [ ] Implement; thread `thinking=tier.thinking` from `run_tier` through `run_step` → `sandbox_argv` → `argv_for`.
- [ ] `tiers.toml`: `thinking = "medium"` on `openrouter-selfhost`; the `[skills]` table with the three settings and comments.
- [ ] Run `background/test_coder.py`, commit.

### Task 2: The no-tool-call guard

**Files:** Modify `coder.sandbox_profile`; Test `background/test_coder.py`.

omp 18.1.17 already retries an empty stop (3 times) and, with `features.unexpectedStopDetection`, classifies a text-only stop ("I will now…") and re-prompts it, capped at 3 (probed in print mode against a fake server, 2026-09-27). The classifier is the `smol` role; the sandbox profile names the run's own model, the one model the run is known to reach.

- [ ] Test: `sandbox_profile(root, model="hai/x")` writes `profiles/hai/agent/config.yml` holding `unexpectedStopDetection: true` and `smol: hai/x`.
- [ ] Implement (`sandbox_profile(root, model=MODEL)`), pass `model` from `run_step`. Run, commit.

### Task 3: The ledger

**Files:** Modify `coder.py` (`USAGE`, `record_attempt`, `_run_task`), `background/conftest.py`; Test `background/test_coder.py`.

**Produces:** `USAGE: Path = repo/.hai-shared/usage`; `record_attempt(row: dict, *, path: Path | None = None) -> None` appends to `USAGE/<hostname>.jsonl`, best effort. Row keys: `at, host, goal, task, class, skill, skill_source, skill_state, control, tier, model, runner, check ("pass"|"fail"), verdict ("keep"|"reject"), reason, cost_usd, seconds, session`.

- [ ] Test: an orchestrated run of two attempts (one rejected, one kept) leaves two rows with the fields above; conftest redirects `USAGE`.
- [ ] Implement; write the row right after the verdict inside `_run_task`, before the undo/commit. Run, commit.

### Task 4: The fold — `background/track_record.py`

**Files:** Create `background/track_record.py`, `background/test_track_record.py`.

**Produces:** `load_rows(directory) -> list[dict]`; `fold(rows, rules, staged: set[str]) -> dict[str, SkillRecord]`; `SkillRecord.contexts: dict[tuple, ContextRecord]` with `runs, passes, controls, control_passes, last_ok, last_at, last_reason, source, state`; `write_pages(records, pages_dir) -> list[Path]` (id `track-record-<skill>`, `generated_by: track_record`, deterministic content, written only when changed, stale ones removed); `write_summary(records, staged, path)`; `main()` = load, fold, pages, summary to `~/.local/state/hai/coder/skills.json`.

State per context: `trial` while `passes < rules.passes[source]` or the last run failed; else `ready` when the skill is still staged; else `trusted`. A context with controls reports `adds nothing` when the skilled pass rate does not beat the control pass rate.

- [ ] Tests: threshold per source (1 published pass trusted, 1 drafted pass trial, 3 drafted passes ready while staged, trusted once not staged); a failed last run drops back to trial; contexts split by class/model/runner and pool when `context` drops a field; control rows never count as runs; torn and foreign lines skipped; two folds of the same rows write byte-identical pages and the second writes nothing.
- [ ] Implement, run, commit.

### Task 5: The skill catalogue and the memory search

**Files:** Modify `coder.py` (`SkillRef`, `skill_catalogue`, `memory_hits`, `PLANNER_PROMPT`, `parse_plan`, `TaskRecord`), `hai-context/src/hai_context/memory/mcp_server.py` (`search` subcommand); Tests in both repos.

**Produces:** `SkillRef(name, source, path, description, staged)`; `SKILL_ROOTS: tuple[tuple[Path, str], ...]` = `(~/.agents/skills/staged, "drafted")`, `(~/.claude/skills, "curated")`, `(~/.agents/skills, "curated")`, plus installed plugins' skills as `"published"`; `skill_catalogue() -> dict[str, SkillRef]`; `memory_hits(goal, top_k=8) -> list[dict]` (`[]` when the binary is missing or fails); `TaskRecord.klass`, `.skill`, `.needs_skill: dict | None`.

- [ ] hai-context: `hai-memory search <query> [--top-k N]` prints a JSON list of `{id, title, score, skill_name, source, excerpt}`; test with the suite's fake embedder.
- [ ] coder: the planner prompt gains a "Skills you may name" block (skill hits and every staged skill, each with its record line) and "Notes from memory" (other hits' titles); a task JSON gains `class`, `skill`, `needs_skill: {"name", "docs": [urls]}`. `parse_plan` refuses an unknown skill name and a non-slug class (default `general`).
- [ ] Tests: unknown skill sent back once; staged skill listed even without a hit; memory binary missing → prompt says memory was unavailable, plan still runs.
- [ ] Run both suites, commit each repo.

### Task 6: Define, control and learn-first in the task loop

**Files:** Modify `coder.py` (`TASK_PROMPT`, `_run_task`, `orchestrate`, `draft_skill`), `hai-research/src/hai_research/cli.py` + `skills.py` (`skill-draft`, `Library.for_staging`); Tests in both repos.

- [ ] `TASK_PROMPT` gains `{skill}`: the SKILL.md body (frontmatter stripped, capped at 12,000 chars) under "Follow this skill".
- [ ] Control: a skilled task whose count of earlier skilled, non-control ledger rows is a multiple of `control_every` first runs once on its tier without the skill; checked, judged, recorded with `control: true`, then undone.
- [ ] learn-first: a task with `needs_skill` and no `skill` runs `hai-research skill-draft --root ~/.agents/skills --task … --doc …`; on success the task carries the staged skill as `drafted`, on failure it runs without one and the reason is kept on the task.
- [ ] `orchestrate` ends by calling `track_record.main()` (best effort).
- [ ] Tests: the executor prompt carries the skill body; a control run happens on the 1st skilled task with `control_every=1` and leaves no trace in history; a failed draft runs the task skill-less; hai-research `skill-draft` stages into `staged/` without a DECIDER.md.
- [ ] Run, commit each repo.

### Task 7: Skills tab and Approve in the avatar

**Files:** Create `hai-surface/src/hai_surface/skills.py`, `hai-surface/tests/test_skills.py`; Modify `gateway.py`, cockpit `app.js`/`index.html`/`style.css`.

- [ ] `skills.index()` reads the summary JSON (empty list when absent); `skills.approve(name)` refuses unless the summary says `ready` and the staged dir exists and no active dir of that name exists, then moves it and re-runs the fold.
- [ ] Gateway `skills` → `skills.index`, `skills.approve` → `skills.approved`, private channel like `library`.
- [ ] Cockpit: a third library tab "Skills": one row per skill (state, source, record line per context), Approve on _ready_ rows.
- [ ] Tests for refusal and move; one headless screenshot of the tab.
- [ ] Commit hai-surface.

### Task 8: Live run and docs

- [ ] Run `orchestrate` on the ledger fixture with Qwen3.8 through `openrouter-selfhost`; confirm plan fields, skill inline, ledger rows, fold page, summary, and the tab.
- [ ] Flip the doc's _planned_ markers to _built_, record what was measured, update D.51 and `background/CLAUDE.md`.
- [ ] Commit, push each repo.
