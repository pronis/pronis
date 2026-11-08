# HAI OS — the Tiiny inference box

The Tiiny AI Pocket Lab is a small computer built only to run AI models: 80 GB of memory, an NPU, and its own system (TiinyOS) that serves the installed models behind an OpenAI-compatible API with a key. HAI OS uses it as the owner's own inference box: its models appear in the cockpit's model menu beside this box's own model, both can be loaded at once, and "share with friends" can lend it. The design and what was rejected are in `DECISIONS.md` D.105; the build plan is `docs/plans/2026-10-30-sharing-inference.md`, chunk 8.

The first unit was set up on 2026-11-08 on the Ubuntu laptop, and `machine/scripts/tiiny_probe.py` (§3) checked its API against what HAI OS assumes; the findings are on the memoryfield page "Tiiny HTTP contract". Tiiny's own developer docs are at <https://dev.tiiny.ai>.

## 1. Plug it in

1. Connect the Tiiny to the box that runs HAI OS with a USB-C cable, and switch it on.
2. Install Tiiny's command-line tool once: `curl -fsSL https://tiiny-cli.tiiny.cloud/install-linux.sh | bash`. It goes to `~/.local/tiiny/bin`; the installer adds that to the PATH of bash only, so under zsh call it by its full path or add the folder to `~/.zshrc`. TiinyOS, the desktop app, exists only for Windows and macOS.
3. Point it at the box: `tiiny connect <address>`. The address is the other end of the USB link (`ip -4 addr` shows this side, e.g. 192.0.2.14, so the box is .13); `tiiny scan` did not list the box over USB on the first unit, but `connect` works.
4. A new box only: `tiiny init` creates its account. It asks how a forgotten password is recovered: by email (the box must be on Wi-Fi: run `tiiny wifi connect` first, since `init`'s own network scan stopped silently on the first unit) or on the box only, where a forgotten password cannot be recovered and the data is lost.
5. `tiiny login` after every power-on: the box keeps its data encrypted, and until it is unlocked every model route answers 502 and HAI OS shows the box as locked. Three wrong passwords lock you out.
6. `tiiny auth key` prints the API key.
7. In the cockpit, open the model menu in the header. HAI OS finds the Tiiny on the USB link and writes it into `~/.config/hai/boxes.json` as `tiiny` (a second one becomes `tiiny-2`).
8. The setup card now shows a key field for it: paste the key and press Save key. It is written to `~/.config/hai/credentials/box-tiiny`, readable only by you.
9. Open the model menu again: a `tiiny` group below the local models lists every chat model installed on the box, the running one marked ✓.

Picking a Tiiny model loads it there (a minute or two at most) and points chat at it; this box's own model stays loaded, and picking it again points chat back. Turning on "share with friends" also lends the Tiiny's running model, and the Sharing panel has a tick per box. The cockpit's own help pages explain this to the owner: `docs/models.md`, "Your own box on the USB link", and `docs/sharing.md`.

## 2. Why USB only

The Tiiny's API is plain HTTP. On the USB link the traffic stays on a cable between two of the owner's machines, so HAI OS counts the box as local: no redaction, no egress record, and privacy mode allows it. On Wi-Fi or a LAN the prompts and the key would cross a shared network in clear, so `boxes.json` accepts only an address in 172.16.0.0/12, the range the USB link takes, and refuses anything else.

The owner plans to plug the Tiiny into his other box. Everything above runs there unchanged, and every other box of his reaches it over the tailnet through that box's guest door, also counted local, with nothing to configure (D.105 amended; `docs/models.md`, "Your other boxes on the tailnet").

## 3. On arrival: the probe

The contract HAI OS was built against, and the points still open, are on the memoryfield page "Tiiny HTTP contract". Once the unit is plugged in, unlocked and its key saved (§1), run on the box it is plugged into:

```sh
~/Documents/GitHub/hai-os/EvolveJarvis/.venv/bin/python \
  ~/Documents/GitHub/hai-os/machine/scripts/tiiny_probe.py --box tiiny
```

It reads the box's address from `boxes.json` and its key from the key file (never printing it), then reports, for each open point, what the box answered: whether chat needs a `Host` header, which load verb it knows, the bodies for a model that is not running and for a locked box, whether a stream carries `usage`, the busy answer, and tokens per second. Each finding goes onto the memoryfield page, and each point that differs from what `hai-context/src/hai_context/boxes.py` assumes (its `tiiny:` comments) is a fix there with a test.

## 4. When it does not answer

| The cockpit says | What to do |
| --- | --- |
| no key yet | Paste the key in the setup card (§1, steps 6 and 8). |
| its key was refused | The key changed; paste what `tiiny auth key` prints now. |
| locked | Run `tiiny login`; the box keeps its data encrypted until then, after each power-on. |
| not answering; is it plugged in? | Check the cable; `ip -4 addr` should show an address in 172.16.0.0/12. |
| busy with another request | The Tiiny answers one request at a time; retry. |
| did not start | The model does not fit beside what already runs there; pick a smaller one. |

## Files

- `~/.config/hai/boxes.json`: `{"boxes": {"<name>": {"url", "serial", "host"?}}}`, written by the cockpit; `host` is set by hand only if the probe shows the box needs one.
- `~/.config/hai/credentials/box-<name>`: the box's key, mode 0600.
- `~/.config/hai/sharing.json` `boxes`: the boxes whose running model is lent.
- Code: `hai-context/src/hai_context/boxes.py` (the lane), hai-surface `src/hai_surface/boxes.py` (discovery and the key).

## What this replaces

An earlier version of this page planned to build llama.cpp on the Tiiny and point hai-context's one local upstream at it, and to run the R10 benchmark there. Pointing the upstream at it was rejected (D.105): this box's model and the Tiiny's could not be used at once. The R10 benchmark needs llama-server's `/tokenize` and `/slots` routes, which TiinyOS does not offer; running it on the Tiiny would mean replacing its system, which nobody has decided.
