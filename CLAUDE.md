# hai-os

- Composition root of HAI OS; read `RULES.md` before any task — it names repos, ports, gates and hard stops.
- Python lives under `machine/`, `background/`, `memory/`; run with EvolveJarvis's venv (`~/Documents/GitHub/hai-os/EvolveJarvis/.venv/bin/python`), stdlib + openjarvis + pytest only.
- The v0.3 prototype in `~/Documents/GitHub/nexus` is read-only source material; never extend its `start.sh`, `core/` or `channels/`.
- Never read a prose bullet of `RULES.md`/`SYSTEM.md` one physical line at a time — they wrap, and the parse silently returns part of the list (`rules_ports` did for a week, `83d1b52`).
- A check over a parsed table or bullet asserts its population is non-empty before asserting anything about the contents; a subset or `all()` over nothing passes.
- Desktop-facing code detects the compositor, never the distro: `HYPRLAND_INSTANCE_SIGNATURE` for the Hyprland/Omarchy path, `/usr/share/omarchy` only for Omarchy-specific policy (`hai-surface/window/hypr.py`).
- Hyprland 0.56+ takes commands as Lua over `hyprctl repl` (which prints the return value; `eval` prints `ok`); `hyprctl keyword windowrule` is rejected outright there.
- Rules go through `hl.window_rule{...}`, never `set_prop`, which accepts any `prop` name and silently does nothing; a rule carrying one unrecognised field is dropped whole, so set one field per rule.
- A transparent window on Omarchy is a grey slab until its class is opted out of `decoration.blur` — judge any desktop surface from a `grim` capture, never from the page in a browser.
- A tier or seam is unproven until the real binary answers it once: a fake in `tests/support/` records its author's guess, not a contract (`hai-context` called a `retrieve_relevant` that never existed).
- Sidecar auth is per principal: `auth.principal()` names the caller from `~/.config/hai/tokens/<principal>`; a box with only the legacy `~/.config/hai/token` authenticates that secret as `gateway`.
- Only `gateway` may drive hai-context's cloud escalation lane; the 403 lives at `escalate()`'s entrance in `hai-context/src/hai_context/app.py`, never at a call site.
- Write anneal only through this composition's own store (`HAI_ANNEAL_MCP_COMMAND` on `hai-gateway.service`); the owner's store has a server holding it, and two servers unlink each other's WAL.
- Commit on `main`; never push from a conductor child.
- A cockpit browser check serves fixtures, not the snapshot: render `background/observe.py`'s real output before calling a layout done.
- `machine/install/test_model_backend.py` pulls 610 MB into `/tmp` (a 7.6 GB tmpfs); a full gate run on a box with stale `pytest-of-*` GGUFs there fills it and earlyoom kills `llama-server`.
