# Your first Pronis box

By the end of this you will have the whole composition running on your own machine, a status board that says so, and an answer to a question you typed, produced by a model on your disk through the context proxy, with nothing leaving the machine.

Allow forty minutes, most of it downloads. You need a Linux account with `git` and `python3`.

> **Not yet run end to end.** Steps 1, 3, 5, 7 and 8 are transcribed from the installer's and boot's READMEs and have not been executed from start to finish. The first real run corrects this page; see [Provenance](#provenance).

On Windows, run everything below inside WSL2; [On Windows, use WSL2](../windows.md#on-windows-use-wsl2) sets it up first and lists the steps that differ. On a Mac, run it inside the Linux VM that [On a Mac](../how-to/run-hai-os-in-a-vm.md#on-a-mac) sets up. On Linux too, you can keep Pronis apart from your own desktop in a virtual machine and use it from your usual browser: [Run Pronis in a virtual machine](../how-to/run-hai-os-in-a-vm.md) sets up the guest, you follow this page inside it, and in step 7 you open the cockpit from your own browser as [Reach the cockpit from the host](../how-to/run-hai-os-in-a-vm.md#4-reach-the-cockpit-from-the-host) shows.

One prerequisite needs an administrator, once. `hai-hands` depends on pygobject, which publishes no wheel, so the installer builds it from source against the system cairo and gobject-introspection headers. A stock Ubuntu/Mint desktop does not ship them, and without them step 3 fails with `ERROR: Dependency "cairo" not found (tried pkg-config)`:

```sh
sudo apt install libcairo2-dev libgirepository1.0-dev pkg-config python3-dev
```

(Fedora: `cairo-devel gobject-introspection-devel pkgconf-pkg-config python3-devel`. Arch: `cairo gobject-introspection pkgconf`.) The installer checks for these in step 1 and stops there with this command if they are missing. Beyond them you do not need `sudo`: nothing else is installed outside your home directory.

The installer also needs Rust (it builds the engine's memory extension) and stops in step 1 without it. rustup installs it in your home directory:

```sh
curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh -s -- -y && . "$HOME/.cargo/env"
```

## Words used on this page

- **Composition**: the whole of Pronis, the engine and its sidecars together, which this repository, the composition root, holds together.
- **Engine**: OpenJarvis, the agent framework everything else hangs on, forked here as EvolveJarvis.
- **Sidecar**: a repository that owns one job (the surface, the context window, the senses, the voice and so on) and speaks one frozen contract to the engine.
- **Box**: the computer Pronis runs on, with the window and cockpit you see, the services behind them and what they record about themselves.
- **Cockpit**: the page in your browser, or in the always-on window, where you see and use Pronis, laid out as panels.
- **Addon**: a feature that is not part of the core, switched on or off in the Marketplace.
- **Tailnet**: a private Tailscale network, which only invited machines can join.

## 1. Get the composition root

```sh
git clone <your hai-os remote> ~/Documents/GitHub/hai-os
cd ~/Documents/GitHub/hai-os
```

Any directory works; `~/Documents/GitHub/hai-os` is only an example. The installer links `~/.local/share/hai/root` to wherever you cloned it, and everything else names that link. Run everything below from that directory. You do not clone the other repos by hand; the installer does it in step 3.

### If the repositories are hosted on someone else's machine

Pronis can be served from a private Forgejo instance reachable only over a Tailscale network, which is how the author shares it. In that case the person running the server owes you three things before you start: an invitation to the Tailscale network, an account on the Forgejo instance, and the address the instance answers on (for this composition, `https://hai.example.ts.net/hai`).

Accept the invitation, install Tailscale on your own machine and bring it up. Confirm you can reach the server before going further, since every step below depends on it:

```sh
curl -sI https://hai.example.ts.net/ | head -1
```

An `HTTP/2 200` or a redirect to a login page both mean the network is working. Anything else means it is not, and retrying the clone will not help. The three failures seen so far each have one cause:

- **A hang, then a timeout.** Either the server is asleep (see the end of this section), or the owner has not yet admitted your Tailscale login to the git server. Joining the tailnet does not do that: the owner adds your login to the access policy by hand. Send them the login your Tailscale client shows (`tailscale status --self`, or the account name in the tray menu).
- **`Could not resolve host`.** Your machine is not using Tailscale's DNS, so the `*.ts.net` name means nothing to it. Check with `tailscale debug prefs | grep -i CorpDNS`. If it says `false`, fix it with `tailscale set --accept-dns=true`. If it already says `true`, your system's resolver is not taking Tailscale's (a fixed `/etc/resolv.conf` with no systemd-resolved, for instance), and `resolvectl status tailscale0` shows it.
- **`Connection refused`.** The server's git service is down. Tell the owner.

What `tailscale status` shows is not what you can reach. You may see several of the owner's machines listed, but the access policy lets you reach exactly one of them, on HTTPS only: ping, SSH and every other port are dropped on purpose. A `-` in the last column means online with no open connection, not missing. A machine that is down says `offline` in plain words.

Before the first clone, sign in once in a browser at `https://hai.example.ts.net/`. A new account is created with a password you must change at first login. Until you change it, the account can do nothing: every clone fails with a 403. While you are signed in, enable two-factor authentication and create the access token the next step needs.

The repositories are private, so git asks for a username and password on each one, and the installer clones eight of them without stopping to let you type. Store the credential once, before anything clones:

```sh
git config --global credential.helper store
git clone --origin forgejo https://hai.example.ts.net/hai/hai-os.git ~/Documents/GitHub/hai-os
```

That first clone is the one that prompts. Give your Forgejo username and, as the password, an access token generated in the web interface under **Settings → Applications**, not your login password.

Give the token read and write scope on the repositories: the sync in step 5 pushes this box's own commits back, and a read-only token turns every one of those pushes into an authentication failure. Give it read scope on notifications and on issues too: the box reads your notifications with this token to tell you when someone comments on an issue or pull request you opened (see [Notifications](../notifications.md)).

Every later clone and fetch reuses the credential silently. The token is written in plain text to `~/.git-credentials`, so make the file readable only by you (`chmod 600`).

**On Windows, or anywhere Git Credential Manager is installed** (Git for Windows ships it, and most Git GUIs use it), the clone opens a browser page that says only `Forbidden`, even while you are signed in. Git Credential Manager is trying to sign in through Forgejo's OAuth, which this server switches off. Tell it to ask for a username and password instead, then clone again with your username and the token:

```sh
git config --global credential.https://hai.example.ts.net.provider generic
```

`--origin forgejo` names the remote, and it matters: the sync in step 5 moves commits only through a remote called `forgejo`, and skips any repository that has none. If you cloned without it, the installer renames the remote for you in step 3, as long as it points at the same server. It then asks the server whether it accepts a push, so you find out about a read-only token there, while you are still at the keyboard. If it prints a refusal, mint a token with write scope, store it, and run the installer again. The installer is idempotent, and re-running is the intended way to pick up a fixed credential.

Once the repositories have moved to GitHub (`machine/sync/remotes.toml` says `cutover = true`), the remote is called `origin`, and the private repositories (the texting, money and prospects addons and the shared memory) need your GitHub login. Run `gh auth login` and then `gh auth setup-git`, or make a fine-grained token (resource owner pronis, Contents: read) and store it with `git config --global credential.helper store`. Without a login the installer prints these steps, skips those repositories and finishes the rest; run it again after logging in.

Finally, tell the installer where the repositories live. Without this it looks for them on GitHub, where they are not published:

```sh
export HAI_GIT_BASE=https://hai.example.ts.net/hai
```

Keep that variable set for the rest of this page.

The server is a laptop rather than a machine that is always on, so clones and fetches only work while it is awake and connected. A failure at three in the morning is usually that, not a broken setup.

## 2. See what the installer will do

```sh
machine/install/install.sh --dry-run
```

It prints six numbered steps and executes none of them. The last line is:

```
hai-install: dry run complete — nothing was written
```

Read the six steps. Everything the next command does is on that list.

## 3. Build the box

```sh
machine/install/install.sh
```

The same six steps, for real. The installer:

- checks your tools;
- clones the engine, the sidecars, the shared memory pages and the addons you enabled;
- resolves each one's locked dependencies;
- mints one secret per caller under `~/.config/hai/tokens/` (mode `0600` each: `gateway`, `cockpit`, `senses` and the rest, which is what steps 7 and 8 read; `~/.config/hai/token` is kept as a copy of the gateway's for anything predating the split);
- installs the systemd user units under `hai.target`;
- points the engine at the context proxy;
- finishes by running the doctor.

**The doctor's red lines here are correct.** Nothing is started yet. The last lines tell you what to run next:

```
hai-install: done
  start:   systemctl --user enable --now hai.target
  status:  …/machine/doctor/hai-doctor
```

## 4. Put a model on it (optional)

The installer stops at a box that boots; it never spends your bandwidth without asking. Chat needs one model somewhere, and it need not be on this box: a friend's model shared with you ([Sharing](../sharing.md)), a model box of your own, or a cloud tier through hai-context ([Talk and models](../talk-and-models.md)) work instead. To run one here, check the price first:

```sh
machine/install/model-backend.sh --dry-run
```

```
== 1/3  llama-server (b10853, prebuilt Vulkan build — GPU where there is one)
   would download llama-b10853-bin-ubuntu-vulkan-x64.tar.gz  (32.7 MB)
== 2/3  chat model (NVIDIA-Nemotron-3-Nano-4B-UD-Q4_K_XL.gguf)
   would download …NVIDIA-Nemotron-3-Nano-4B-UD-Q4_K_XL.gguf  (2988.0 MB)
== 3/3  embedding model (nomic-embed-text-v1.5.Q8_0.gguf)
   would download …nomic-embed-text-v1.5.Q8_0.gguf  (139.4 MB)
hai-model-backend: dry run complete — nothing was downloaded
```

Then spend it. The download is about 3 GB: a llama.cpp server binary, the default chat model and the small embedding model the memory search uses:

```sh
machine/install/model-backend.sh
```

If you skip this step, everything still comes up with nothing behind the proxy. `hai-llama-server.service` has a `ConditionPathExists` on that binary, so with no model it is _skipped_, silently and successfully. The gateway starts without a model and reaches one when a chat is sent.

Voice is optional too, and this page does not install it. Voice means Talk's microphone and spoken replies, and the "hey jarvis" wake word, which is the Voice addon you switch on in the Marketplace once the app is installed. Tick **Voice** on the cockpit's setup card the first time you open the cockpit, or run `machine/install/companions.py add voice && machine/install/companions.sh` (about 1.7 GB).

## 5. Start it

```sh
systemctl --user enable --now hai.target
```

Nothing prints. That one target pulls up the whole composition: the model server, the context proxy, the engine, the surface gateway, the ingest door, the cockpit page, the machine sense adapter, and the background timer.

The installer's closing lines suggest `pronis up` instead: it runs this same command, also enables the sync timer, and then waits until each service answers.

### If the repositories are hosted on someone else's machine

On a box whose repositories live on a Forgejo server, one more thing is already running: a timer that keeps the ten checkouts level with the server. Step 3 enabled it, and it is the only unit the installer starts by itself. `hai.target` deliberately does not pull it up, because the checkouts should stay level whether or not the composition itself is running.

Every fifteen minutes the timer fetches each repository, fast-forwards the ones that have nothing of yours in the way, and pushes the commits you made here. It never commits, never merges anything that is not a fast-forward, and skips whatever it cannot do safely. To read what it did:

```sh
journalctl --user -u hai-git-sync.service -n 20
```

`level at <sha>` on every repository is the ordinary case.

## 6. Ask the box what state it is in

Two questions, two commands. First, _are the units up_:

```sh
machine/boot/haictl.py status
```

Then, _what did each part actually say_:

```sh
machine/doctor/hai-doctor
```

The doctor asks every part of the composition and prints its answer verbatim: the HTTP status line, the first bytes of the body, the exact error. On a started box every line reads `up` (a green `●`; `◐` is impaired, `○` absent, a yellow `◌` missing: optional programs this box never installed, such as Claude Code or omp, which do not fail the exit code), and the command exits `0`:

```
hai-doctor  19 parts: 19 up

  ● openjarvis server  up        GET http://127.0.0.1:8000/livez -> 200 {"status":"ok"}
  ● model endpoint     up        GET http://127.0.0.1:18703/health -> 200 {"status":"ok"}
  ● context :18701     up        GET http://127.0.0.1:18701/healthz -> 200 ok
  ● senses :18702      up        GET http://127.0.0.1:18702/healthz -> 200 {"ok": true, "pending": 0}
  ● cockpit :18704     up        GET http://127.0.0.1:18704/ -> 200 <!doctype html> …
  ● local tokens       up        ~/.config/hai/tokens: 7 principals (cockpit, doctor, evals, gateway, scheduler, senses, surface)
  …
```

If a line is not `up`, stop here and read [how to find out what is broken](../how-to/find-out-what-is-broken.md). The rest of this tutorial assumes a green board.

## 7. Open the cockpit

The page lives on `:18704`, and it needs the shared token exactly once. A browser cannot put a header on a WebSocket, so the page reads the token from the URL the first time and keeps it in `localStorage` afterwards:

```sh
xdg-open "http://127.0.0.1:18704/?token=$(cat ~/.config/hai/tokens/cockpit)"
```

On a box you reached over SSH (a virtual machine, or a machine with no screen), this command has no desktop to open into. Open the cockpit from the browser of the machine you are sitting at instead, through an SSH tunnel: [Reach the cockpit from the host](../how-to/run-hai-os-in-a-vm.md#4-reach-the-cockpit-from-the-host).

The page strips `token=` out of the address bar as it loads, so the reload and the bookmark you make from it carry no secret. You get a live view of what the system is doing: what it noticed, what it is thinking, what it says.

If it shows `unauthorized — bad or missing token`, you opened it without the query string. Re-run the command above.

## 8. Talk to it

The cockpit is one way in. The command line is the other:

```sh
env LLAMACPP_API_KEY="$(cat ~/.config/hai/tokens/gateway)" \
  EvolveJarvis/.venv/bin/jarvis ask "what is on port 18701?"
```

The key has to be in the environment of _your_ shell; the gateway unit exports it for itself only. Without it you get `Default engine 'llamacpp' is unavailable; using 'vllm'` and then `No model available on engine.`

That question travelled from your shell to the engine, out to `hai-context` on `:18701`, through the context window and the ledger, to a model file on your own disk, and back. No account, no API key, no network.

## Your first five minutes in the cockpit

The cockpit is a grid of panels grouped into pages; a fresh box has four: Home, Setup, Coding and Cockpit. The header holds the avatar, a line saying what is running now and the last thing the box said. The title's dot and the strip beside it draw only what is wrong, so a healthy header says nothing.

To reach a page, press its button in the header, or open the page list with Ctrl+K. Every panel has a **?** button in its heading that opens that panel's own documentation page. Click the avatar to open the library: its How-to tab starts with this tutorial, and its Documentation tab lists one main page per subject, the box first, where a newcomer starts. The name at the top left of the header opens the introduction, what the box is and how its parts fit.

The first time you open the cockpit after the install, a gold ring turns around the avatar, with "New here? Take the tour" under it. Click either for a tour of about eight minutes, narrated by the box and written into Talk as it goes: the library behind the face with its guides and the documents to read first, the four pages, the model menu and lending your model to friends, how to change the layout, the Marketplace, the engine underneath, and the help on every panel. It ends in Talk, where you can ask about any of it. The × beside the chip puts it away; the small play button under the face, or Ctrl+K and "tour", plays it, or a single panel's tour, any time ([The tour](../surface.md#the-tour)).

To ask the model a question, use the Talk panel on the Cockpit page: type in the box that says "Message hai…" and press Enter, or press Talk and speak. Past talks are listed on the left, and the conversation on the right.

## Add more from the Marketplace

A fresh install runs the core plus the addons the catalogue turns on by default: research (cited web research and vault search for the agent), desktop control and the morning brief. Everything else, such as messages, voice, events and news, money and the desktop senses, is off until you switch it on. The welcome tour shows the Marketplace, and the setup card has a Marketplace button too.

To open it later, open the window menu (the first button left of the avatar) and press its +, beside the pencil that edits the layout. It has three tabs: Addons (switch a feature on or off), Companions (programs that work with Pronis, installed from a tick-list) and Blueprint (the one-page map of the system). Switching an addon on downloads it, links its panels, jobs and services, and opens a terminal tab that finishes the install. [The Marketplace](../marketplace.md) describes each step.

## What you have now

A box that boots the whole composition from one target, one secret file protecting every hop, one status page, and a model answering locally. It comes back on its own after a reboot, because `enable` in step 5 set that up.

## Where to go next

- **What is this made of?** [`SYSTEM.md`](../../SYSTEM.md) — every component on one page, with its port, its contract and where its decisions live.
- **I want to do a specific thing.** [`docs/how-to/`](../how-to/README.md) — back up, diagnose, import a corpus, bring up a second box.
- **How do I change a component?** That repo's `docs/ARCHITECTURE.md`, then `SYSTEM.md`'s "How to change one of them".
- **Why is it built this way?** The Marketplace's **Blueprint** tab weighs the alternatives slot by slot (its data is [`docs/hai-os-blueprint.json`](../hai-os-blueprint.json)).

## Provenance

Written 2026-09-08 against the scripts as they stood, not from memory. Steps 2, 4 and 6 were run on this box and their output is quoted from those runs. Steps 1, 3, 5, 7 and 8 are transcribed from `machine/install/README.md` and `machine/boot/README.md` and have **not** been executed end to end: an agent may not install into the owner's `$HOME`, touch the live session bus, or open a window on the desktop (`RULES.md`). The first real run is the owner's; correct this page from it.
