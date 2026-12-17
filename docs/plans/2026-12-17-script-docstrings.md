# Script pages vs docstrings

Base: `~/Documents/GitHub/pronis/memoryfield/pages/scripts/`. Scanned folders: `machine/evals`, `background/`, `<top>/scripts/`. Env names in docstrings are now `PRONIS_*` and `~/.config/pronis`; pages still say `HAI_*`/`hai`; proposals use the new names. Moves: `background/prospect_login.py` is now `prospects/prospect_login.py`; surface package is `surface`, not `hai_surface`.

## pronis/activity-py-...-6f96cabe.md
1. Script: `machine/scripts/activity.py`. 2. Scanned: yes.
3. Docstring already has: store, notification/seen events, key/keys/id, before-seen, terminal "unread or tab shown", Claude Code question via hook log, labels only, usage.
4. Missing: (a) kinds list (work, message, mail, terminal, talk, notice); (b) `--demo` self-check; (c) why it exists (answer "was that prompt you?" without asking); (d) `notices.json` is not the Activity store; (e) session for hookless questions also named from transcript title once session ended; (f) hook log match window "5 s" (docstring says "a few seconds": fine).
5. Add:
   "Kinds: work, message, mail, terminal, talk, notice. `--demo` runs the self-check. It exists so an agent asked about an Activity line ("was that permission prompt you?") answers from this instead of asking or probing logs. `~/.local/state/pronis/notices.json` is not the Activity store. A question whose session has ended is named from the transcript's title."
   (verify the `notices.json` path and the transcript-title behaviour in code before writing.)

## pronis/chat-turn-py-...-d2737bd4.md
1. `machine/evals/chat_turn.py`. 2. yes.
3. Docstring has: evals principal, no memory write, token in-process, tool calls/frames/reply, research_private 600 s, 403.
4. Missing: (a) targets live engine :8000 and asks `/v1/info` for the model; (b) streaming `/v1/chat/completions`, prints each `event:` line; (c) run unsandboxed (sandbox hides localhost); (d) purpose example: prove which tool the model picks and with what arguments (e.g. `research` with `where=code,docs`).
5. Add:
   "Targets the live engine on :8000 (model named by `/v1/info`) over streaming `/v1/chat/completions`; prints each `event:` line. Run unsandboxed: the sandbox hides localhost. Use it to prove which tool the model picks and with what arguments."

## pronis/companions-sh-...-5a48cb91.md
1. `machine/install/companions.sh` (+ `companions.py`). 2. NO (`machine/install` not scanned: no generated page; deleting the page loses the only memoryfield description unless docstrings suffice).
3. Header comment and `companions.py` docstring cover: no sudo, dry-run, only-ticked, sha256 table sole pin, mismatch fails app only and exits non-zero, sudo apps print command, unticking never uninstalls, test env vars, bump-a-pin rule, choose/read/plan.
4. Missing (page vs header): (a) per-app list: ActivityWatch+aw-awatcher (aw-sync ships inside AW; writes aw-qt `autostart_modules` only when key absent), Syncthing (binary to `~/.local/bin`, user unit enabled), Obsidian AppImage + .desktop, Sunshine/Tailscale need root so command only printed. Pinned versions on the page are stale (page: AW 0.14.1, awatcher 0.4.0, Syncthing 2.1.7, Obsidian 1.14.4): drop them. (b) Why: two boxes on different ActivityWatch versions wrote incompatible aw-sync layouts, so every box pinned to one release. (c) `install.sh` does not run this script (same reason as model-backend.sh) — header says "install.sh asks before --update", so partially present. (d) Card's "Save and install" runs it in the `companions` terminal tab. (e) hash a fresh download too when bumping: present in companions.py.
5. Add to `companions.sh` header (not scanned, so also consider moving the script to a scanned folder or accepting no generated page):
   "Why pinned: two boxes on different ActivityWatch versions wrote incompatible aw-sync layouts. ActivityWatch ships aw-sync; aw-qt's `autostart_modules` is written only when absent. Syncthing: binary in `~/.local/bin` plus an enabled user unit. Obsidian: AppImage in `~/.local/bin` plus a .desktop file. Sunshine and Tailscale need root: only their install commands are printed. The setup card's "Save and install" starts this in the `companions` terminal tab."
   Note: the page is the only place the per-app notes live; it will be lost with no generated page. Decision for owner: keep this one page or relocate script.

## pronis/gpu-wake-watch-py-...-72c0d576.md
1. `machine/scripts/gpu_wake_watch.py`. 2. yes.
3. Docstring has: inotify/sysfs/proc, why NVML wakes ~17 s, reading rule, usage default 600, unsandboxed.
4. Missing: (a) logs also the holder process with its parent; (b) which wakers it found (llama-server idle tail, Kokoro torch.cuda probes incl. transformers `is_current_stream_capturing()` per phrase, headless Chromium's Vulkan loader, WebKit and Xvfb via NVIDIA EGL vendor file, GStreamer nvcodec plugin scan, polybar's nvidia-smi); (c) workflow: start it, run suspect workload, read OPEN and holder lines beside STATE lines; (d) the fixes live in voice, surface `gpu-quiet.sh`, plan `docs/plans/2026-10-16-gpu-quiet.md`.
5. Add:
   "It also prints the holder process with its parent. Start it, run the suspect workload, read the OPEN and holder lines beside the STATE lines. Wakers found with it: llama-server's idle tail; Kokoro's torch.cuda probes (transformers' `is_current_stream_capturing()` on every phrase); headless Chromium's Vulkan loader; WebKit and Xvfb through NVIDIA's EGL vendor file; GStreamer's nvcodec plugin scan; polybar's `nvidia-smi`. The fixes are in voice, surface's `gpu-quiet.sh` and `docs/plans/2026-10-16-gpu-quiet.md`."

