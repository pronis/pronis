# hai-os

Composition root of HAI OS — the local-first cognitive AI OS built around
[OpenJarvis](https://github.com/open-jarvis/OpenJarvis) (fork: EvolveJarvis, branch
`evolve`) and a set of sidecar repos (`hai-surface`, `hai-context`, `hai-senses`,
`hai-voice`, `hai-texting`, `hai-research`, `hai-hands`).

This repo owns what no sidecar owns: the build rules, contract tests against the
engine, the hardware profile, the installer and one-command boot, the background
operator and its gates, the policy evaluator, the alignment evals and constitutions,
`SYSTEM.md` (the map the system reads to change itself), and the week report.

- [`RULES.md`](RULES.md) — the rules every build-week task reads first.
- [`machine/`](machine/) — contract tests, profiles, runbooks, policy, review dir.
- [`machine/install/install.sh`](machine/install/install.sh) — the one command that
  builds a box from a fresh account: repos, deps, token, units, engine config
  (including the trust dial's approval bars, `--trust`), doctor.
- [`scripts/rebatch-hai-week.py`](scripts/rebatch-hai-week.py) — regroups the
  conductor queue into batches (edits the private vault; run unsandboxed).
- `.conductor-check` — the gate conductor runs after every task commit here.

`~/Documents/GitHub/nexus` is the archived v0.3 prototype: read-only source material.
