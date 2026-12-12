# Pronis — the Tiiny inference box

The Tiiny AI Pocket Lab is a small computer built only to run AI models: 80 GB of memory, an NPU, and its own system (TiinyOS) that serves the installed models behind an OpenAI-compatible API with a key. Pronis uses it as the owner's own inference box: its models appear in the cockpit's model menu beside this box's own model, both can be loaded at once, and "share with friends" can lend it. The design and what was rejected are in `DECISIONS.md` D.105; the build plan is `docs/plans/2026-10-30-sharing-inference.md`, chunk 8.

The first unit was set up on 2026-11-08 on the Ubuntu laptop, and `machine/scripts/tiiny_probe.py` (§3) checked its API against what Pronis assumes; the findings are on the memoryfield page "Tiiny HTTP contract". Tiiny's own developer docs are at <https://dev.tiiny.ai>.

## 1. Plug it in

1. Connect the Tiiny to the box that runs Pronis with a USB-C cable, and switch it on.
2. Install Tiiny's command-line tool once: `curl -fsSL https://tiiny-cli.tiiny.cloud/install-linux.sh | bash`. It goes to `~/.local/tiiny/bin`; the installer adds that to the PATH of bash only, so under zsh call it by its full path or add the folder to `~/.zshrc`. TiinyOS, the desktop app, exists only for Windows and macOS.
3. Point it at the box: `tiiny connect <address>`. The address is the other end of the USB link (`ip -4 addr` shows this side, e.g. 192.0.2.14, so the box is .13); `tiiny scan` did not list the box over USB on the first unit, but `connect` works.
4. A new box only: `tiiny init` creates its account. It asks how a forgotten password is recovered: by email (the box must be on Wi-Fi: run `tiiny wifi connect` first, since `init`'s own network scan stopped silently on the first unit) or on the box only, where a forgotten password cannot be recovered and the data is lost.
5. `tiiny login` once, with your password. After every power-on the box keeps its data encrypted, and until it is unlocked every model route answers 502 and Pronis shows the box as locked. Unlocking needs `tiiny login` again but no password, since the CLI keeps your login: `pronis-tiiny-login.timer` (`machine/boot/tiiny-login.sh`) checks each minute and runs it whenever `tiiny status` says the box is locked. It never types a password, so it cannot spend one of the three wrong tries that lock you out. Its log: `journalctl --user -u hai-tiiny-login`.
6. `tiiny auth key` prints the API key.
7. In the cockpit, open the model menu in the header. Pronis finds the Tiiny on the USB link and writes it into `~/.config/pronis/boxes.json` as `tiiny` (a second one becomes `tiiny-2`).
8. The setup card now shows a key field for it: paste the key and press Save key. It is written to `~/.config/pronis/credentials/box-tiiny`, readable only by you.
9. Open the model menu again: a `tiiny` group below the local models lists every chat model installed on the box, the loaded one with a green dot and the word `loaded`.

Picking a Tiiny model loads it there (a minute or two at most) and points chat at it; this box's own model stays loaded, and picking it again points chat back. Turning on "share with friends" also lends the Tiiny's running model, and the Sharing panel has a tick per box. The cockpit's own help pages explain this to the owner: `docs/models.md`, "Your own box on the USB link", and `docs/sharing.md`.

## 2. Why USB only

The Tiiny's API is plain HTTP. On the USB link the traffic stays on a cable between two of the owner's machines, so Pronis counts the box as local: no redaction, no egress record, and privacy mode allows it. On Wi-Fi or a LAN the prompts and the key would cross a shared network in clear, so `boxes.json` accepts only an address in 172.16.0.0/12, the range the USB link takes, and refuses anything else.

The owner plans to plug the Tiiny into his other box. Everything above runs there unchanged, and every other box of his reaches it over the tailnet through that box's guest door, also counted local, with nothing to configure (D.105 amended; `docs/models.md`, "Your other boxes on the tailnet").

## 3. On arrival: the probe

The contract Pronis was built against, and the points still open, are on the memoryfield page "Tiiny HTTP contract". Once the unit is plugged in, unlocked and its key saved (§1), run on the box it is plugged into:

```sh
~/.local/share/pronis/root/engine/.venv/bin/python \
  ~/.local/share/pronis/root/machine/scripts/tiiny_probe.py --box tiiny
```

It reads the box's address from `boxes.json` and its key from the key file (never printing it), then reports, for each open point, what the box answered: whether chat needs a `Host` header, which load verb it knows, the bodies for a model that is not running and for a locked box, whether a stream carries `usage`, the busy answer, and tokens per second. Each finding goes onto the memoryfield page, and each point that differs from what `context/src/context/boxes.py` assumes (its `tiiny:` comments) is a fix there with a test.

## 4. When it does not answer

| The cockpit says | What to do |
| --- | --- |
| no key yet | Paste the key in the setup card (§1, steps 6 and 8). |
| its key was refused | The key changed; paste what `tiiny auth key` prints now. |
| locked | For the first minutes after power-on it is only starting. Past that, Pronis runs `tiiny login` by itself within a minute (§1, step 5); if it stays locked, run `tiiny login` yourself and read `journalctl --user -u hai-tiiny-login`. |
| not answering; is it plugged in? | Check the cable; `ip -4 addr` should show an address in 172.16.0.0/12. |
| busy with another request | The Tiiny answers one request at a time; retry. |
| did not start | The model does not fit beside what already runs there; pick a smaller one. |
| (nothing: the box is gone from the USB list) | It dropped off the link, which happened twice on 2026-11-12 after about 15 minutes of back-to-back work, with the box hot. Let it cool for a while, then unplug its power and plug it back in. No command brings it back. |

## 5. How hard Pronis works it

The Tiiny works on one request at a time, and after each one it rests before the next starts. This holds whoever asks: your chats, the background jobs, a benchmark, an `@jarvis` call, a guest you lend it to, speech and images. Requests that arrive meanwhile wait in hai-context, in the order they came, instead of piling onto the box. Reading what the box runs and listing its models do not count as work. Two hand-run scripts still talk to the box's own API: `machine/scripts/tiiny_probe.py`, whose purpose is to test that API as it is, and `tiiny_bench.py`'s model start and stop, which hai-context leaves to the cockpit; every answer the bench asks for, including its "is it loaded yet" checks, goes through the queue.

Your own requests go first. A request that comes from a benchmark or a scheduled job counts as background even when it does not say so, because a benchmark's calls once held the box for hours while the owner's chats timed out (2026-11-26). When one of your requests arrives while a background call is running on the box, or is waiting there for its turn, and the Sharing panel's switch (`sharing.json` `owner_first`, off by default) is on, hai-context stops that call, answers its sender `503` with the code `owner_first` and `Retry-After: 60`, and sends yours next. A scheduled job's call tries again after the wait; a benchmark's harness decides for itself what a stopped call means for its cell. The Sharing panel's "background jobs give way to" setting still decides whom background requests wait for before they start; set to **nobody**, a background request is served like yours and is never stopped.

The rest is set per box in `boxes.json`: `pause_s` is the shortest rest in seconds, and `rest_ratio` makes the rest grow with how long the box just worked. With the values written into every Tiiny the cockpit finds (`pause_s` 5, `rest_ratio` 1.0), a request that kept the box busy for 40 seconds is followed by 40 seconds of rest, so the box works at most half the time. A value you set yourself is kept. A value that is not a number in range (`pause_s` from 0 to 600, `rest_ratio` from 0 to 10) removes the box from the list until it is fixed, so a typo never runs it without a rest. An edit applies from the next request; nothing needs restarting. When a person is waiting (you, or a guest you lend the box to), they wait only part of the rest: `person_rest_ratio` of it, at most `person_rest_max_s` seconds, never less than `pause_s`, and they go ahead of background requests that are still waiting out the rest. The part they skipped is added to the rest after their request, so the box still gets all of it, and background jobs wait it out. A person's calls in a row (an agent turn that makes a dozen model calls) wait no rest between them at all: their rest comes after the last one. This holds while the box has worked under `person_run_s` seconds (default 180) since it last rested in full; past that, the run waits the pause once before going on, so the box is never kept busy for long without a gap. Without the two keys a person waits the whole rest, as everyone does; on the owner's own box they are 0.2 and 120, so after a 26-minute job you wait two minutes instead of 26, and after a 40-second one you wait the 8 seconds that are a fifth of it. A rest under way survives a restart of hai-context: its end is kept in `~/.local/state/pronis/box-rest.json` and read back when hai-context starts, since a sync restarts it right after a long job, when the rest is longest.

Why: on 2026-11-12 the box dropped off USB twice, each time after about 15 minutes of two to four requests at once with no gap between them (hai-context's exchange log). Only the Qwen3.6-35B-A3B chat model was asked for, with no image, speech or guest request. The owner found it hot afterwards. Heat is the leading suspect, not a measured fact: the box reports no temperature. The values are a guess at a safe duty cycle, to be loosened once a long run at them passes without a drop.

## Files

- `~/.config/pronis/boxes.json`: `{"boxes": {"<name>": {"url", "serial", "host"?, "pause_s", "rest_ratio", "person_rest_ratio"?, "person_rest_max_s"?, "person_run_s"?, "rest_max_s"?}}}`, written by the cockpit; `host` is set by hand only if the probe shows the box needs one; the two rest settings are §5.
- `~/.config/pronis/credentials/box-<name>`: the box's key, mode 0600.
- `~/.config/pronis/sharing.json` `boxes`: the boxes whose running model is lent.
- Code: `context/src/context/boxes.py` (the lane), hai-surface `src/surface/boxes.py` (discovery and the key).

## What this replaces

An earlier version of this page planned to build llama.cpp on the Tiiny and point hai-context's one local upstream at it, and to run the R10 benchmark there. Pointing the upstream at it was rejected (D.105): this box's model and the Tiiny's could not be used at once. The R10 benchmark needs llama-server's `/tokenize` and `/slots` routes, which TiinyOS does not offer; running it on the Tiiny would mean replacing its system, which nobody has decided.
