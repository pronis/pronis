# EvolveJarvis upstream sync

The owner asked for the latest OpenJarvis in EvolveJarvis (2026-11-26). `evolve` (01856012) sits on upstream 72033b8e (2026-08-31); upstream `main` is now 556ddf32, 328 commits ahead, 529 files changed. Among them are about twenty security fixes (filesystem allowlists in tools, SSRF and redirect checks, scanners without Rust, auth on `/openapi.json`, CORS, dependency advisories). A dry merge (`git merge-tree`) conflicts in 56 files, including the files patches #2–#5 live in.

`PATCHES.md` says to rebase the patch series onto upstream. That no longer fits: `evolve` carries 520 commits over `main`, 31 of them merges. The sync is a merge of `upstream/main` into `evolve`, and `main` then moves to upstream as the pristine tracking branch.

## Chunks

0. **Baseline and worktree.** A worktree at `~/.cache/hai-wt/evolve-sync`, detached at `evolve`, with its own venv (`uv sync --extra dev`, then `maturin develop`, per EvolveJarvis `CLAUDE.md`). Run the test gate and the invariant gate there before merging. Done when both counts are written under State.
1. **Merge, security core.** `git merge upstream/main` in the worktree. Resolve `tools/_stubs.py`, `tools/__init__.py`, `agents/_stubs.py`, `security/scanner.py`, `security/ssrf.py`, `rust/crates/openjarvis-security/src/scanner.rs`, `server/agent_manager_routes.py`, `server/app.py`, `server/routes.py`, `cli/serve.py`, `cli/ask.py`, `mcp/loader.py`, `core/credentials.py` and their tests. Rule: upstream's fix is kept, and our patch is re-applied on top behind its flag, flags off still meaning upstream. Done when the invariant gate passes and `test_ssrf.py`, `test_data_boundary_audit.py`, `test_serve_tools.py`, `test_routes.py`, `test_tool_registration.py` pass.
2. **Merge, the rest of Python.** `agents/orchestrator.py`, `analytics/client.py`, `connectors/{gmail,google_tasks}.py`, `engine/_openai_compat.py`, `speech/voice_io.py`, `telemetry/instrumented_engine.py`, `tools/{browser,knowledge_search,web_search}.py`, `docs/telemetry.md` and their tests. Done when those test files pass.
3. **Merge, frontend.** The 18 `frontend/` files and `frontend/src-tauri/{Cargo.lock,src/lib.rs}`. Done when the frontend's own tests and build pass.
4. **Locks.** `pyproject.toml` merged by hand, `uv.lock` regenerated with `uv lock`, never hand-merged. Done when `uv sync --extra dev` and `maturin develop` succeed from the new lock.
5. **Gate.** Full test gate, invariant gate, `ruff check src/ tests/`. Done when the pass count is at least the chunk-0 baseline plus the new upstream tests, and every failure belongs to the three environment classes in EvolveJarvis `CLAUDE.md`.
6. **Land.** `PATCHES.md` gets the new upstream base and the merge-not-rebase rule. Commit the merge in the worktree, move `evolve` to it, push `evolve` to Forgejo, move `main` to 556ddf32 and push it. git_sync then levels the live checkout, runs `uv sync` and the Rust build for the changed lock, and restarts hai-gateway on its own busy checks (Talk turn, managed agent, coding run). Done when hai-gateway has restarted onto the merge and answers on :8000.

## Constraints

- The live checkout (`hai-os/EvolveJarvis`, the gateway's code) is not touched until chunk 6; all work happens in the worktree.
- Patches #2–#5 hold the security contract; a conflict there is resolved by reading both sides, never by taking one side whole.
- Commits are code and tests only, never a real name (EvolveJarvis `CLAUDE.md`).
- Tests run unsandboxed.

## State

- 2026-11-26: plan written.
