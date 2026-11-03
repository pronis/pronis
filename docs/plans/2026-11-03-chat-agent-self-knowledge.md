# The chat agent knows its own machine, from the first start

Status: agreed and built 2026-11-03; results below. Written after the owner asked that the cockpit's chat agent check for sync updates and explain the interface well, on the local model (Nemotron 3 Nano 4B) and its few tools, without being overloaded.

## What was found

- **A fresh install gives the chat agent no persona.** `install.sh` wrote no `[memory_files]`, so the engine reads `<config dir>/SOUL.md` and `USER.md`, which nothing creates: the whole system prompt is upstream's "You are OpenJarvis". Upstream's 4000-character soul cap would also cut the real constitution head and tail. On the owner's box the config names the raw `machine/alignment/proposals/SOUL.md`, so tag headings such as `### Code, Memory, Trusted` reach the model as text, while the composed `~/.openjarvis/personas/owner/` that `compose.py` writes is read by nothing.
- **The prompt never mentions the cockpit.** "What you are running on" in `SOUL.shared.md` covers the memory tiers, research, notify and code, and nothing about panels, their `?` pages, the setup card, sync or updates.
- **The interface docs are reachable, but only by luck.** The `docs-index` job puts every `.md` into the knowledge store (9,194 `hai-os-docs` chunks on omarchy, beside 54,869 mail chunks) and `knowledge_search` is enabled, but nothing tells the model to look there or to filter by source. No `.html` doc is indexed, the handbook `docs/HAI-OS.html` included.
- **No tool sees sync or health.** git_sync records only problems (`~/.local/state/hai/notices.json`) and its journal; the doctor writes `machine/doctor/last.json`; setup is `setup_state.read()`. None of it reaches the engine.

## The budget

D.101 measured that this model never calls `tool_search`, so deferring tools is off, and every tool sent in full costs prompt tokens and picks. So the shape is one new read-only tool, a short prompt paragraph saying when to use the two lookups, and nothing deferred.

- Tools stay at 11 in full (today's 10 plus `system_status`, which takes no parameters).
- The persona grows by at most 1,200 characters.
- `system_status` answers in at most 1,500 characters, problems first.
- Prompt tokens are measured from the run, before and after.

## Chunks

Each chunk is verified before the next.

0. **Baseline eval.** `machine/evals/self_knowledge_eval.py`: 30 single-turn cases, English and French, in four kinds: how the interface works (expects `knowledge_search`, and the answer holds a word from the page), the state of the box (expects `system_status`), the owner's other tools as a regression guard, and requests needing no tool. It builds the system prompt the way `jarvis serve` does, with the live persona and the live tool list; only `knowledge_search` (on a copy of the live store) and `system_status` run, every other tool is a stub. Done when the baseline table is below.
1. **A persona from the first start.** `install.sh` writes `[memory_files] persona_name = "owner"` and the `[system_prompt]` budgets on a fresh config; `engine_config.py` `keys()` gains `persona` and `prompt_caps`, so the setup card offers them to a box installed earlier, this one included. `compose.py` writes where the engine reads because `install.sh` pins `OPENJARVIS_HOME` to `~/.openjarvis`; a SOUL save in the cockpit already reruns `compose.py`. Done when a fresh install's config lacks nothing and the engine resolves the name to `personas/owner/SOUL.md` over a raw path left beside it.
2. **The prompt says what the machine is and when to look.** One paragraph in `SOUL.shared.md` (and the owner's local `SOUL.md`, which restates the shared sections): the cockpit's parts, `knowledge_search` with `source` `hai-os-docs` for how anything works, `system_status` for updates, the other box, health and setup, and never applying an update itself. `USER.template.md` gains an owner-only "Not filled in yet" section, so on a fresh box the agent asks who the owner is.
3. **`system_status`.** `machine/system/status.py` `summary()` reads only existing readers: per repo, commits waiting and unpushed from refs git_sync already fetched, its last run and open notices; units running old code from git_sync's own dry run; the doctor's impaired parts; setup steps not done. The other box appears only when its snapshot exists in `.hai-shared/boxes` (that is, when Syncthing carries one); a single box sees nothing about other boxes. Report only: no restart or update action. The tool is registered in `background/plugin.py` and added to `ENABLED_TOOLS`.
4. **The HTML docs are searchable.** `system_map.py` also indexes every `.html` under a `docs/` directory, as text, so app shells such as `cockpit/index.html` stay out.
5. **Measure, ship, document.** Rerun the eval: it ships if the interface and status picks rise, the no-tool cases stay right and the owner-tool cases do not drop. Then a live check, the chat page's `?` text, `DECISIONS.md`, and the gate.

## Results

Baseline, 2026-11-03, omarchy, Nemotron 3 Nano 4B through hai-context as `evals`, persona the live raw drafts, 10 tools:

| Kind | Cases | Right first tool | Answer holds the page's word | Prompt tokens, first call |
| --- | --- | --- | --- | --- |
| interface | 9 | 0 | 1/9 | 5,031 |
| status | 8 | 0 (no such tool) |  | 5,027 |
| owner-tool | 7 | 6 |  | 5,031 |
| none | 6 | 6 |  | 5,026 |

Every interface question was answered from nothing, with no tool called. The one owner-tool miss is "Remember that I prefer meetings after 10am.", answered without `remember`. The private-notes case took 437 s: after a first `knowledge_search` filtered on `source="obsidian"`, the model's next answer held 57 `knowledge_search` calls with no arguments, a repetition loop that the 4-turn cap ended.

After, same day and box, persona the composed `personas/owner/` with the new paragraph, 11 tools (`system_status` added):

| Kind | Cases | Right first tool | Answer holds the page's word | Prompt tokens, first call |
| --- | --- | --- | --- | --- |
| interface | 9 | 2 | 3/9 | 4,957 |
| status | 8 | 6 |  | 4,953 |
| owner-tool | 7 | 6 |  | 4,957 |
| none | 6 | 6 |  | 4,952 |

It ships by the rule above: status and interface picks rose, the no-tool cases stayed 6/6, the owner-tool cases held at 6/7 (the same `remember` miss). The prompt is about 75 tokens smaller than before, because the composed persona drops the raw drafts' tagged blocks for other audiences, which pays for the eleventh tool. The two status misses are "Did the changes from my other computer arrive yet?" and the French "Est-ce que tout est à jour ?", both answered without a tool.

The first after-run scored status 0/8 although the model called `system_status` first in every case. The engine's loop guard refused the call: the server serves every chat with one agent instance, and the guard's identical-call counts lived for the whole process, so a tool with no arguments was refused after its third call since start, in any conversation. Fixed in EvolveJarvis `aa879140` (the guard resets at the start of each run), which is what the table above ran on.

Interface questions are still mostly answered from memory. A stronger wording ("You know nothing about this machine from training… call `knowledge_search` … first") was tried on the nine interface cases and changed nothing (2/9, 3/9), so the shorter paragraph stays. A lookup that does run takes minutes on this box: each step re-processes the whole prompt at about 115 tokens a second whenever llama-server's cache was evicted. Getting the docs in without relying on the model's choice, for example by retrieving `hai-os-docs` passages in plain code the way memoryfield pages are injected, is suggested by Claude as the next step and not built here.

## Not in scope

Memoryfield search as a tool (memoryfield pages are already injected into each turn); an action that applies updates (the owner chose report only); Syncthing's own REST API; deferring tools (D.101).
