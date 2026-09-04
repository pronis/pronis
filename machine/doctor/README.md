# machine/doctor — what every part of the composition actually says

Two scripts, both stdlib-only, both runnable on a box with nothing started.

- `hai-doctor` — asks every part of the composition and prints its answer
  **verbatim**: the HTTP status line and the first bytes of the body, the exact
  `OSError`, the stat of a file. Never a summary; a summary is exactly where the
  one detail that names the fault goes missing. Writes a JSON twin to
  `machine/doctor/last.json` (gitignored — it is a run artifact).
- `hai-smoke` — a fresh venv in a temp dir, the networked sidecars installed
  from their own repos, everything started, then `hai-doctor` asked whether they
  answer. Nothing it creates outlives the run.

`haictl status` (D4) answers a different question and stays: *is the unit up*.
This answers *what did the part say*, including for parts systemd never holds.

## Statuses, and why the last two differ

| | |
|---|---|
| `up` | answered the way its own supervision config expects |
| `impaired` | there, and answered wrongly — wedged, empty, mispermissioned |
| `absent` | nothing there at all: not started, not built, not minted |

`impaired` is the state a boolean health check loses. A `503` from a
llama-server still loading its weights, a token file that exists but is
world-readable, a unit `active` whose port never opened: each is a live process
you can fix, not a missing one you must install.

## `wired` — the honest capability flag

Every row in `last.json` carries `wired`. It is `false` for a part nothing in
the composition calls yet — voice (a per-call CLI and an idle batch job, no
daemon), texting (parsers, no listener), research (a library that reaches the
model through the context proxy), and the anneal MCP store. An unwired part
that is absent is its correct state, so it never fails the exit code. It is
still printed: a piece that has not been built yet stays visible (PRD R12)
rather than dropping out of the picture.

Exit code: `0` when every **wired** part is up. `--require context,senses`
narrows the judgement to exactly the named parts (substring match) — that is how
`hai-smoke` asserts its own scope green without demanding a model server it
never started. A red run prints the first red line again at the bottom.

## The port table is D4's

`load_port_table()` reads `machine/boot/units/*.service`: each unit's
`ExecStartPost=… wait-healthy.sh <url> <timeout> <mode>` is the URL that unit
already blocks its own start on, and `${LLAMA_PORT}` resolves from that unit's
own `Environment=` lines. The table in `doctor.py` is the fallback used verbatim
when `machine/boot/units/` is absent — one port table, D4's, not two that drift.

## The shared local token

Read in-process from `~/.config/hai/token` (`HAI_TOKEN_FILE` overrides, same
convention as every sidecar) and sent as `Authorization: Bearer` to `127.0.0.1`
only, for the three ports that authenticate. It is never printed, never written
to the JSON twin, and never passed on a command line (Spec 2 rule 5) — the token
row reports size and mode, and flags anything looser than `0600` as `impaired`.
`~/Documents/vault` is probed with `os.access` and an entry count: whether the
vault is readable, never what is in it.

## Running it

```sh
machine/doctor/hai-doctor                          # the whole composition
machine/doctor/hai-doctor --require context,senses # judge those two only
machine/doctor/hai-smoke                           # install from repos, boot, assert
machine/doctor/hai-smoke --systemd                 # boot via D4's units — review day only
```

`--systemd` is not the default on purpose: `systemctl --user` talks to the
owner's live session bus, which an unattended task must never touch.

## A real run, verbatim

`hai-smoke`, 2026-09-04, this box, sandboxed, nothing else running (12s):

```
hai-smoke: venv in /tmp/claude-1000/hai-smoke.yh4Tqj
hai-smoke: installing hai-context
hai-smoke: installing hai-surface
hai-smoke: installing hai-senses
hai-smoke: doctor
openjarvis server   absent   — GET http://127.0.0.1:8000/health -> URLError: <urlopen error [Errno 111] Connection refused>
model endpoint      absent   — GET http://127.0.0.1:8080/health -> URLError: <urlopen error [Errno 111] Connection refused>
surface :18700      up       — GET http://127.0.0.1:18700/ -> 426 Failed to open a WebSocket connection: invalid Connection header: close. You cannot access a WebSocket server directly with a browser. You need a WebSocket clie…
context :18701      up       — GET http://127.0.0.1:18701/healthz -> 200 ok
senses :18702       up       — GET http://127.0.0.1:18702/healthz -> 200 {"ok": true, "pending": 0}
voice               up       — ~/Documents/GitHub/hai-voice/src/hai_voice: readable directory, 11 entries
texting             up       — ~/Documents/GitHub/hai-texting/src: readable directory, 1 entries
research            up       — ~/Documents/GitHub/hai-research/src/hai_research: readable directory, 20 entries
shared local token  up       — /tmp/claude-1000/hai-smoke.yh4Tqj/token: 65 bytes, mode 0600
anneal mcp          up       — ~/.local/bin/anneal-memory: executable, present (not invoked)
vault               up       — ~/Documents/vault: readable directory, 39 entries

json twin: /tmp/claude-1000/hai-smoke.yh4Tqj/doctor.json
hai-smoke: OK — context,senses,surface all up
```

The three sidecars are the whole of what a sandboxed run can prove: the
openjarvis gateway and llama-server are not started by `hai-smoke` (llama.cpp is
built by hand per `machine/TIINY.md`, and `jarvis serve` wants a model behind
it), so they stay honestly `absent` in the table and outside `--require`. The
first run of this script found a real defect and not a fake one — `hai-context`
died on `OSError: [Errno 30] Read-only file system: '~/.local/share/hai'`, which
is why every sidecar's state path is now redirected into the temp dir.

**On a real box**, after `machine/boot/install.sh` and `systemctl --user start
hai.target`, `hai-doctor` with no arguments must exit `0`. Nothing inside a
sandboxed task can prove that (own network namespace, no session bus,
RULES.md) — it is a review-day step, same as D4's first boot.

## Tested

`test_doctor.py` drives every probe against injected fakes: each of `up`,
`impaired` and `absent` for HTTP (including the WS-only endpoint whose `426` is
*up*), the token file (missing, empty, world-readable, good), a path (missing,
unreadable, readable) and a command; the bearer sent only to the parts that
authenticate; D4's port table read, its `${VAR}` resolved, and the fallback used
when the units directory is gone; the exit code with and without `--require`;
and that neither the printed table nor the JSON twin ever contains the token.
