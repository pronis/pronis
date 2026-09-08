# hai-os

- Composition root of HAI OS; read `RULES.md` before any task — it names repos, ports, gates and hard stops.
- Python lives under `machine/`, `background/`, `memory/`; run with EvolveJarvis's venv (`~/Documents/GitHub/hai-os/EvolveJarvis/.venv/bin/python`), stdlib + openjarvis + pytest only.
- The v0.3 prototype in `~/Documents/GitHub/nexus` is read-only source material; never extend its `start.sh`, `core/` or `channels/`.
- Commit on `main`; never push from a conductor child.
