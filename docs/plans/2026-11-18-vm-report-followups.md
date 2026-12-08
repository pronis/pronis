# VM report follow-ups

A collaborator ran HAI OS in a headless Ubuntu 24.04 VM from 29 October to 18 November 2026 and wrote up fifteen issues plus a 7 November source audit. Each was checked against HEAD on 2026-11-18. The guide that came out of it is `docs/how-to/run-hai-os-in-a-vm.md`.

## Status at HEAD (2026-11-18)

| # | Issue | Status | Where |
| --- | --- | --- | --- |
| 1 | Companion installer fails on a box without `unzip` | fixed 2026-11-18: stops that app before downloading, names the package | `machine/install/companions.sh` `needs_unzip` |
| 2 | OpenJarvis UI launcher fails `npx: not found` | fixed 2026-11-18: named error before the build | `machine/boot/openjarvis-open.sh` |
| 3 | `hai-window.service` restart-loops on a headless box | open, documented workaround (mask) | `machine/boot/units/hai-window.service` |
| 4 | Launchers assume `omp` and `claude` exist | partial: omp warned by install, doctor checks each launcher starts and reads an uninstalled one as `missing` (amber, 2026-11-20); no auth check, no claude check in install | `install.sh:706`, `doctor.py:170` |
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

The owner, 2026-11-20: items 6, 9, 10 and B wait until the collaborator opens their PRs. Also done that day: a launcher that is not installed reads `missing` (an amber note in the cockpit), not `impaired` (item 4).

- **3. Headless avatar.** Options: a setting `HAI_HEADLESS` (install masks the unit), or the window waits for a display itself instead of exiting. A plain `ConditionEnvironment=` would skip the window on a desktop box whose login imports `WAYLAND_DISPLAY` after `hai.target` starts, so it is not a fix.
- **6. Observe outside the scheduler.** Its own timer, as the collaborator did, or keep it a job and make a scheduler pause leave no-model jobs running.
- **9. Commands from chat.** Add `shell_exec` to `ALWAYS_ASK` (an approval card per command), or keep chat command-free and point to Talk and the coding lane.
- **10. Provider errors.** Name hai-context and the upstream provider in the error instead of `llamacpp`; a bounded retry or fallback on 429/5xx in hai-context.
- **B. Screenshots to the agent.** Carry image blocks through the MCP adapter, with taint metadata.
- **A, C** are design limits already documented (A) or partly intended (C: `paraphrased` is the weaker grade); revisit only if a run shows the cost.
- **Upstream the collaborator's own fixes:** their worktrees hold `fix/vm-install` (observer timer, headless opt-in, prerequisite checks) and `feature/claude-code-readiness` (`16e4e7d`). Ask for them before building 3, 4 or 6 again.

## Plan: walk the VM path end to end (2026-11-19)

The owner asked for the product to point to the VM route and support it fully, proven by installing HAI OS from scratch in a Linux VM on his laptop.

1. **Docs links** — done (`89fbf69`): `docs/tutorials/first-box.md` points a VM or SSH-reached box at the guide's tunnel section.
2. **From-scratch VM run** — done 2026-11-19, 54 min; its findings fixed in `243731a`, `b27b92c`, `433372b`, `0fbecfc`. (Sonnet subagent, writes only under `~/vm-test/`). Ubuntu 24.04 cloud image under QEMU/KVM with user networking (SSH on host `127.0.0.1:2222`), 4 GB memory plus a guest swap file, since the host runs with little memory to spare. The repositories come from bare mirrors of the local checkouts served by `git daemon` on host loopback (`HAI_GIT_BASE=git://10.0.2.2:9418`), so no Forgejo credential enters the guest; the Forgejo sign-in path is out of scope. It follows the VM guide and the tutorial literally as a newcomer, opens the cockpit from the host through a tunnel in a headless browser, and records every place the docs or the installer fall short. Done when: install, model, a doctor run, the cockpit reached from the host and one chat round trip are each passed or failed with the exact error. The run is now a committed script, `machine/scripts/vm-fresh-install.sh` (with `machine/scripts/vm_probe.py`), written for the renamed repositories and the public GitHub clone; its first boot run is still owed.
3. **Fixes from the run, and the product pointing to the route** — done 2026-11-19: a second run from a fresh overlay at `0fbecfc` passed with only documented commands (install first try, avatar masked with 0 restarts, anneal installed, the SSH hint printed, cockpit and a chat through the 28704/28700 + `gw=` tunnel with no proxy). Its three leftovers were fixed 2026-11-20: the gateway starts with no model (`--allow-engine-down`, so a local model is optional), voice is an optional setup-card companion on CPU torch (1.7 GB instead of 6.1 GB, never downloaded unticked), and the push-refusal hint prints a token page only for an http(s) remote. Chunk 3's scope was: the installer, run over SSH, ends with the host-side tunnel and open commands; the guide covers a host that runs HAI OS itself (its own ports 18704 and 18700 are taken, so the tunnel uses other local ports and the page gets `?gw=`); each defect from chunk 2 gets its fix and test. Done when: a second VM run from a fresh overlay passes with no step outside the docs.
4. **Re-run with the committed script, after the rename** — done 2026-12-08 in two runs (`machine/scripts/vm-fresh-install.sh --probe --model --keep`, 4 GB guest plus swap, 4 CPUs, CPU model, from public GitHub): every step through `install.sh`, the model backend and `pronis.target` passed first try both times. The first run's three defects and one the second run found are fixed, each with a test: (a) `haictl.py status` died with `ModuleNotFoundError: No module named 'openjarvis'` under the system `python3` (`17206317`); (b) the doctor looked for texting, research and hands under the old `hai-` folder names (`7e8369a4`); (d) `haictl status` exited 1 on a box without a desktop, over the avatar window the installer masks there and `activitywatch sync` with no ActivityWatch installed: both now read `off` (`abe68cd9`), and the doctor's masked window is `off` instead of its first red line (`27d45e35`); (c) the cockpit chat got no answer within 420 s because every chat took about nine minutes: the engine put the minute in the system prompt, chat templates put the tool list after it, so each new minute made the model re-read all 9,772 tokens at 18 tokens a second. The engine now names only the date there and puts the minute on the user's message (engine `ab7f3688`); in the guest the second of two chats a minute apart read 31 tokens and answered in 7.3 s, the first still about nine minutes, so the probe waits 900 s. The doctor's remaining rows on a guest are expected and listed in the VM guide: texting absent (a private repository), hands absent (not enabled), no vault, the agent launchers missing.
