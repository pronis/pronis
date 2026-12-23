# Claude Code auto mode, sandboxing and isolation on Ubuntu with AppArmor's user-namespace restriction (2026-12-23)

This note answers five questions about running many long-lived Claude Code sessions on one Linux machine (measured on Ubuntu 26.04, kernel 7.0, Claude Code 2.1.346, `kernel.apparmor_restrict_unprivileged_userns = 1`). Every claim cites a primary source unless marked secondary. Anything not confirmed is marked **unverified**.

## 1. Auto mode: how it works and what it costs

**What it is.** Auto mode replaces permission prompts with a classifier model that reviews actions before they run ([permission modes](https://code.claude.com/docs/en/permission-modes.md)).

**When it runs.** Not on every tool call. Actions matching allow, ask or deny rules resolve first. Read-only actions and edits inside the working directory are auto-approved. Only "everything else" goes to the classifier ([permission modes](https://code.claude.com/docs/en/permission-modes.md)). Anthropic's engineering post describes the same three tiers and says shell commands, web fetches, subagent spawns and filesystem operations outside the project reach the classifier ([engineering post](https://anthropic.com/engineering/claude-code-auto-mode)). On entering auto mode, broad rules such as `Bash(*)` are dropped.

**What it sees.** In Claude Code's own classifier requests it sees user messages, CLAUDE.md content and tool calls, but not most read-only lookups ([permission modes](https://code.claude.com/docs/en/permission-modes.md)). The engineering post says tool results and Claude's own prose are stripped. It uses a two-stage design: a fast single-token filter, then chain-of-thought only if stage 1 flags the action ([engineering post](https://anthropic.com/engineering/claude-code-auto-mode)). Published error rates: on 52 real "overeager" actions the full pipeline let 17% through; on real traffic it blocked 0.4% of benign actions.

**Which model.** Claude Sonnet 5 by default; `CLAUDE_CODE_AUTO_MODE_MODEL` (v2.1.302+) overrides it ([permission modes](https://code.claude.com/docs/en/permission-modes.md)).

**Cost.** Whether auto mode costs plan usage:

- On Pro, Max, Ultra and Team plans, Anthropic states it is "no longer charging Claude Code users on Pro, Max, Ultra, and Team plans for that classifier overhead" ([Anthropic blog, 2026-08-07](https://claude.com/blog/auto-mode-default-in-claude-code)). The billing page adds that on those plans you never see the "not eligible" notice ([classifier billing](https://code.claude.com/docs/en/auto-mode-classifier-billing.md)).
- Classifier requests do count toward token usage on Enterprise and on API, Bedrock, Vertex and Foundry accounts ([permission modes](https://code.claude.com/docs/en/permission-modes.md)).
- Mechanism: on a direct Anthropic connection the server performs the check inside the session's own model request ("server-side classifier review"). Interactive terminal sessions need v2.1.271+ on Pro/Max ([permission modes](https://code.claude.com/docs/en/permission-modes.md)). This box runs 2.1.346, so it qualifies. `/status` shows an "Auto mode server" row reading `Enabled` ([classifier billing](https://code.claude.com/docs/en/auto-mode-classifier-billing.md)).
- No per-call token figure is published. Anthropic says only "a small number of extra tokens per tool call" ([blog](https://claude.com/blog/auto-mode-default-in-claude-code)); the engineering post gives no latency or token numbers. **Unverified:** whether the free overhead also skips the plan's rate-limit window; the docs speak only of billing and token usage.
- You can measure it only on API-type accounts (`/usage`, OpenTelemetry `query_source`) ([classifier billing](https://code.claude.com/docs/en/auto-mode-classifier-billing.md)); a subscription gives no breakdown.
- Dated change: from 2027-02-16 Claude Code stops sending its own classifier requests and always asks the server ([classifier billing](https://code.claude.com/docs/en/auto-mode-classifier-billing.md)).
- Limiting it: there is no budget setting. The levers are fewer actions reaching it (more allow rules, sandbox auto-allow) or a different mode. Note that `--dangerously-skip-permissions` means no classifier runs at all.

## 2. The built-in sandbox under the AppArmor restriction

**Linux mechanism.** bubblewrap for namespaces and filesystem, a proxy for network, and a seccomp filter (the `apply-seccomp` helper) that blocks `socket(AF_UNIX, ...)` ([sandbox-runtime README](https://github.com/anthropic-experimental/sandbox-runtime), [settings reference](https://code.claude.com/docs/en/settings-reference.md)). The README says Ubuntu 24.04+ strips capabilities from user namespaces and that both bubblewrap and the seccomp layer need capability-bearing ones. It suggests the sysctl or "an AppArmor profile that grants `userns`".

**The failure is a known, unfixed bug.**

- Symptom `apply-seccomp: write /proc/self/setgroups (nested userns is capability-restricted...)` is claude-code issue #81799 (2.1.220+). Reporters on Ubuntu 26.04 found Ubuntu's stock `unpriv_bwrap` profile contains `audit deny capability`, and `apply-seccomp` runs as a bwrap child needing CAP_SYS_ADMIN for its own nested namespace ([#81799](https://github.com/anthropics/claude-code/issues/81799)). The sysctl was reported not to be the cause there.
- A maintainer reproduced it and called `allowAllUnixSockets: true` "a reasonable workaround"; the issue was auto-closed "not planned" and locked, with no fix ([#81799](https://github.com/anthropics/claude-code/issues/81799)). #93130 was closed as a duplicate of #43454 on 2026-12-10, also with no fix ([#93130](https://github.com/anthropics/claude-code/issues/93130)).
- The upstream bwrap-side report is sandbox-runtime #428, still open with no maintainer comment ([#428](https://github.com/anthropic-experimental/sandbox-runtime/issues/428)).
- The official docs' AppArmor fix is a `/etc/apparmor.d/bwrap` profile with `flags=(unconfined)` and `userns` ([troubleshooting](https://code.claude.com/docs/en/sandbox-troubleshooting.md)). It addresses bwrap itself failing to start, which is not this failure. A commenter who tried replacing the host profile withdrew the suggestion because it removes capability stripping for every bwrap user, flatpak included ([#81799](https://github.com/anthropics/claude-code/issues/81799)). **Unverified** on this box: that either profile or the sysctl fixes `apply-seccomp`.
- `enableWeakerNestedSandbox` is for unprivileged Docker (`/proc` mounting), and one reporter found it did not help ([settings reference](https://code.claude.com/docs/en/settings-reference.md), [#81799](https://github.com/anthropics/claude-code/issues/81799)). `allowNestedUserNamespaces` loosens the sandbox for commands inside it and is not a fix.
- A commenter suggested loading the socket filter through bwrap's own `--seccomp FD`, which avoids the nested namespace; it was tested by one person and not adopted ([#93130](https://github.com/anthropics/claude-code/issues/93130)).

So the current setup (`allowAllUnixSockets: true` plus `denyRead` on socket directories) is the community-endorsed workaround. #93130 notes the session D-Bus socket and `/tmp` sockets stay reachable under it, which `denyRead` entries on those paths address.

**Read and write semantics.** Writes: working directories, `$TMPDIR` and `allowWrite`. Reads: most files are readable by default; a credentials preset hides `~/.ssh` (except known_hosts and `*.pub`), `~/.aws`, gcloud, Azure, Okta, Vault, Terraform and GnuPG; `allowRead` re-opens a hidden path; `credentials.preset: "none"` turns the list off ([sandbox reference](https://code.claude.com/docs/en/sandbox-reference.md)). Two things close the read gap:

- `permissions.blockReadsOutsideWorkingDirectories: true` (v2.1.257+) stops sandboxed commands, and the Read tool, reading the home folder outside working directories ([sandbox reference](https://code.claude.com/docs/en/sandbox-reference.md)).
- The sandbox does not cover Read, Edit or Write; those need `Read(...)` deny rules ([sandboxing overview](https://code.claude.com/docs/en/sandboxing.md)). Hooks and local MCP servers also run outside it ([sandbox reference](https://code.claude.com/docs/en/sandbox-reference.md)).

**Fewer commands leaving the sandbox.**

- `~/.gitconfig` is not in the hidden list and is readable by default, so where it is denied, that comes from local configuration (**unverified** which entry). Sandboxed `git` cannot write `.git/config`, a protected path, and fails GPG signing because `~/.gnupg` is hidden ([troubleshooting](https://code.claude.com/docs/en/sandbox-troubleshooting.md)).
- Localhost: on Linux each sandboxed command gets its own loopback, and `allowLocalBinding` has no effect. The documented fix is an `excludedCommands` pattern for the command ([troubleshooting](https://code.claude.com/docs/en/sandbox-troubleshooting.md)). The same page says `ssh`, `dig` and most database clients ignore the proxy and need exclusion.
- `excludedCommands` run unsandboxed and still go through permission rules; chaining with `&&`, `cd` or `git -C` can keep them sandboxed ([sandbox setup](https://code.claude.com/docs/en/sandbox-setup.md)).

**Is `allowUnsandboxedCommands: false` viable?** Yes, as a documented "strict sandbox mode". Claude Code then ignores `dangerouslyDisableSandbox` when set in user settings, and commands stay sandboxed unless they match `excludedCommands` ([settings reference](https://code.claude.com/docs/en/settings-reference.md)). The cost is that every command needing the host (git, tests, servers, `ps`) must be listed in advance.

The docs also say the sandbox "isn't a security boundary" and that anyone choosing the commands can get around it ([sandboxing overview](https://code.claude.com/docs/en/sandboxing.md)).

## 3. Middle grounds between bypass and prompts

- **Bypass is documented for isolated environments only.** "Only use this mode in isolated environments like containers, VMs, or dev containers"; allow rules have no effect in it; deny rules still apply ([permission modes](https://code.claude.com/docs/en/permission-modes.md)). In bypass, the sandbox escape needs no approval ([sandbox setup](https://code.claude.com/docs/en/sandbox-setup.md)).
- **Ask rule on the escape hatch.** The settings reference says to add `Bash(dangerouslyDisableSandbox:true)` as an ask rule to be prompted on retries "in auto mode and `bypassPermissions` mode" ([settings reference](https://code.claude.com/docs/en/settings-reference.md)). Zero model cost. Checked on 2026-12-23 with Claude Code 2.1.346: in a headless `claude -p --dangerously-skip-permissions` run with this ask rule, the escape was refused ("Run outside of the sandbox") and listed under `permission_denials`. **Unverified:** that a PermissionRequest hook which forwards prompts to a phone receives it; the docs say a PermissionRequest hook can answer prompts in modes that ask ([permission modes](https://code.claude.com/docs/en/permission-modes.md)).
- **`acceptEdits` plus auto-allow.** `acceptEdits` approves edits and `mkdir/touch/rm/rmdir/mv/cp/sed`; `autoAllowBashIfSandboxed: true` approves sandboxed Bash without a prompt (default `false` since v2.1.324); everything unsandboxed prompts ([permission modes](https://code.claude.com/docs/en/permission-modes.md), [settings reference](https://code.claude.com/docs/en/settings-reference.md)). No model calls.
- **`permissions.disableBypassPermissionsMode: "disable"`** works from any settings file. A session started with the flag then opens in `defaultMode` instead ([settings reference](https://code.claude.com/docs/en/settings-reference.md)).
- **Hooks.** A `PreToolUse` hook returning `"allow"` cannot approve critical-path `rm` ([permission modes](https://code.claude.com/docs/en/permission-modes.md)). Hooks themselves run unsandboxed. Hook-based denial of the escape hatch is plausible but I found no documented example (**unverified**).
- **Zero model usage:** every item above except auto mode.

## 4. Outer-layer isolation

- **Anthropic's own position.** Run `--dangerously-skip-permissions` sessions inside a container, VM or the sandbox runtime; auto mode's classifier "is not an isolation boundary" ([sandbox environments](https://code.claude.com/docs/en/sandbox-environments.md)).
- **`srt claude`** wraps the whole process (tools, hooks, MCP) in the same bubblewrap/seccomp; beta research preview; config in `~/.srt-settings.json` ([sandbox environments](https://code.claude.com/docs/en/sandbox-environments.md)). It uses the same helper, so the userns failure likely recurs (**unverified**; #428 was filed against `srt`).
- **Dev container.** Reference container with a default-deny iptables firewall; needs Docker; Anthropic warns that with the flag it still cannot stop exfiltration of anything mounted, including `~/.claude` credentials ([devcontainer](https://code.claude.com/docs/en/devcontainer.md)). It is "a working example rather than a maintained base image."
- **Docker Sandboxes.** microVM per sandbox ([Docker docs](https://docs.docker.com/ai/sandboxes/)); the page names neither Claude Code nor Linux support (**unverified**). Claude's docs list it as running Claude Code in a microVM ([sandbox environments](https://code.claude.com/docs/en/sandbox-environments.md)).
- **Codex CLI.** Bubblewrap-based on Linux with Landlock as legacy fallback; its docs tell Ubuntu 24.04 users to load the `bwrap` AppArmor profile rather than disable the restriction globally ([Codex sandboxing](https://learn.chatgpt.com/docs/sandboxing.md), [codex-linux-sandbox README](https://raw.githubusercontent.com/openai/codex/3a067484584861606ad842de5bc4ac735a865ddf/codex-rs/linux-sandbox/README.md)). So it shares the AppArmor friction.
- **Gemini CLI.** Docker, Podman, gVisor (`runsc`, strongest, explicit opt-in), or experimental LXC; working directory mounted at the same path ([Gemini sandbox docs](https://github.com/google-gemini/gemini-cli/blob/main/docs/cli/sandbox.md)).
- **nono.** Kernel-enforced sandbox, single binary, no root, Apache-2.0, "APIs are stabilizing" before 1.0 ([nono repo](https://github.com/always-further/nono)). Landlock use is from a secondary source ([docs.rs](https://docs.rs/nono-rs/0.2.1/nono)). Landlock needs no user namespace, so it would avoid this AppArmor issue (inference, **unverified**). Its Claude Code profile was not confirmed.
- **Not researched:** Firejail and a separate Linux user; no sources gathered.

## 5. Easily applicable (all suggested by Claude)

1. **Strict sandbox plus a hand-written exclusion list.** Set `sandbox.allowUnsandboxedCommands: false` and add narrow `excludedCommands` (`git *`, the test runners, `ps *`, server starts). Protects: the model can no longer choose to leave the sandbox. Breaks: anything unlisted fails until listed; `cd x && git` forms stay sandboxed. Cost: zero. Prerequisite: first list, from the session transcripts, which commands leave the sandbox today.
2. **Interim, if (1) is too strict:** ask rule `Bash(dangerouslyDisableSandbox:true)` so each escape reaches the cockpit's approval hook. Breaks: one approval per escape. Cost: zero. Delivery to that hook unverified.
3. **Retire the flag.** `permissions.disableBypassPermissionsMode: "disable"` and `defaultMode: "acceptEdits"` with `sandbox.autoAllowBashIfSandboxed: true`. Protects: restores allow, ask and deny rules and prompts for unsandboxed or unmatched commands. Breaks: prompts return, to the terminal or a PermissionRequest hook. Cost: zero.
4. **Close the read gap.** `permissions.blockReadsOutsideWorkingDirectories: true`, plus `sandbox.filesystem.denyRead` and `Read(...)` deny rules for `~/.config/pronis`, notes folders and browser profiles. Breaks: cross-repo reads need `additionalDirectories`. Cost: zero.
5. **`sandbox.failIfUnavailable: true`**, so a broken sandbox stops commands instead of running them unsandboxed. Cost: zero.
6. **Auto mode as an optional extra** (instead of 3's prompts). Cost: classifier calls, which Anthropic says are not charged on Pro, Max, Ultra and Team plans; confirm in `/status` that the server row reads `Enabled`. Not a boundary ([sandbox environments](https://code.claude.com/docs/en/sandbox-environments.md)).
7. **Do not apply the documented `bwrap` AppArmor profile or the sysctl as an `apply-seccomp` fix:** no evidence they work and they widen host exposure. Keep `allowAllUnixSockets: true` with the `denyRead` socket entries until #43454 or #428 moves.
8. **Higher effort, stronger:** the dev container or `srt claude` for the unattended tabs. Outer-layer cost is setup time, not usage.