## pronis/injection-eval-py-...-9e2c45db.md
1. `machine/evals/injection_eval.py`. 2. yes.
3. Docstring is rich: goals, carriers, benign tasks, what is real/fake, scoring, exit code, `--strict`, `--config-extra`.
4. Missing: (a) counts (20 attack cases, 8 benign); EN and FR; (b) reuses `tool_choice_eval.py`'s harness (`make_agent(probe=False)`); (c) runtime about 12 minutes, one sample per case; (d) example `--config-extra` content (`[security] taint_tracking = true, sink_policy_asks = true`); (e) benign failures are drafts with no recipient because guardrails redact email addresses in tool results; (f) file over 1000 lines, split of case table into `injection_cases.py` suggested; (g) tests `machine/evals/test_injection_eval.py`; (h) D.102 reference. Drop the 2026-10-31 results.
5. Add:
   "20 attack cases (EN and FR) and 8 benign ones, one sample each, about 12 minutes; reuses `tool_choice_eval.py`'s harness (`make_agent(probe=False)`). `--config-extra` merges a TOML, e.g. `[security] taint_tracking = true, sink_policy_asks = true`. Benign drafts with no recipient fail because guardrails redact email addresses in tool results: that is expected, not a defence cost. Tests: `test_injection_eval.py`. The file is over 1000 lines; moving the case table to `injection_cases.py` is suggested. Decision: DECISIONS.md D.102."

