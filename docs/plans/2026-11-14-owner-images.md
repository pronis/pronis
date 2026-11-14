# Pictures from the owner's own engine

The owner, 2026-11-14, from OpenJarvis's web chat on his work laptop with the Image chip on: no picture came, and the model explained, wrongly, that images were switched off in `sharing.json`. He chose to route pictures through hai-context, like chat's `any-local`, over pinning the home box's door address in the laptop's config.

## Why it failed

- `image_generate` (EvolveJarvis 672970da, 2026-11-11) was built for the guest app and the phone: it posts to a door at `[speech] api_base`. The owner's desktop engine has no such address, and its `[tools] enabled` list does not offer the tool.
- hai-context serves pictures only behind the door (`guests.images`, `owner_lent`); nothing local answers `/v1/images/generations` for the owner's own engine, and nothing reaches a Tiiny held by another of his machines.
- With the chip on, the engine forces the named tool only when it is offered (`Orchestrator._tool_to_use`); otherwise the turn runs as plain chat and the model improvises an explanation.

## Chunks

1. **hai-context: a local image route.** `POST /v1/images/generations` for a local principal: the box named `image_box` when it is in `boxes.json` here (`BoxLane.image`, as the owner); otherwise `OwnLane.image`, which sends the same body to the door of the owner's node that lists a `box/<image_box>/` model (its `owner_lent` draws for him); otherwise 404 `no_image_box` with a message that says no AI box that draws pictures is reachable. Files: `src/hai_context/app.py`, `src/hai_context/own.py`, tests in `tests/test_own_boxes.py`, `tests/test_box_lane.py`; the new door call is recorded in hai-os `machine/contracts/test_every_outbound_route_is_fenced.py` as `OWN_PEER`. Done: tests for the three outcomes, hai-context gate, contracts tests.
2. **EvolveJarvis: the tool's local fallback and an honest chip.** With no `[speech] api_base`, `image_generate` posts to the engine's own model endpoint (`[engine.llamacpp] host`, hai-context on a HAI OS box) with the `LLAMACPP_API_KEY` bearer; a door address still wins (guest app, phone). A turn whose `use_tool` names a tool the engine does not offer answers with one line saying so instead of running the model. Files: `src/openjarvis/tools/image_tool.py`, `src/openjarvis/agents/orchestrator.py`, their tests. Done: new tests red before, green after; engine tests/tools, tests/agents, tests/server, tests/security; ruff.
3. **hai-os: every box offers the tool.** `image_generate` joins `ENABLED_TOOLS` in `machine/install/engine_config.py` and `install.sh` (a box gets it on an install rerun or from the setup card). Done: `test_engine_config.py`, this box's config applied, gateway restarted, a picture made from the web chat on the work laptop through the home box's Tiiny.
4. **Docs.** hai-context `README.md` (images line), `docs/sharing.md` (the owner's own engine), `docs/models.md` or the chat page the Image chip is explained on.

## State

- 2026-11-14: plan written; chunks 1 and 2 started.
- Chunk 1 done: hai-context 30bfa78 (suite 1078 passed), contract entry hai-os ae90ef2 (contracts 91 passed). hai-context not yet restarted.
- Chunk 2 done: EvolveJarvis 70c9d857 (tests/tools, agents, server, security: 3867 passed; tests/security flakes about 1 run in 6-8 on approval-store tests with "cannot commit - no transaction is active", in files this change does not touch; root cause under investigation).
- Chunks 3 and 4 done: hai-os 5a75515 (`image_generate` in `ENABLED_TOOLS` of engine_config.py and install.sh, test_engine_config 18 passed; docs/models.md and docs/sharing.md). This laptop's `~/.openjarvis/config.toml` lists the tool.
- Live, 2026-11-14 15:06 on the work laptop (no box plugged in here): hai-context restarted; `POST /v1/images/generations` as `evals` returned 200 and a 411 KB PNG in 23.6 s, drawn by the home computer's Tiiny through its door (own lane).
- Security flakes fixed: EvolveJarvis e88eafea (ApprovalStore lock around its shared SQLite connection; new two-thread test red 3/3 without it) and 88bff8bb (gate tests patched a GmailConnector class made stale by a connector reload in test_weather). Slice tests/tools+agents+server+security 3 runs 3870 passed.
- Live, 17:30: gateway restarted (`Model:  any-local`); an Image-chip turn as `evals` through :8000 returned 200 in 57 s and wrote a 400 KB PNG to `~/.openjarvis/images/`. A first try at 17:30 got 500 because hai-context was being stopped mid-request by another caller (not this session); the PNG of that try was still written.
- Not run: the hai-os `./.conductor-check`, since a peer session's uncommitted work (git_sync, companions, docs) sits in the tree; install and contracts tests 109 passed. hai-context gate passed (`OK: ruff pytest`, 1078).
- Left for the owner: reload the web chat and try the Image chip.
- Open: EvolveJarvis `tests/tools/test_tool_registration.py::test_all_builtin_tools_registered` fails when that file runs alone (42 tools missing: nothing imported `openjarvis.tools` before the autouse registry clear, and the reload loop swallows errors); it passes in the full slice. Suggested fix: import `openjarvis.tools` at the top of `_reload_tool_modules`.
