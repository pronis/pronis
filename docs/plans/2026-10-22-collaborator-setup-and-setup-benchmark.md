# A collaborator's box gets the owner's setup, and a benchmark measures what it is worth

Started 2026-10-22. Owner's ask: a collaborator should get the owner's whole
Claude Code configuration with one script, under a separate profile that cannot
harm his own; the memoryfield and rules he gets should match the owner's current
ones; his fresh SOUL should be useful without him writing it; and the one benchmark
run he will likely do once must actually measure what the setup is worth, Qwen3.8
through OpenRouter included.

## What was found (2026-10-22, read from the code, not run)

- `hai-memoryfield/claude/CLAUDE.md` predates the owner's 2026-10 restructure: it
  lacks "Own the state", the multi-agent plan rule, delegation, the context limit,
  the sandbox and permissions sections, and "Rules that load on their own".
- `~/.claude/rules/{code,git,peers}.md` and `hooks/context-rules.sh` (which loads
  them) exist only on the owner's box. Nothing ships them.
- `install.sh` clones the memoryfield but installs no `hai-kit` plugin and runs no
  `hai-memory seed`. The lane's skill suggestions come from box-local seeded pages
  (`generated_by: skill_library_seed`), and `skill_catalogue()` drops any suggested
  name not installed under `~/.claude` or `~/.agents`. A fresh box therefore runs
  the lane with no skills at all, silently.
- `ENGINEERING.md` is tracked, so every box with a current checkout gets the same
  lane rules. The lane's Claude tiers switch every hook, plugin, CLAUDE.md and rule
  off by design, so the interactive setup never reaches the lane; only inlined
  skills and memoryfield notes do.
- `SOUL.local.template.md` is four "Write this section for your own box." stubs;
  `seed.py` is called by nothing but its test.
- The ledger fixture saturates (21/21 for every 27B+ model). The harness built to
  compare setups is `machine/bench/plan.py` (variants, repeats, self-check noise
  floor), never run. Its variants copy skills and a repo-level CLAUDE.md into the
  task repo; they cannot load a whole user configuration, and it runs `claude -p`
  against Anthropic only.
- The collaborator's Forgejo account is read-only, so pages his box writes cannot
  be pushed to the shared memoryfield.

## Chunks

Each chunk is verified before the next starts. Repos: `hai-memoryfield` (its own
git repo, inside the `hai-os` checkout) and `hai-os`.

### 1. Ship the current setup, impersonal (hai-memoryfield)

Files: `claude/CLAUDE.md`, `claude/rules/{code,git,peers}.md` (new),
`claude/hooks/{context-rules.sh,test-context-rules.sh,subagent-safety-rules.sh,caveman-subagent.sh}`
(new), `claude/settings.json`, `README.md`.

- CLAUDE.md follows today's structure section for section; "Who you work with" is a
  fill-in; lines that describe only the owner's machines, vaults or memory server
  are left out.
- Hooks resolve their paths from `${CLAUDE_CONFIG_DIR:-$HOME/.claude}` so they work
  inside a profile.
- `settings.json` wires every shipped hook and lists the plugins and marketplaces
  the owner has enabled (no `env` block, no secrets, no owner paths).
- 2026-10-23, owner's ask ("by default my setup, impersonal"): `settings.json` also
  carries his preference keys (per-model effort and compaction, auto permission mode,
  `cleanupPeriodDays`, interface) and an `env` block holding only the caveman and
  ponytail plugin settings; the profile adds the Playwright MCP server (codegraph when
  installed) and the `notify-clear` autostart. Still left out: anything tied to his
  company (depot, claude-office), his own skills, the anneal and image MCP servers.

Done-check: `test-context-rules.sh` passes against the shipped copies; `jq` parses
the settings; `grep` finds no owner name, hostname or `/home/` path in `claude/`.

### 2. One script installs it as a separate profile (hai-memoryfield)

Files: `claude/install-profile.sh` (new) and its test, README section, and a line
in `claude/CLAUDE.md` pointing at it.

- Builds `${1:-$HOME/.claude-hai}` as a `CLAUDE_CONFIG_DIR`; refuses to write into
  `~/.claude` or a directory it did not create; re-running updates in place.
