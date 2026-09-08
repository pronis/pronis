# hai-os

- Composition root of HAI OS; read `RULES.md` before any task — it names repos, ports, gates and hard stops.
- Python lives under `machine/`, `background/`, `memory/`; run with EvolveJarvis's venv (`~/Documents/GitHub/hai-os/EvolveJarvis/.venv/bin/python`), stdlib + openjarvis + pytest only.
- The v0.3 prototype in `~/Documents/GitHub/nexus` is read-only source material; never extend its `start.sh`, `core/` or `channels/`.
- Never read a prose bullet of `RULES.md`/`SYSTEM.md` one physical line at a time — they wrap, and the parse silently returns part of the list (`rules_ports` did for a week, `83d1b52`).
- A check over a parsed table or bullet asserts its population is non-empty before asserting anything about the contents; a subset or `all()` over nothing passes.
- Commit on `main`; never push from a conductor child.
- A cockpit browser check serves fixtures, not the snapshot: render `background/observe.py`'s real output before calling a layout done.
