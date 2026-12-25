# How to find out what is broken

Something is not answering. This gets you from that to a named fault, cheapest check first.

## 1. Ask the two questions separately

They fail differently.

```sh
machine/boot/pronis_cli.py status     # is the unit up?
machine/doctor/doctor         # what did the part actually say?
```

`pronis status` reads real `systemctl --user` state plus each service's own health path, so a wedged process (unit `active`, port dead) shows up the same as a stopped one.

`doctor` asks every part of the composition, including the six that systemd never holds. It prints each answer **verbatim**: the HTTP status line and the first bytes of the body, the exact `OSError`, the stat of a file. That verbatim line is usually the whole diagnosis.

`doctor` exits `0` when every _wired_ part is up, and writes a JSON twin to `machine/doctor/last.json`. To judge only part of the board:

```sh
machine/doctor/doctor --require context,senses
```

## 2. Read the status the doctor gave you

|            |                                                              |
| ---------- | ------------------------------------------------------------ |
| `up`       | answered the way its own supervision config expects          |
| `impaired` | there, and answered wrongly — wedged, empty, mispermissioned |
| `absent`   | nothing there at all: not started, not built, not minted     |
| `missing`  | an optional program never installed here, or the engine's own advice: a note, no fault |

The distinction that matters is between `impaired` and `absent`. `impaired` is a live process you can fix; `absent` is a missing one you must install or start. A `503` from a model server still loading its weights, a token file that exists but is world-readable, and a unit `active` whose port never opened are all `impaired`, and all invisible to a boolean health check.

A row marked `wired: false` in `last.json` is a part nothing in the composition calls yet (voice, texting, research, the anneal store). Absent is its correct state, so it never fails the exit code. It is still printed, so that a piece not built yet stays visible.

### The same board in the cockpit

The **System** panel shows the doctor's last answer without a terminal. Its first line reads "N of M up, checked Xm ago": the parts that answered, and the age of the doctor's last run. Below it is one row per part: the part's name and its status, `up`, `impaired` or `absent`, coloured to match. A part nothing in the composition calls yet has "(unwired)" after its status, for example `absent (unwired)`, which is its correct state. The part's raw probe output, the verbatim line described above, is not a column: hover the name or the status to read it.

The impaired strip in the cockpit's header reads the same report. Each part not `up` becomes a red chip with its status and how long ago it was asked, for example `voice impaired · 12s ago`. While the cockpit is open, every red part is asked again once a minute, so its chip goes away by itself once the part answers. Parts that were up are not asked again, except that a red `engine: …` row asks the engine's own doctor again for all its rows at once: run the doctor to look at the whole system. An unwired part that is `absent` gets no chip.

A `missing` part (`agent launchers`, when Claude Code or omp is not installed) is an amber chip under the label "missing" instead; the engine's own advice, such as `engine: Security profile`, is an amber chip under "advice". The strip turns amber rather than red; the title's dot stays green, since a program not installed is no fault of the interface, and its hover lists it.

## 3. Match the exact text

Four failures worth recognising on sight:

| What you see | What it is |
| --- | --- |
| `Server dependencies not installed.` in `pronis-gateway.service`, crash-looping | EvolveJarvis was synced without `--extra server`. `uv sync --locked --extra server` in `engine/`. |
| `Requested engine 'llamacpp' is unavailable` | The `[engine.llamacpp] host` went into a config file OpenJarvis does not read. Ask the engine which one it reads: `engine/.venv/bin/python -c 'from openjarvis.core.paths import get_config_path; print(get_config_path())'` |
| `research impaired — No module named 'openjarvis'` | The doctor ran under a python without the engine venv. It re-execs itself under `engine/.venv/bin/python` when it can find one, so this line means it could not. |
| `No model available on engine.` from `jarvis ask`, after `Default engine 'llamacpp' is unavailable; using 'vllm'` | `LLAMACPP_API_KEY` is not exported in your shell. `env LLAMACPP_API_KEY="$(cat ~/.config/pronis/tokens/gateway)" …/jarvis ask "…"` |

## 4. If a part is silently missing rather than failing

Suspect a `ConditionPathExists`. A unit whose condition is unmet is _skipped_: `systemctl --user status` reports it inactive with no error, and the journal says nothing at all. Two do this by design:

- `pronis-llama-server` with no model backend built (`machine/install/model-backend.sh`),
- `pronis-cockpit` with no token file minted (`machine/install/install.sh` step 4).

`pronis_cli.py status` and `doctor` name them. The journal will not.

Two more parts have no unit at all, on purpose. They are flagged `--` with the reason rather than dropped:

- `voice` is a one-shot CLI plus an idle batch job, with no daemon.
- The MCP servers (`jarvis mcp serve`, `pronis-hands`) speak JSON-RPC over stdio, one process per client, so there is no listener to keep up.

## 5. Only then read the journal

```sh
journalctl --user -u pronis-context.service -n 50 --no-pager
systemctl --user status pronis.target
```

Read it last because it tells you what a process said on its way down, and by then you already know which process to ask.

## 6. Prove the hop, not just the health

A green board can still be wrong in one way: the engine reaches the model **around** `context` instead of through it. Health checks stay green while the context window, the ledger, KV slots and escalation are silently skipped.

```sh
machine/doctor/smoke
```

`smoke` builds a throwaway venv, installs the networked sidecars from their own repos, starts everything, and counts the `POST /v1/chat/completions` lines in the proxy's own access log around a real completion. It fails when the count does not move:

```
smoke: FAIL — the completion never crossed context (:18701)
```

Nothing it creates outlives the run. `--systemd` boots via the real units instead, which talks to your live session bus: a review-day command, never an unattended one.

The port is what keeps the hop honest: no Pronis process may take a port OpenJarvis's engine registry probes by default (`8080` is `mlx`'s, `30000` `sglang`'s, `11434` `ollama`'s). Put `llama-server` on `8080` and discovery finds it directly. That is the bypass, and `machine/contracts/test_engine_reaches_the_proxy.py` is the test that holds the line.

## Reference

`machine/doctor/README.md` — every probe, and what each one calls. `machine/boot/README.md` — the twelve units, their ordering and health paths. `machine/install/README.md` — the six install steps each of these depends on.