- Adds the `hai-kit` marketplace and installs every plugin it lists into that
  profile only; writes a `claude-hai` launcher into `~/.local/bin`.
- On a HAI OS box, prints the two lines that point the lane and the seed at the
  profile (chunk 4) and runs `hai-memory seed`.

Done-check: run under a throwaway `HOME`; `~/.claude` there is byte-identical before
and after; the profile has CLAUDE.md, rules, hooks, settings and the plugin list;
`claude-hai -p` in that HOME loads the profile's CLAUDE.md (seen in its init row).

### 3. A useful default SOUL and USER (hai-os)

Files: `machine/alignment/proposals/SOUL.local.template.md`, `USER.template.md`,
`compose.py` only if the template handling needs it.

- The template sections carry the owner's working rules made impersonal, so an
  unfilled box composes a constitution close to the owner's; only the
  person-specific facts stay as fill-ins.

Done-check: `test_compose.py` and `test_alignment.py` pass; composing with the
template alone yields no "Write this section" text in any persona.

### 4. The lane sees the profile's skills (hai-os, hai-context)

Files: `background/coder.py` (`SKILL_ROOTS`, `INSTALLED_PLUGINS`),
`hai-context/.../skill_seed.py`, `install.sh` (seed step), `docs/coding-lane.md`.

- One setting names the Claude configuration directory the lane and the seed read
  skills from, defaulting to `~/.claude`.
- `install.sh` runs the seed once the embedder is up, so a fresh box is not
  skill-less without saying so.

Done-check: a test points the setting at a temp profile and `skill_catalogue()`
returns its skills; the existing coder tests pass.

### 5. The benchmark measures a whole setup, Claude and Qwen3.8 (hai-os)

Files: `machine/bench/{candidate.py,plan.py,plan.example.toml,README.md}`.

- A variant can name a whole configuration directory (the profile) instead of
  loose skills, and a bare one, so "setup vs none" is one plan.
- Qwen3.8 cannot run inside this harness without going around hai-context (it has
  no Anthropic Messages route, and ENGINEERING.md forbids model calls around the
  caps and the ledger). Its leg is the lane instead: the same goals run with
  `control_every = 1`, so every skilled attempt has a skill-less twin on the same
  tier, plus one probe run on this box to show the lane picks skills at all.
  Whether hai-context should grow an Anthropic route so Claude Code itself can
  drive Qwen is the owner's call, asked, not built.
- A runbook in the README: build the task set from one's own transcripts, run
  bare vs profile with repeats, read the report.

Done-check: a two-task, two-variant, one-repeat plan runs end to end on this box
and writes a report; one lane run with Qwen3.8 on `openrouter-selfhost` shows its
skill and control rows in the usage ledger.

## Not in scope

- Giving the collaborator write access to Forgejo (owner's call; without it his
  pages stay on his box).
- The owner's personal skills and hooks (anneal, Syncthing, vault, host notes).

## Status (2026-10-22)

All five chunks landed and were verified: hai-memoryfield 8491124 and 57972fe
(shipped setup, profile installer), hai-os c40c06a (SOUL and USER defaults),
4f66a69 with hai-context e1ddca7 (the lane reads the profile, install seeds),
34e4e2f (bench variants take a whole profile).

Open:
- The ledger lane run on 2026-10-22 (Opus plan, Qwen3.8 executor, 21/21,
  0.39 USD, 385 s) chose no skill for either task, so no control ran: it
  measures nothing about the setup. A plan.py run on a task set built from
  real transcripts is the measurement.
- In that run the Sonnet cleanup step's every Bash call failed with
  `apply-seccomp: write /proc/self/setgroups ... Permission denied` (launched
  through systemd-run); not investigated.
- The executor's instruction names `EvolveJarvis/.venv/bin/python`, which is
  not inside its sandbox.
- marketplace.json still lists lua-lsp, which the owner disabled; refresh.py.
- Whether hai-context grows an Anthropic Messages route, so Claude Code can
  drive Qwen inside plan.py: the owner's call.
