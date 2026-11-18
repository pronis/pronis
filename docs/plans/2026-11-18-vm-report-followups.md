# VM report follow-ups

A collaborator ran HAI OS in a headless Ubuntu 24.04 VM from 29 October to 18 November 2026 and wrote up fifteen issues plus a 7 November source audit. Each was checked against HEAD on 2026-11-18. The guide that came out of it is `docs/how-to/run-hai-os-in-a-vm.md`.

## Status at HEAD (2026-11-18)

| # | Issue | Status | Where |
| --- | --- | --- | --- |
| 1 | Companion installer fails on a box without `unzip` | fixed 2026-11-18: stops that app before downloading, names the package | `machine/install/companions.sh` `needs_unzip` |
| 2 | OpenJarvis UI launcher fails `npx: not found` | fixed 2026-11-18: named error before the build | `machine/boot/openjarvis-open.sh` |
| 3 | `hai-window.service` restart-loops on a headless box | open, documented workaround (mask) | `machine/boot/units/hai-window.service` |
| 4 | Launchers assume `omp` and `claude` exist | partial: omp warned by install, doctor checks each launcher starts; no auth check, no claude check in install | `install.sh:706`, `doctor.py:170` |
| 5 | Doctor probes the sleeping embed backend | fixed (`21396a3`) | `doctor.py:132` |
| 6 | Pausing the scheduler stops the dashboard snapshot | open (observe is a scheduler job) | `background/jobs.toml` `[jobs.observe]` |
| 7 | Cockpit launchers expect `~/.local/share/hai/root` | fixed (`0048ab3`, D.122) | `machine/boot/install.sh` |
| 8 | Setup "done" and a green doctor overread | partial: some doctor rows label their depth; install's ending has no required/optional summary | `install.sh` end |
| 9 | `shell_exec` in plain chat refused, no card | by design today: chat asks only for `ALWAYS_ASK` | EvolveJarvis `approval_policy.py` |
| 10 | Cloud errors labelled `llamacpp`; no retry on 429/5xx | open | EvolveJarvis `engine/_openai_compat.py:~253`; hai-context `app.py` |
| 11 | `ctx-flash` model missing from the passthrough allowlist | fixed in defaults; an `HAI_CLOUD_PASSTHROUGH` override still replaces the list | hai-context `cloud.py` |
| 12 | A friend's shared model is not discovered | partial: Sharing panel adds one by address; no discovery of shared-in nodes | `docs/sharing.md` |
| 13 | Sync blocked by local edits, no git author, refused pushes | partial: `hai.push false` exists; install now warns on a missing author (2026-11-18) | `git_sync.py`, `install.sh` |
| 14 | Journal fails with no `HAI_JOURNAL_DIR` | partial: clear message, no default | `hai-surface day.py` |
| 15 | Cockpit lost with healthy services | VM access (tunnel), documented | the how-to, step 4 |
| — | Linger never set or checked; a headless box stops its services at logout | install now warns (2026-11-18); found while writing the guide | `install.sh` |
| A | hai-context scroll eviction does not shrink the forwarded prompt | still true, and its README says so | hai-context `README.md:66` |
| B | MCP adapter drops image blocks (hai-hands screenshots) | still true | EvolveJarvis `tools/mcp_adapter.py:69` |
| C | Research grades any sourced non-numeric claim `paraphrased` unchecked | still true | hai-research `wiki.py:38`, `synth.py` `verify` |

## Open, each needs the owner's call

- **3. Headless avatar.** Options: a setting `HAI_HEADLESS` (install masks the unit), or the window waits for a display itself instead of exiting. A plain `ConditionEnvironment=` would skip the window on a desktop box whose login imports `WAYLAND_DISPLAY` after `hai.target` starts, so it is not a fix.
- **6. Observe outside the scheduler.** Its own timer, as the collaborator did, or keep it a job and make a scheduler pause leave no-model jobs running.
- **9. Commands from chat.** Add `shell_exec` to `ALWAYS_ASK` (an approval card per command), or keep chat command-free and point to Talk and the coding lane.
- **10. Provider errors.** Name hai-context and the upstream provider in the error instead of `llamacpp`; a bounded retry or fallback on 429/5xx in hai-context.
- **B. Screenshots to the agent.** Carry image blocks through the MCP adapter, with taint metadata.
- **A, C** are design limits already documented (A) or partly intended (C: `paraphrased` is the weaker grade); revisit only if a run shows the cost.
- **Upstream the collaborator's own fixes:** their worktrees hold `fix/vm-install` (observer timer, headless opt-in, prerequisite checks) and `feature/claude-code-readiness` (`16e4e7d`). Ask for them before building 3, 4 or 6 again.
