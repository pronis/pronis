# Notes in Solid pods, and a friend's agents on the owner's models

Asked by the owner on 2026-12-11. Status: plan only, nothing built. Recommendations marked "suggested by Claude" wait for the owner's answer.

## What he asked

1. Every note lives in a Solid pod: one pod of his own holding his whole private vault, plus the team pod he shares with collaborators. Pronis connects to several pods directly, so updating information between his computers no longer needs Obsidian open. Obsidian still shows the notes, through the Solid Pod Sync plugin (`obsidian-solid-sync`), and the pods are relied on for backup.
2. A friend's agents (openclaw, in the friend's pocpod0 repository) can run on the owner's models through the sharing door, as an option next to the cloud models they use today.
3. The friend's apps appear in the cockpit or among the companions, not as plain links.

## Where things stand (read 2026-12-11)

- `vault_find` and `vault_read` (`hai-research/src/research/vault.py`, `local.py`) read folders on disk: the private vault from `private = "..."` and the others from `[vaults]` in `~/.config/hai/vaults.toml`, read per call. A read marks the talk secret (D.129).
- The team vault reaches its pod only through the Obsidian plugin, so it moves only while Obsidian runs. The plugin does not poll: a pod-side change arrives at the next full sync (startup or **Sync now**); "sync after changes" pushes only.
- A stdlib Solid client exists, unverified against a live server: `whisperX/scripts/pod_meetings.py` (client credentials, ES256 DPoP proofs with `ath`, nonce retry). No `~/.config/hai/pod-meetings.json` exists on this box.
- The private vault is 444 MB, about 2,500 files (measured on the Omarchy box). It reaches the phone through Obsidian Sync today.
- The sharing door identifies a friend by their Tailscale login and never reads the Authorization header (`context/src/context/guests.py`). It passes `tools` and `tool_choice` through, so tool-calling agents work over it.
- pocpod0's agents pick models in `agents/openclaw.json`, all on OpenRouter. openclaw accepts any OpenAI-compatible server as a custom provider (`models.providers.<id>` with `baseUrl`, `api: "openai-completions"`, `apiKey`, `timeoutSeconds`).

## Decisions for the owner before building

1. **Where his own pod runs.** Suggested by Claude: a Community Solid Server container on the always-on box, reachable only on his tailnet over `tailscale serve` HTTPS, never on the open internet. A pod on a friend's server would put the private vault in someone else's hands.
2. **Obsidian Sync or the pod, not both, on the private vault.** Two sync engines on one folder fight over the same edits. Suggested by Claude: keep Obsidian Sync until the pod has carried the vault for two weeks without a conflict, then turn Obsidian Sync off.
3. **A pod is not a backup.** A note deleted in Obsidian is deleted on the pod at the next sync. Suggested by Claude: daily snapshots of the pod server's data folder (restic), so a deletion can be undone.

## Part A: notes in pods

### A1. The owner's pod server

- A Community Solid Server container, set up by `machine/install/install.sh` the way SearXNG is: image pinned by tag, file backend, data under the box's state folder, port bound to 127.0.0.1, served on the tailnet with `tailscale serve`. Off by default; a setup card tick turns it on.
- The account and the owner's WebID are created once, by a step he starts.
- Done when: the server answers on the tailnet name, a client-credentials token is minted, and a container listing returns with DPoP.

### A2. One pod client

- The client from `pod_meetings.py` moves into `hai-research` as the only Solid client: token by client credentials, DPoP proof per request, nonce retry, list a container, read, write with `If-Match` (or `If-None-Match: *` for a new note), delete. `pod_meetings.py` then imports it instead of carrying its own copy.
- Tested against a real CSS (the image pinned in A1, started once per test session), never a fake alone.
- Done when: the tests pass against the real server, including a DPoP nonce challenge and an expired token.

### A3. A vault can be a pod

- An entry in `vaults.toml` names a pod container instead of a folder, for example `team = { pod = "https://…/team/", creds = "~/.config/hai/pods/team.json" }`. The credentials file is the owner's, mode 0600, never tracked.
- `vault_find` and `vault_read` serve pod vaults the same way as folders, so Talk, the approval card and the secret marking (D.129) are unchanged. Listings are cached for a short time so a find does not list every container on each call.
- Done when: names-only counts from the team pod match the plugin's synced folder, and a read raises the card or rides the talk's grant.

### A4. Writing to a pod

- A new `vault_write` tool, always asked. It writes with the note's ETag from the last read, so it never replaces an edit made meanwhile in Obsidian or on the other computer; a refused write (412) reports the conflict and changes nothing.
- Done when: a write lands and appears in Obsidian after a full sync, and a write racing an edit is refused.

### A5. Obsidian sees pod changes without a click

- In `obsidian-solid-sync` (the owner's plugin, its own repository): a periodic full sync with an interval setting, off by default. Without it, a note Pronis or the other computer wrote shows in Obsidian only after **Sync now** or a restart.
- Done when: a note written on the pod appears in an open Obsidian within one interval, on the desktop and the phone.

### A6. Moving the private vault in

- After A1–A5 and decision 2: the plugin uploads the vault to the owner's pod. A check compares counts and hashes, names-only, between the folder and the pod.
- The vault's own rules hold on the pod: `Data Mining/` exports stay out.

### A7. Docs

- A documentation page on pods (named in `hai-surface/src/surface/library.py` under its hub) and the setup card row for the pod server.

## Part B: a friend's agents on the owner's models

### B1. Letting the friend in

- Share the machine with the friend's Tailscale login, rather than adding them as a member: no paid seat, and their devices stay on their own tailnet. Add their login in the Sharing panel with a daily token cap; open only port 18710 to them in the access policy (`docs/how-to/share-hai-os-over-tailscale.md`).
- Done when: the Sharing panel shows the friend as "Admitted".

### B2. The change in pocpod0 (a pull request to the friend)

- Add a `pronis` provider in `agents/openclaw.json`: `baseUrl` the door's `https://<box>.<tailnet>.ts.net:18710/v1`, `api: "openai-completions"`, a placeholder `apiKey` (the door ignores it), `timeoutSeconds` long enough for a local model, and the model ids the door's `GET /v1/models` lists.
- OpenRouter stays the default; the door is chosen per agent or per session. To check: whether openclaw's `${VAR}` substitution allows choosing the provider from `.env`.
- The openclaw container must resolve the box's tailnet name. Docker containers often cannot reach MagicDNS; to check on the friend's machine, with `dns: 100.100.100.100` in the compose file as the likely fix.
- The door caps one answer at 4,096 tokens; the agents' `maxTokens` must fit under it.
- Done when: one agent turn is answered by the door, the friend's token count rises in the Sharing panel, and no transcript is stored on the owner's box.

### B3. Load

- Six agents, hourly heartbeats and the adversary's probes, before any human chat. Estimate tokens per day from one day of the friend's OpenRouter usage and set the cap from it. Their calls share the Tiiny's single cache with the owner's work and the door's queue order.

## Part C: the friend's apps in the cockpit or the companions

Open: which apps. pocpod0's ACL dashboard and openclaw's control UI run on the friend's machine, on localhost. The answer decides whether they ship as a companion (installed and run on the owner's box) or as a cockpit view of a page served elsewhere.