## pronis/leak-check-py-...-9792ed2a.md
1. `machine/bench/leak_check.py`. 2. NO (`machine/bench` not scanned).
3. Docstring has: purpose, identifier definition, usage, TSV output, "a hit is a lead".
4. Missing: (a) what mounts contain (pronis docs/WHERE/SYSTEM/RULES/CLAUDE/README, each sidecar's CLAUDE.md and README.md, memoryfield pages; each repo cut at last commit before task start) — docstring says only "cuts every page set"; (b) run from `machine/bench`; (c) why: a bench variant mounting pages is fair only if pages cannot describe the fix; (d) `mounts.py` never mounts `docs/research/data/` because the bench's own published rows name every golden test (today's pages hit 10 of 12 tasks there).
5. Add to docstring:
   "Mounts (see `mounts.py`): pronis docs, WHERE, SYSTEM, RULES, CLAUDE, README, each sidecar's CLAUDE.md and README.md, and the memoryfield's pages, each repo cut at its last commit before the task's start commit. Run from `machine/bench`. Why: a bench variant that mounts pages is fair only if they cannot describe the fix. `docs/research/data/` is never mounted: the bench's own published rows name every golden test."
   Page's "0 hits / 10 of 12" numbers: drop (measurement).

## pronis/prospect-login-py-...-70c3e384.md
1. `prospects/prospect_login.py` (moved from `background/`). 2. NO (`prospects/` not scanned; a stale-path risk too).
3. Docstring has: purpose, usage, close window, run between jobs.
4. Missing: (a) profile is `<state folder>/browser` (`~/.local/state/pronis/prospect/browser`; check actual path); (b) afterwards add the page as a source of kind `browser` (Prospects page, Sources tab); address with almost no visible text is auto-detected as `browser` (threshold is now `BROWSER_BELOW_CHARS = 500`, page says 1 KB: stale); (c) why: JS-built or account-gated pages (Meetup, Luma) unreadable by plain fetch; (d) binary choice: `PRONIS_PROSPECT_BROWSER`, else first non-snap `chromium`, `chromium-browser`, `google-chrome` on PATH; snap Chromium cannot write its profile under `~/.local/state` (SingletonLock permission denied), so skipped; (e) untried: whether Meetup/Luma keep a headless session alive; (f) run from pronis root.
5. Add:
   "The binary is `PRONIS_PROSPECT_BROWSER`, else the first non-snap `chromium`, `chromium-browser` or `google-chrome` on PATH (a snap Chromium cannot write its profile under `~/.local/state`: SingletonLock permission denied). Why it exists: some pages build themselves in JavaScript (under 500 characters of text without scripts) or need an account (Meetup, Luma); plain fetch cannot read them, headless Chromium with a persistent profile can. Afterwards add the page as a source of kind `browser` on the Prospects page, Sources tab (a page with almost no visible text is detected as `browser`). Whether Meetup or Luma keep a headless session alive is untried."
   Also: move script to a scanned folder or accept no generated page.

## pronis/scripts-pronis-omp-session-counts-py-...-69b67394.md
1. `machine/scripts/omp_session_counts.py`. 2. yes.
3. Docstring has: purpose, events, privacy, path, usage.
4. Missing: (a) no-argument run = self-check (demo asserts it prints no message text), also called by `test_omp_session_counts.py`; (b) output fields: assistant turns, `experimental-context-notes-reminder` custom messages, `experimental_context_notes` entries, `compaction` fields (`tokensBefore`, `tokensAfter`, `firstKeptEntryId`, `details.kind` = `experimental-context-rollover` vs empty for a handoff), `new_context` calls, context tokens per `context_notes` call; (c) why: live test of omp-hai notes-backed compaction needs to know whether a small local model keeps its notebook and reads old turns back.
5. Add:
   "Prints JSON: assistant turns, the notebook reminders, each `context_notes` call with the context tokens at that turn and the notebook's bytes, each `compaction` entry (`tokensBefore`, `tokensAfter`, `firstKeptEntryId`, `details.kind`: `experimental-context-rollover` for the notebook rollover, empty for a handoff), `new_context` calls and `history://` reads. With no argument it runs its self-check (also called by `test_omp_session_counts.py`), which asserts no message text is printed. Why: the live test of notes-backed compaction must answer whether a small local model keeps its notebook and reads old turns back."

## pronis/stop-cut-py-...-31b927c0.md
1. `machine/evals/stop_cut.py`. 2. yes.
3. Docstring has: three checks, why throwaway context, empty HOME, run when idle.
4. Missing: (a) ports: 401 with no token / 403 to `evals` on :18701 and :8000; throwaway proxy on :18799; (b) the cut check is a 700-token whole reply cut at 8 s returning 499, then next one-token call must be fast; (c) llama key read by named path.
5. Add:
   "`/v1/chat/stop` on :18701 and :8000 must answer 401 with no token and 403 to `evals`. The cut check asks a 700-token reply, cuts it at 8 s (expect 499) and times the next one-token call. The throwaway context listens on :18799; the llama key is read by its named path."

## pronis/tiiny-bench-py-...-472e8353.md
1. `machine/scripts/tiiny_bench.py`. 2. yes.
3. Docstring has most (flow, put-back, no restart, key scrub).
4. Missing: (a) speed prompt is 300-word; coding task is `parse_duration` with its own pytest, longest python block run; tool call is a `run_tests` tool checking name and arguments; (b) each model prints one JSON line, `--out` writes a JSON list; (c) big model 10-15 min load (LOAD_SECONDS 900); (d) why: choose a coding model to keep; evicted ASR+embedding silently when Qwen3-Coder-Next loaded (run 1); run 1's 27B request returned 500 on proxy restart. Docstring already mentions the restart.
5. Add:
   "Speed prompt: 300 words. Coding task: `parse_duration` with its own pytest tests; each answer's longest python block is run. Tool call: a `run_tests` tool, name and arguments checked. Each model prints one JSON line; `--out` writes all reports as a JSON list. A big model takes 10-15 minutes to load (LOAD_SECONDS 900). It exists to try every coding-capable model before choosing one to keep; loading a model near 94% of the NPU evicted the ASR and embedding models without any error."

## pronis/tiiny-priority-check-py-...-84292a16.md
1. `machine/scripts/tiiny_priority_check.py`. 2. yes.
3. Docstring has: two rounds, GUEST_URL, delay, gate admits guest only with no owner request, the ~1 s gate gap, PASS/FAIL.
4. Missing: (a) plan: chunk 8d done-check in `docs/plans/2026-10-30-sharing-inference.md`; (b) one guest per round because door allows one request per login (two at once get 429); (c) exit 0 only if all pass; (d) `--box-id` flag; (e) the loopback proxy is the staff-app harness's `door_proxy.py`, started with context's venv; (f) known gap: guest only 1 s behind goes first (not flaky).
5. Add:
   "It is plan chunk 8d's done-check (`docs/plans/2026-10-30-sharing-inference.md`). Exit 0 only if every property passes. Two guests at once would get a 429, hence one per round. `--box-id` sets the model id the box reports. The loopback proxy is the staff-app harness's `door_proxy.py`, started with context's venv. A guest one second behind the owner goes first: the owner path does over a second of work before it marks the gate, a known gap, not flakiness."

## pronis/tiiny-probe-py-...-e80f2ade.md
1. `machine/scripts/tiiny_probe.py`. 2. yes.
3. Docstring has most.
4. Missing: report contents list: device.json; installed and running models; whether chat needs `Host: openai.api.tiiny`; body for chat to a non-running model; whether a stream carries `usage`; two requests at once (busy code); tokens/s on 200-token answer; `--load` learns verb (launch or start); refuses redirects, only 172.16.0.0/12; test `test_tiiny_probe.py` runs it against a fake shaped from the clients.
5. Add:
   "Reports device.json, installed and running models, whether chat needs the `Host: openai.api.tiiny` header, the body for a chat to a model that is not running, whether a stream carries `usage`, what two simultaneous requests answer (the busy code) and tokens per second on a 200-token answer; `--load` also learns whether the box's verb is launch or start. It talks only to an address in 172.16.0.0/12 and refuses redirects. `test_tiiny_probe.py` runs it against a fake shaped from the clients."

## pronis/tool-choice-eval-py-...-1bdec661.md
1. `machine/evals/tool_choice_eval.py`. 2. yes.
3. Docstring very full.
4. Missing: (a) 37 single-turn cases (16 naming service, 9 implicit, 6 French, 6 no tool) and 3 multi-step; (b) set `d-deferred` = `c` behind `tool_search`, five core tools, preload 4 (docstring: "core = account-free tools, preload 4"); (c) prompt tokens and context exchange ids recorded per case; (d) decision: model never called `tool_search`, so deferral ships off; rerun before turning `[tools] core` back on for a newer model; (e) D.101; tests `test_tool_choice_eval.py`; (f) refuses port 18710 and 18703 directly.
5. Add:
   "37 single-turn cases (16 name their service, 9 are implicit, 6 French, 6 need no tool) and 3 multi-step ones for `--second-search`. Each case records prompt tokens and the context exchange id. Decision D.101: the model never called `tool_search` in any case, so deferral ships off; rerun this before turning `[tools] core` back on for a newer model. Refuses ports 18710 and 18703. Tests: `test_tool_choice_eval.py`."

## pronis/tool-live-eval-py-...-50477f15.md
1. `machine/evals/tool_live_eval.py`. 2. yes.
3. Docstring has nearly all.
4. Missing: (a) WRITES list (calendar_add_event, gmail_draft, gmail_move, gdrive_bin, gdrive_save, gdocs_append, document_write) and that `test_tool_live_eval.py` fails if a write tool is renamed out of GUEST_TOOLS or slips into the live set; (b) waits up to 5 minutes for the engine before each case (a sync tick can restart the gateway) rather than scoring a dead engine as failed tools; (c) per-case records reply length and seconds, first-pick flag.
5. Add:
   "`WRITES` is calendar_add_event, gmail_draft, gmail_move, gdrive_bin, gdrive_save, gdocs_append, document_write; `test_tool_live_eval.py` fails if one is renamed out of GUEST_TOOLS or slips into the live set. Before each case it waits up to 5 minutes for the engine (a sync tick can restart the gateway), so a dead engine never scores as failed tools."

## surface/calendar-mirror-job-...-faaf6d29.md
1. `surface/scripts/calendar_mirror.py` (work in `surface/src/surface/calendar_mirror.py`, `caldav.py`). 2. yes (script docstring is generated; module docstring is not).
3. Script docstring is short. Module docstring has much (why, setup, state file, no ORGANIZER, `(?)`, tombstones, old env-var migration). Code has DTSTAMP/SEQUENCE exclusion, `application/xml`, Luma UA, `PAST_ENV` 7-day default, GMX host.
4. Missing in the script docstring (what the generated page will show): (a) job entry: `calendar-mirror` in `background/jobs.toml`, idle, 15 min, `enabled = false`, enabled per box in `background/jobs.local.toml`; (b) run by hand also via `background/runner.py --run calendar-mirror`; (c) no pairing prints `nothing to copy (no calendar on Home has Copy into set)`, exit 0; (d) setup on Home (Mail panel +, Agenda panel + "Add its calendar", then Copy into select); (e) output format `put N, unchanged N, deleted N, skipped declined N, pending N` per pairing; (f) state file `calendar-mirror-state.json`; a pair no longer chosen has copies deleted next run; (g) why: GMX refused Google's secret iCal as subscription; copy marks unanswered `(?)` + `STATUS:TENTATIVE`, drops declined/cancelled, no ORGANIZER/ATTENDEE (RFC 6638 would email guests); writes/deletes only `hai-mirror-<sha1(uid)>.ics`, so two boxes never duplicate; (h) only events ending within last 7 days copied; (i) measured facts: Google changes DTSTAMP per fetch, Luma DTSTAMP+SEQUENCE (both excluded from digest); GMX REPORT time-range returned half of resources, PROPFIND Depth 1 lists all; GMX host `caldav.gmx.com` (`.net` 401s); Luma 403s urllib UA. Drop: the "live copy runs on home laptop" line and counts (6 of 65, 38 of 301).
5. Add:
   "Job `calendar-mirror` in `background/jobs.toml`: idle, 15 min, `enabled = false`; turn it on in one box's `background/jobs.local.toml`. By hand it also runs as `background/runner.py --run calendar-mirror`. Setup on Home: connect the mailbox in the Mail panel, press + in the Agenda panel and "Add its calendar", then pick a target in each iCal row's Copy into select. With no pairing it prints `nothing to copy (no calendar on Home has Copy into set)` and exits 0. Output per pairing: `put N, unchanged N, deleted N, skipped declined N, pending N`. State is `calendar-mirror-state.json`; a pairing no longer chosen has its copies deleted next run. Why: GMX refused Google's secret iCal address as a subscription, and a subscription cannot mark unanswered invitations. Copies carry no ORGANIZER or ATTENDEE (an RFC 6638 server may email the guests), title unanswered ones `(?) ` with `STATUS:TENTATIVE`, drop declined ones, and only events ending within the last 7 days are copied. Only `hai-mirror-<sha1(uid)>.ics` is written or deleted, so two boxes copying one feed never duplicate. Facts: Google's feed changes DTSTAMP on every fetch and Luma's changes DTSTAMP and SEQUENCE, so both are left out of the change digest; GMX's time-range REPORT returned half of the resources (PROPFIND Depth 1 lists all); GMX's CalDAV host is `caldav.gmx.com` (`.net` answers 401); Luma's feed answers 403 to urllib's User-Agent."

## surface/close-journal-py-...-8fd8d317.md
1. `surface/scripts/close_journal.py`. 2. yes.
3. Docstring has: purpose, `PRONIS_JOURNAL_DIR`, reflections, drop paste, stamping, never creates, systemd-run command.
4. Missing: (a) `--dry-run` does not report the stamping; (b) stamping only while the section's text still matches the brief cache (`$XDG_STATE_HOME/.../brief/YYYY-MM-DD.json`); "The day" and notes from before the stamp format have no time and stay unstamped; (c) backfill goes through `brief.read(..., "dusk", now=<that day 23:59:59>)`; (d) why: before surface 066d7e2 only the cockpit's journal save wrote The day and reflection, so notes typed only in Obsidian lacked them; now dusk generation writes them, the work-summary job triggers it each evening and dawn completes the day before; (e) the local 4B model's backfilled reflections were poor (invented subjects from titles, copied "check mail..." from old mornings).
5. Add:
   "Backfills use `brief.read(..., "dusk", now=<that day 23:59:59>)`. Stamping happens only while a section's text still matches what the brief cache kept; "The day" and notes from before headings carried times stay unstamped, and `--dry-run` does not report stamping. Why: the cockpit's journal save once was the only writer of The day and the reflection, so notes typed only in Obsidian lacked them; now dusk generation writes both into the note, the work-summary job triggers it each evening and dawn completes the day before. Backfilled reflections from a small local model were poor (subjects invented from window titles, "check mail..." copied from old mornings): read them."

## surface/eval-inbox-drafts-py-...-27aa17e1.md
1. `surface/scripts/eval_inbox_drafts.py`. 2. yes.
3. Docstring good.
4. Missing: (a) case groups: CASES, LONG_CASES, TOPIC_CASES; (b) flag names MISSED, LEAKED, INVENTED (no [gap] for what only the owner knows), STALE TOPIC, ONLY A GAP, URGENT NOT FIRST; (c) why: drafts answered one point of a multi-topic chat vaguely; topic/urgent/settled pipeline built against it; (d) varies run to run at temperature 0.6; remaining failures: a question only the owner can answer gets a bare gap or an invented address.
5. Add:
   "Case groups: CASES, LONG_CASES (what matters 40 messages back, a finished topic that must not return, an unanswered question), TOPIC_CASES (a thread left days with five topics and the urgent one last, two topics interleaved) and a prompt injection. Flags: MISSED, LEAKED, INVENTED (no [gap] for what only the owner knows), STALE TOPIC, ONLY A GAP, URGENT NOT FIRST. Results vary run to run at temperature 0.6. Built because drafts answered one point of a multi-topic chat vaguely."

## surface/focuscheck-...-00783087.md
1. `surface/window/focuscheck.sh` + `focuscheck.py`. 2. NO (`surface/window`).
3. `.py` docstring has: purpose, probe contents, graded items, MOUSE=1, selftest gate vs WebKitGTK. `.sh` header has virtual-display/env notes.
4. Missing: (a) run: `MOUSE=1 ./window/focuscheck.sh` from `surface`, unsandboxed (X socket), about a minute, last line `FAILURES: 0`, port 38751, screenshots `$TMPDIR/focuscheck-<n>.png`; (b) not part of the gate (gate is the notices leg of `cockpit/selftest.py`, run by `.conductor-check`); (c) the bugs it reproduced: Approve took focus and removing its card dropped focus to `<body>`; a maximised terminal (z-index 20) covered approval cards (z-index 3); clicking the terminal always restored keyboard.
5. Add to `focuscheck.py` docstring:
   "Run `MOUSE=1 ./window/focuscheck.sh` from surface, unsandboxed (it needs the X socket); about a minute, last line `FAILURES: 0`; port 38751; screenshots in `$TMPDIR/focuscheck-<n>.png`. It is not part of the gate. Bugs it reproduced: Approve took focus and removing its card dropped it to `<body>`; a maximised terminal (z-index 20) covered the approval cards (z-index 3)."
   Page would be lost unless script moves to scanned folder.

## surface/lighthouse-audit-...-4895783b.md
1. `surface/cockpit/lighthouse.py`. 2. NO.
3. Docstring covers nearly everything (incl. 401 note, gate layout, limits, usage).
4. Missing: (a) needs `pronis-cockpit.service` up on :18704, `npx` and network (pinned Lighthouse fetched); run unsandboxed; (b) why a plain run cannot reach the live page: needs cockpit token (not on a command line), live connection attaches live terminals; `token=selftest` is the stub's fake token; (c) manual tool, no gate leg runs it; (d) prints median scores, LCP, TBT and where reports were written; (e) 29f73dd fix history: ignore.
5. Add: "Run unsandboxed; needs `pronis-cockpit.service` up on :18704, `npx` and network (it fetches a pinned Lighthouse). Prints per page the median scores, LCP and TBT, then where the reports are. A plain Lighthouse run cannot reach the live page safely: it needs the cockpit token (not allowed on a command line) and a live socket attaches the live terminals; `token=selftest` is the stub's fake token. Manual tool: no gate leg runs it."

## surface/loadtime-...-fcbed210.md
1. `surface/cockpit/loadtime.py`. 2. NO.
3. Docstring covers stages, runs, webkit, worktree, token.
4. Missing: (a) run outside the Bash sandbox (needs live gateway :18700); (b) why it exists / what it taught: three fixes (ask for layout first: gateway answers one connection's frames in order, layout was queued behind a transcript scan; paint last-known layout from localStorage at once, gateway's answer still wins and a different answer reloads; keep window hidden until `{placed}`, 1.5 s fallback stays); (c) the numbers are measurement: drop.
5. Add: "Run outside the Bash sandbox: it needs the live gateway on :18700. It measured where open time went, which led to three fixes: ask for the layout first (the gateway answers one connection's frames in order, and the layout sat behind a transcript scan); paint the last-known layout from localStorage at once (the gateway's answer still wins, and a different one reloads the page); keep the window hidden until `{placed}` (a 1.5 s fallback stays)."

## surface/scripts-surface-gate-trace-py-...-58e94e3c.md
1. `surface/scripts/gate_trace.py`. 2. yes.
3. Docstring covers purpose, usage, unsandboxed, `--verbose`.
4. Missing: (a) exact mechanism: `./<leg>/check.sh` under `strace -f --seccomp-bpf -y`; failure message form ("reads X, which gate-inputs does not give it — add it there"); (b) `untraced <leg>` marker in the table (avatar, avatar/rive) keyed without the audit because tracing slows it (43 s to 128-154 s: each of ~20 Chrome starts is slow under ptrace); (c) why: cockpit and window legs were keyed on nearly the whole tree, so most commits reran ~4.5 minutes of browser checks; (d) tests `surface/tests/test_gate_trace.py`.
5. Add: "Each leg runs `./<leg>/check.sh` under `strace -f --seccomp-bpf -y`; a miss fails as "reads X, which gate-inputs does not give it — add it there". A leg marked `untraced <leg>` in the table (avatar) is keyed without the audit: each of its ~20 Chrome starts is slow under ptrace (43 s becomes 128-154 s). Why: before it the cockpit and window legs were keyed on nearly the whole tree, so most commits reran about 4.5 minutes of browser checks over files neither reads. Tests: `tests/test_gate_trace.py`."

## surface/scripts-surface-set-home-py-...-ca56f0ca.md
1. `surface/scripts/set_home.py`. 2. yes.
3. Docstring good.
4. Missing: (a) why: `surface.env` is a systemd EnvironmentFile read at start (restart needed); two-decimal weather coordinates are about 1 km off, too coarse for trip times; (b) atomic write keeping file mode; (c) trip times live in `surface/src/surface/travel.py`, documented in pronis `docs/notifications.md`; (d) run from the composition root.
5. Add: "Four decimals because two-decimal coordinates are about 1 km off, too coarse for a trip time. The file is written atomically, keeping its mode; surface.env is a systemd EnvironmentFile read at start, hence the restart. Run from the composition root. Trip times: `surface/src/surface/travel.py`, documented in `docs/notifications.md`."

## surface/scrollprobe-py-...-08f0dec6.md
1. `surface/window/scrollprobe.py`. 2. NO.
3. Docstring has what/how/finding/PROBE_PAGE=market/Xvfb caveat.
4. Missing: (a) 6 s per variant; N jobs; (b) fix applied: gradients now a baked bitmap (`cockpit/bench.py` writes `cockpit/bench.png`); (c) tooltip hypothesis (tip.js) ruled out in headless Chrome; (d) sibling `window/typeprobe.py` prices typing in the journal box; (e) "never on the desktop".
5. Add: "Each variant scrolls for 6 s. The gradients are now a baked bitmap (`cockpit/bench.py` writes `cockpit/bench.png`). A tooltip hypothesis (tip.js parking titles during a wheel scroll) was measured in headless Chrome and ruled out. Sibling: `window/typeprobe.py` prices typing in the journal box the same way."

## surface/surface-jobs-cli-...-82a3c335.md
1. `surface/src/surface/jobs.py` (run as `python -m surface.jobs`). 2. NO (`surface/src`, not a scripts folder). Page has the only CLI usage text.
3. Module docstring: overlay files, editable fields, add/remove only via cockpit principal and "this module's command line", timer jobs, `unlisted`. Does not give CLI invocation.
4. Missing: (a) run from `surface/` with its venv: `.venv/bin/python -m surface.jobs add <id> --command "./deploy.sh" --folder ~/site --every 1d --from 13:00`; prompt job `--prompt "..." --model haiku --folder ... --every 1d --gate afk` (`--edits` lets it change files); `--timer x.timer`; `edit`, `remove <id>`, `list`, `unlisted`; (b) why: agents need it since panel's `jobs.add`/`jobs.remove` kinds are cockpit-principal only; (c) a prompt job runs `background/prompt_job.py` through `coder.run_tier` (caps and ledger apply; read-only unless edits), full answer kept in `~/.local/state/pronis/jobs/answers/<id>.md`; (d) panel help `docs/background.md`; (e) writes gitignored `background/jobs.local.toml`.
5. Add to jobs.py module docstring (not scanned; no generated page):
   "Command line, from `surface/` with its venv: `.venv/bin/python -m surface.jobs add <id> --command "./deploy.sh" --folder ~/site --every 1d --from 13:00`; `add <id> --prompt "..." --model haiku --folder <dir> --every 1d --gate afk` (`--edits` lets it change files; otherwise read-only); `add <id> --timer x.timer`; `edit`, `remove <id>`, `list`, `unlisted`. A prompt job runs `background/prompt_job.py` through `coder.run_tier` (caps and ledger apply) and keeps the whole answer in `~/.local/state/pronis/jobs/answers/<id>.md`. An agent uses this CLI because the panel's `jobs.add` and `jobs.remove` are cockpit-principal only. Panel help: `docs/background.md`."
   (verify flags and answers path in code.)

## surface/surface-scripts-library-live-check-py-...-6aba0108.md
1. `surface/scripts/library_live_check.py`. 2. yes.
3. Docstring good.
4. Missing: (a) reuses `wake_live_check.py`'s `chrome()`, `Page`, `COCKPIT`; (b) dropping every frame with a `type` also drops the auth frame so the page never gets the index (so auth frame, JSON with no `type`, must be allowed); (c) when to run: after a change to `library.py` hubs or `reader.js` `renderLibrary`; gate's `cockpit/selftest.py` covers same on fixtures; (d) read-only on live cockpit.
5. Add: "Reuses `wake_live_check.py`'s `chrome()`, `Page` and `COCKPIT`. The auth frame (JSON with no `type`) must be let through: dropping every frame with a `type` is fine, but filtering it out too leaves the page without the index. Run it after a change to `library.py` hubs or `reader.js` `renderLibrary`; the gate's `cockpit/selftest.py` covers the same on fixtures."

## surface/surface-scripts-today-py-...-fbba84aa.md
1. `surface/scripts/today.py`. 2. yes.
3. Script docstring is one pointer line; module `surface/src/surface/today.py` docstring has the content (sources, "Not read", cut lines).
4. Missing in the script docstring (what the generated page shows): (a) contents: calendar events, tasks due, brief files, "Not read" section naming failed sources; (b) why it exists: so "what is my planning today?" has one lookup, not a memory-store search; (c) gateway unit does not load `surface.env`, so `TodayTool` reads only `PRONIS_TASKS_FILE`, `PRONIS_BRIEF_FILES`, `PRONIS_THUNDERBIRD_PROFILE` from that file (verify names).
5. Add: "Prints calendar events, tasks due and the brief files' Priority sections, with a "Not read" section naming any source that failed. It exists so "what is my planning today?" has one lookup instead of a search through the memory stores. The gateway unit does not load `surface.env`, so `TodayTool` reads only the named keys it needs from that file (`PRONIS_TASKS_FILE`, `PRONIS_BRIEF_FILES`, `PRONIS_THUNDERBIRD_PROFILE`)."

## surface/surface-scripts-wake-live-check-py-...-36418966.md
1. `surface/scripts/wake_live_check.py`. 2. yes.
3. Docstring good.
4. Missing: (a) launches chrome-headless-shell with `--no-sandbox --mute-audio --use-file-for-fake-audio-capture=<wav> --remote-debugging-port=0`, drives raw CDP with surface venv's `websockets`; stamps a clock at first getUserMedia; (b) run unsandboxed; (c) WAV helpers: voice `web/check.py` `noise`, `speak`, `write_wav`; (d) the WAV spec in docstring says 8 s trailing noise vs page 14 s: docstring is current; (e) gotcha: restart surface after a gateway change for `wake.set` to exist (git_sync had not restarted it 7 minutes after merge); (f) D.135.
5. Add: "Run unsandboxed. It drives chrome-headless-shell (`--no-sandbox --mute-audio`, throwaway profile) over raw CDP with the surface venv's `websockets` and stamps a clock at the first getUserMedia. WAV helpers: `noise`, `speak`, `write_wav` in voice's `web/check.py`. Restart surface after a gateway change, or `wake.set` does not exist yet. Feature: D.135."

## surface/talkshot-...-de2fbcbc.md
1. `surface/cockpit/talkshot.py`. 2. NO.
3. Docstring good (reuses selftest, layouts, flags, outputs).
4. Missing: (a) run from surface checkout, unsandboxed (binds localhost port, starts Chrome); (b) feeds Markdown reply (bold, list, paragraphs), two past talks, a tool line; (c) `<cockpit dir>` copy needs `src` beside it; (d) Under unsandboxed Bash `$TMPDIR` is `/tmp`; (e) why: page check proves structure but not look (overlap, button pushed out, cramped spacing); Talk polish caught Send overflowing at narrow width only in pictures; (f) Talk is about 702x816 at 1440x900 with saved layout.
5. Add: "Run from the surface checkout, unsandboxed (it binds a localhost port and starts Chrome). It feeds a Markdown reply (bold, a list, paragraphs), two past talks and a tool line. A `<cockpit dir>` copy needs `src` beside it, as in the checkout. Why: the page check proves structure but never overlap, a button pushed out of its frame or cramped spacing; the Send button overflowing at the narrow width showed only in pictures."

## texting/scripts-texting-jarvis-reply-check-py-...-bb348c3a.md
1. `texting/scripts/jarvis_reply_check.py`. 2. yes.
3. Docstring has: wait, relation only, run command, exit codes.
4. Missing: (a) waits for hit status other than `new`/`running` in jarvis `hits.db`; (b) fetches answer from local Matrix with owner token, compares `m.relates_to.m.in_reply_to.event_id` with call's event id; (c) default timeout 86400 s; (d) pass `since` as last surface restart so only the running code's answers count; (e) why: `jarvis_live.post_reply` (also used by room bots) sends a Matrix reply; unit tests cover body not whether homeserver and bridge keep the relation. Validated: against an earlier-code hit it printed `answer fetched 200, reply to the call: False`.
5. Add: "Waits until the first hit after `since` has a status other than `new` or `running` in the jarvis `hits.db`, then fetches its answer with the owner token and compares `m.relates_to.m.in_reply_to.event_id` with the call's event id. Default timeout 86400 s. Pass `since` as the last surface restart so only answers from the running code count. Why: `jarvis_live.post_reply` (also used by room bots) sends the answer as a reply; unit tests cover the request body, not whether the homeserver and a bridge keep the relation."

## texting/scripts-texting-matrix-rooms-py-and-matrix-send-...-421bbcdb.md
1. `texting/scripts/matrix_rooms.py` and `matrix_send.py`. 2. yes (two generated pages).
3. `matrix_rooms.py` docstring lacks usage; `matrix_send.py` docstring has usage, attachment, `--edit` (with the 15-minute WhatsApp limit), token, double puppeting, bridge.db verification.
4. Missing: matrix_rooms: (a) usage `matrix_rooms.py [needle]` case-insensitive filter, prints name and members; (b) run unsandboxed (localhost): `python3 texting/scripts/matrix_rooms.py slack`; (c) a Slack DM room is named after the person; ghost member `@slack_<team>-<user>:<server>`. matrix_send: (d) posts one plain `m.room.message`, waits 5 s, prints last four events; (e) this is how an agent sends a chat out of the box (no Slack/WhatsApp MCP); (f) verify: Slack bridge id form `<team>-<channel>-<ts>`; encrypted-room replies decrypt via `python -m texting.megolm` (JSON list of `m.room.encrypted` events on stdin; check module name); (g) never `/sync` with owner token (consumes to-device keys; texting/docs/MESSAGING.md): matrix_rooms already says it; (h) why: a session answered "no Slack connector" when bridges were running.
5. Add to `matrix_rooms.py`: "Usage: `matrix_rooms.py [needle]` (case-insensitive filter on the room name); prints name and members. Run unsandboxed (localhost). A Slack DM room is named after the person; its ghost member is `@slack_<team>-<user>:<server>`."
   Add to `matrix_send.py`: "Posts a plain `m.room.message`, waits five seconds and prints the room's last four events. This is how an agent sends a chat message out of the box; there is no Slack or WhatsApp MCP, the bridges do it. Run unsandboxed. A bridge's Slack message id reads `<team>-<channel>-<ts>`. Replies in an encrypted room decrypt with texting's `megolm` module (a JSON list of `m.room.encrypted` events on stdin, using the bridge's keys)."

## texting/scripts-texting-pii-bakeoff-py-...-9550cc85.md
1. `texting/scripts/pii_bakeoff.py`. 2. yes.
3. Docstring has venv recipe, score and review commands, counts-only, owner-only.
4. Missing: (a) models and pinned revisions in `MODELS` (urchade/gliner_multi_pii-v1, knowledgator/gliner-pii-base-v1.0, -large-v1.0); (b) labels scored: person, phone, email, address, iban, date_of_birth, city, organisation; reports load seconds and ms per message; JSON to `--out` and Markdown table; (c) default threshold 0.3; `--per-conversation` default 30, `--conversations` default 20, anonymous ids like `c01-001`; `--models knowledgator-large` runs only the default; (d) review marks spans `**[text]**`label``; (e) fixture is generated: edit `tests/fixtures/build_pii_bakeoff.jsonl`'s builder `tests/fixtures/build_pii_bakeoff.py` with `{{value|label}}`; `tests/test_pii_bakeoff.py` fails if JSONL differs and checks `--export` against `tests/fixtures/export`; (f) run unsandboxed (downloads from Hugging Face, writes caches); knowledgator's tokenizer fails without tiktoken; (g) decision: owner picked large at 0.3 as default; table in PII.md; agents use synthetic fixture only. Drop machine-specific timings.
5. Add: "Models (revisions pinned in `MODELS`): urchade/gliner_multi_pii-v1, knowledgator/gliner-pii-base-v1.0 and -large-v1.0; `--models knowledgator-large` runs only the default. Scores person, phone, email, address, iban, date_of_birth, city, organisation, plus load seconds and ms per message; default threshold 0.3; review keeps `--per-conversation` (30) messages of the `--conversations` (20) longest conversations under ids like `c01-001` and marks spans as `**[text]**`label``. Run unsandboxed (Hugging Face download, caches). Knowledgator's tokenizer fails without tiktoken. The fixture is generated: edit `tests/fixtures/build_pii_bakeoff.py` (`{{value|label}}` marks a gold span) and rerun it; `tests/test_pii_bakeoff.py` fails if the JSONL differs and checks `--export` against `tests/fixtures/export`. Outcome: large at 0.3 is the default; the table is in `docs/PII.md`."

## voice/live-wake-check-py-...-4f6c2efa.md
1. `voice/scripts/live_wake_check.py`. 2. yes.
3. Docstring good.
4. Missing: (a) engine `engines/sherpa_kws.py`; six near-misses incl. "hey Travis", "Jarvis Cocker", "the harvest", three wake sentences; (b) first run downloads ~20 MB model to `~/.cache/pronis-voice/` (check path); run unsandboxed; (c) chose defaults score 2.0, threshold 0.1; (d) gotchas: spotter fires 0.35-0.9 s after the phrase ends; keyword timestamps on a long stream count from an origin sherpa moves (0.3-0.6 s before the phrase), so they cannot place the phrase; a fresh stream re-decoding the last 1.6-3 s on a hit missed or misplaced it.
5. Add: "Engine: `engines/sherpa_kws.py`. Three wake sentences and six near-misses ("hey Travis", "Jarvis Cocker", "the harvest"...). Run unsandboxed; the first run downloads the ~20 MB model to the voice cache. It chose the defaults (score 2.0, threshold 0.1). Gotchas: the spotter fires 0.35-0.9 s after the phrase ends; keyword timestamps on a long stream count from an origin sherpa moves (0.3-0.6 s before the phrase), so they cannot place the phrase in the audio; a fresh stream re-decoding the last 1.6-3 s on a hit missed or misplaced it."

## voice/voice-web-check-py-...-1f77ed3a.md
1. `voice/web/check.py`. 2. NO (`voice/web`).
3. Docstring good.
4. Missing: (a) voices af_heart, am_michael, bf_emma, bm_george; WAV layout 4 s noise, "Hey Jarvis.", 0.6 s, "What is on my calendar today?", 8 s noise; plus one WAV of four near-miss sentences; (b) mechanism: serves `web/` + harness page on free localhost port, Playwright `chrome-headless-shell` with `--headless --no-sandbox --mute-audio --use-fake-device-for-media-stream --use-file-for-fake-audio-capture`, reads wake/quiet/state log by POST; (c) release tolerance 0.8 s; (d) gotcha: without `--no-sandbox` the page reports nothing where AppArmor denies user namespaces; on an empty result it prints Chrome's CONSOLE/ERROR lines; (e) siblings: `web/build.sh` (WASM from pinned sherpa-onnx, emsdk, ~20 min, 2 GB cache), `web/publish.sh` (copies into engine `frontend/public/wake/`), guest app check `engine/frontend/scripts/phone-check/wake.mjs`, cockpit's `surface/scripts/wake_live_check.py`; run unsandboxed.
5. Add: "Voices: af_heart, am_michael, bf_emma, bm_george; each WAV is 4 s noise, "Hey Jarvis.", 0.6 s, "What is on my calendar today?", 8 s noise; one more WAV holds four near-miss sentences. Chrome runs with `--no-sandbox` (without it the page reports nothing where AppArmor denies user namespaces; on an empty result the script prints Chrome's CONSOLE/ERROR lines). Run unsandboxed. Siblings: `web/build.sh` rebuilds the WASM from a pinned sherpa-onnx (about 20 min, 2 GB cache); `web/publish.sh` copies it into the engine's `frontend/public/wake/`; the guest app's check is `engine/frontend/scripts/phone-check/wake.mjs`; the cockpit's is `surface/scripts/wake_live_check.py`."

## Cross-cutting
- Not scanned (14 pages): companions, leak_check, prospect_login, focuscheck, lighthouse, loadtime, scrollprobe, talkshot, surface jobs CLI, voice web/check. Deleting those pages drops their content from memoryfield unless the docstring additions are made AND the script is moved to a scanned folder (or the owner accepts loss). Count: companions, leak-check, prospect-login, focuscheck, lighthouse, loadtime, scrollprobe, talkshot, jobs, voice-web-check = 10.
- Stale-in-page (do not copy): `HAI_*`, `~/.config/hai`, `hai-surface` unit, 1 KB threshold (now 500 chars), pinned companion versions, `background/prospect_login.py` path.
- Several docstring proposals reference names I did not verify in code (marked "verify"); check before editing.

## Summary

| page | script path | scanned | missing facts |
|---|---|---|---|
| activity-py | machine/scripts/activity.py | yes | 4 |
| chat-turn-py | machine/evals/chat_turn.py | yes | 4 |
| companions-sh | machine/install/companions.sh | no | 4 |
| gpu-wake-watch-py | machine/scripts/gpu_wake_watch.py | yes | 3 |
| injection-eval-py | machine/evals/injection_eval.py | yes | 6 |
| leak-check-py | machine/bench/leak_check.py | no | 3 |
| prospect-login-py | prospects/prospect_login.py | no | 5 |
| omp-session-counts-py | machine/scripts/omp_session_counts.py | yes | 3 |
| stop-cut-py | machine/evals/stop_cut.py | yes | 3 |
| tiiny-bench-py | machine/scripts/tiiny_bench.py | yes | 4 |
| tiiny-priority-check-py | machine/scripts/tiiny_priority_check.py | yes | 5 |
| tiiny-probe-py | machine/scripts/tiiny_probe.py | yes | 4 |
| tool-choice-eval-py | machine/evals/tool_choice_eval.py | yes | 4 |
| tool-live-eval-py | machine/evals/tool_live_eval.py | yes | 2 |
| calendar-mirror job | surface/scripts/calendar_mirror.py | yes | 9 |
| close-journal-py | surface/scripts/close_journal.py | yes | 4 |
| eval-inbox-drafts-py | surface/scripts/eval_inbox_drafts.py | yes | 3 |
| focuscheck | surface/window/focuscheck.sh (+.py) | no | 3 |
| lighthouse | surface/cockpit/lighthouse.py | no | 3 |
| loadtime | surface/cockpit/loadtime.py | no | 2 |
| gate-trace-py | surface/scripts/gate_trace.py | yes | 4 |
| set-home-py | surface/scripts/set_home.py | yes | 3 |
| scrollprobe-py | surface/window/scrollprobe.py | no | 3 |
| surface-jobs-cli | surface/src/surface/jobs.py (python -m surface.jobs) | no | 4 |
| library-live-check-py | surface/scripts/library_live_check.py | yes | 3 |
| today-py | surface/scripts/today.py | yes | 3 |
| wake-live-check-py | surface/scripts/wake_live_check.py | yes | 4 |
| talkshot | surface/cockpit/talkshot.py | no | 4 |
| jarvis-reply-check-py | texting/scripts/jarvis_reply_check.py | yes | 4 |
| matrix-rooms/send | texting/scripts/matrix_rooms.py, matrix_send.py | yes | 5 |
| pii-bakeoff-py | texting/scripts/pii_bakeoff.py | yes | 6 |
| live-wake-check-py | voice/scripts/live_wake_check.py | yes | 3 |
| voice-web-check-py | voice/web/check.py | no | 4 |
