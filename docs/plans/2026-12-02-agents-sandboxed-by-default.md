# Agents sandboxed by default, on the local model, with the internet

**Goal (owner, 2026-12-02).** A person who opens omp in the cockpit, or starts the coding lane, gets an agent that uses this system smoothly: its model comes through hai-context (the local model first), it runs sandboxed without asking for it, and it can still reach the internet to fetch what a project needs. Comparing harnesses on the same local model (`machine/bench/greenfield.py`) stays a supported way to test.

**Where it stood.** The lane's omp levels already ran in `machine/bench/sandbox.py`'s bwrap with only hai-context and the gate bridged in, and no internet (D.45). The `omp-hai` cockpit tab ran omp with no sandbox at all: the approval hook was its only guard, and it could read every file the owner can (`DECISIONS.md` rejected sandboxing the tabs on 2026-11-11 as "a change to how every launcher starts"; the owner asked for it now). The lane's `web` switch exists since a59a5e24 but only the bench could set it.

## Chunks

1. **Tab sandbox (hai-os).** `machine/policy/tab_sandbox.py`, stdlib, runs `-- <argv>` inside bwrap through `sandbox.bwrap_argv`, with the same paths as outside: HOME is a tmpfs at the real home path; the tab's folder is writable; the composition root, `~/.bun` and the omp profile named by `--profile` are mounted (the profile writable); the internet is open through pasta and the loopback reaches only hai-context and the gate (`bridge.py`). The tab's state dot reaches tmux through a relay file the launcher reads on the host (`pane_state.js`), because the tmux socket would let the agent type into any other tab. `bwrap_argv` gains `home`, `mount_at` and `new_session`. Done: a live omp tab in a throwaway tmux answers through hai-context, writes in its folder, cannot read `~/.ssh` or `~/.config/hai`, reaches the internet, and its pane state changes.
2. **The cockpit starts `omp-hai` through it (surface).** `sandbox = true` on a launcher in `terminals.toml` wraps its argv in `tab_sandbox.py`; the doctor's launcher check still checks the program itself. `HAI_TAB_SANDBOX=0` on hai-surface.service turns it off for one box (a pane never sees the cockpit's environment, so the cockpit reads it). Done: surface tests, then a real tab.
3. **The lane's `--web` (hai-os).** `coder.py --web` opens the internet for the run's omp levels; the agent's prompt says whether it has the network. Done: test_coder, one real run.
4. **Docs.** `docs/coding-lane.md`, the terminals page, `machine/bench/README.md` (already has greenfield), DECISIONS entry.

Not in this plan: sandboxing `claude`, `omp` (the owner's own) and `omp-cloud` tabs; a per-host egress allowlist (pasta opens all of it).

## State (2026-12-02 evening)

Chunks 1 to 3 landed (D.181). hai-memory's search and read tools work inside (the checkout's old name is mounted too, for venv shebangs; the embedder is reached through a proxy that adds its key outside). Open: a cockpit `omp-hai` tab seen running sandboxed after hai-surface restarts; the terminals page in the cockpit library names the sandbox.
