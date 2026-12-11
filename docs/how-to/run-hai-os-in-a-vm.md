# Run Pronis in a virtual machine and use it from a browser

This guide runs the whole composition inside a Linux virtual machine with no desktop, and uses the cockpit from a browser on the host machine. Any host that runs a Linux VM works: KVM or GNOME Boxes on Linux, UTM or Parallels on a Mac, Hyper-V or VirtualBox on Windows. On Windows, [WSL2](../windows.md#on-windows-use-wsl2) is the lighter variant and needs no SSH tunnel. Set it up from that page, then steps 5 to 8 below apply as written.

Earlier runs walked this route. The problems they hit are folded in below, and the ones the installer now handles are named as handled. A Mac is a host like the others; [On a Mac](#on-a-mac) says what differs.

## What you get and what you lose

Everything headless runs as on a desktop box: the engine, the context proxy, the cockpit, background jobs, the git sync, the coding lane and its sandbox. What needs a Linux desktop does not run: the avatar window, hai-hands (it drives the guest's desktop, and there is none), notification capture and desktop idle detection.

A VM rarely gets the host's GPU, so the local model runs on the CPU and answers slowly. A friend's shared model or a cloud tier through hai-context is the usual way round it (see step 7).

## On a Mac

Pronis has no native macOS version. A Mac runs the Linux guest below and uses the cockpit in its own browser. Read this section first, then follow steps 1 to 8 with the changes it names.

- **Pick the guest's architecture by the Mac's chip.** An Apple-silicon Mac (M1 and later) runs an arm64 guest: download the arm64 Ubuntu Server 24.04 image, and in UTM choose **Virtualize**, never **Emulate** (which runs an x86 guest in software, far too slow for a model). An Intel Mac runs the x86_64 image as any other host does. UTM, Parallels and Lima all work; UTM is free.
- **The installer handles arm64.** On an aarch64 guest the model step downloads llama.cpp's arm64 build (CPU only) instead of the x86_64 one. The optional companions Syncthing, ActivityWatch, omp and Claude Code are pinned only for x86_64, so there the installer prints "no pinned aarch64 build" and leaves them out. Install them by hand if you want them. The chat bridges ship both architectures.
- **The guest has no GPU.** A Linux guest on a Mac cannot use the Mac's GPU, so the local model runs on the CPU and answers slowly. Step 7 (a friend's model or a cloud tier) is the way round it. Serving the guest from a llama-server running on the Mac's own GPU has never been tried here.
- **Size the guest against the Mac.** Give it at most half the Mac's memory (16 GB for the guest is a lot on a 16 GB Mac). A smaller guest needs a smaller model.
- **Keep the checkout on the guest's own disk**, not in a folder shared from macOS, because the installer's token files rely on Linux permissions, as with `/mnt/c/` under WSL2.
- **Open the cockpit with `open`** in step 4, where the Linux commands say `xdg-open`:

  ```sh
  open "http://127.0.0.1:18704/?token=$(ssh you@the-guest cat .config/pronis/tokens/cockpit)"
  ```

- **A sleeping Mac pauses the guest.** Its services stop, the tunnel drops and nothing runs overnight. On mains power, `caffeinate -s` in a Terminal tab keeps the Mac awake. After a sleep, restart the tunnel and reload the page.
- **What a Mac cannot reach:** the vault in step 5 lives in the guest, and seeing it in Obsidian on the Mac is not covered (the Syncthing companion is not installed on arm64).

Nobody has run this on an Apple-silicon Mac yet. A stubbed script test checks the arm64 model download; the rest of this section comes from how the tools work, not from a walk-through. Report the first install's differences here.

## 1. Create the guest

Ubuntu Server 24.04 or later, with 4 virtual CPUs, 60 GB of disk and as much memory as the host can spare. 8 GB or more is the comfortable size. The 19 November and 8 December runs had 4 GB of memory plus a 4 GB swap file: everything worked, but on 4 CPUs the model reads about 18 prompt tokens a second, so the first answer took about nine minutes (it reads the engine's whole 9,800-token prompt and tool list). Later answers took about 7 seconds, because the model keeps that prompt and only reads what is new; the first answer after a restart or a new day reads it all again.

That install filled about 17 GB of the disk and took 13 minutes, plus 9 for the 3 GB model at 6 MB/s. About 6 GB of it was the voice engines with CUDA libraries the guest never used. Voice is now an optional tick on the setup card (1.7 GB, CPU builds only), so an install without it should fill about 11 GB (estimated from that run, not measured again).

Give the guest a network the host can reach over SSH. libvirt, GNOME Boxes and Hyper-V do by default. VirtualBox's default NAT does not: add a port forward (Settings, Network, Advanced, Port Forwarding: host port 2222 to guest port 22) and use `ssh -p 2222 you@127.0.0.1` wherever this page says `ssh you@the-guest`. QEMU's user network needs the same forward, written `hostfwd=tcp:127.0.0.1:2222-:22`.

Install the system packages once:

- The first line is what the installer stops on.
- The second covers what a minimal server image lacks: `unzip` for the ActivityWatch companion, Node for the gates and the engine's web UI, `tmux` for the cockpit's terminals.
- The third installs Rust, which the installer needs to build the engine's memory extension. It needs no administrator, and the installer stops in step 1 without it.

```sh
sudo apt install git python3 python3-dev pkg-config libcairo2-dev libgirepository1.0-dev
sudo apt install curl unzip nodejs npm tmux ffmpeg
curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh -s -- -y && . "$HOME/.cargo/env"
```

Then two settings a desktop box usually already has:

```sh
sudo loginctl enable-linger "$USER"
git config --global user.name "Your Name"
git config --global user.email you@example.org
```

Linger keeps your services running while nobody is logged in and starts them at boot. Without it they stop each time your SSH session ends. The git author lets the sync timer merge a checkout that diverged from the server. Without one it skips that repository. The installer warns about both.

## 2. Install Pronis

Follow [Your first Pronis box](../tutorials/first-box.md) from an SSH session in the guest, steps 1 to 6. The clone can live anywhere: the installer links `~/.local/share/pronis/root` to it, and every unit and the cockpit's launchers go through that link.

## 3. The avatar window stays off

The avatar window (`pronis-window.service`) needs a graphical session. On a guest without one it fails and restarts two seconds later, again and again: the friend's guest counted over 1,700 restarts. The installer masks it on a box with no desktop session installed, and says so ("no desktop session on this box"). On a guest installed before that change, mask it yourself. `--force` is needed because the installer has already linked the unit:

```sh
systemctl --user mask --force --now pronis-window.service
```

Nothing else depends on it. `pronis status` keeps a `window` row, which then reads `off` (turned off on this box) and does not count as a fault. If the guest later gets a desktop, undo with `systemctl --user unmask pronis-window.service`.

The engine also needs the `anneal-memory` companion, and `pronis-gateway.service` crash-loops without it. The installer installs it when it is missing, whatever the setup card says.

## 4. Reach the cockpit from the host

The cockpit listens only on the guest's loopback. From the host, forward its ports over SSH: `18704` serves the page and `18700` carries its live connection (a WebSocket). If you enabled Messages, also forward `18707` (the Matrix server) and `18708` and `18709` (the two Cinny clients).

```sh
ssh -N -o ServerAliveInterval=30 -o ExitOnForwardFailure=yes \
  -L 18704:127.0.0.1:18704 -L 18700:127.0.0.1:18700 \
  you@the-guest
```

Leave that running and open the cockpit on the host, with the token read from the guest:

```sh
xdg-open "http://127.0.0.1:18704/?token=$(ssh you@the-guest cat .config/pronis/tokens/cockpit)"
```

The page keeps the token after the first load and strips it from the address bar, so later visits need only `http://127.0.0.1:18704/`. The installer prints these two commands at its end when you run it over SSH.

### When the host runs Pronis too

A host with its own Pronis already uses ports 18704 and 18700, and the tunnel above stops with `bind [127.0.0.1]:18704: Address already in use`. Forward the guest's ports to two free ones instead, and tell the page where the guest's live connection is with `gw=`. Without it, the page connects to the host's own `127.0.0.1:18700` and shows the host's system, not the guest's:

```sh
ssh -N -o ServerAliveInterval=30 -o ExitOnForwardFailure=yes \
  -L 28704:127.0.0.1:18704 -L 28700:127.0.0.1:18700 \
  you@the-guest
xdg-open "http://127.0.0.1:28704/?gw=ws://127.0.0.1:28700&token=$(ssh you@the-guest cat .config/pronis/tokens/cockpit)"
```

The page reads `gw=` from its address on every load and does not store it. It strips only the token, so a bookmark of the address it shows keeps `gw=`. The token is kept per address, so the guest's page and the host's own never share one. The 19 November run used exactly this setup and chatted with the guest's model from the host's browser.

When the page stops updating while the guest's services are fine, the tunnel dropped: `ssh` exited, or the host slept. Start it again and reload. `autossh` (`autossh -M 0` with the same arguments) restarts it by itself.

A check from the host that tells the two apart: `curl -sI http://127.0.0.1:18704/` answers `200` while the tunnel is up (use your local port if you moved it), and `curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:18700/` answers `426` (the WebSocket port refusing plain HTTP, as it should).

A launcher that opens a page from inside the guest (the OpenJarvis web UI entry, for instance) has no browser to open in. Forward its port too (`8000` for the engine) and open the address on the host.

## 5. Give it a vault and a journal

The journal saves into a folder you name. With none, the Morning page says "The journal is off". Make a folder for it in the guest (an empty Obsidian vault is enough) and name it in `~/.config/pronis/surface.env`:

```sh
mkdir -p ~/vault/Journal
echo 'PRONIS_JOURNAL_DIR=/home/you/vault/Journal' >> ~/.config/pronis/surface.env
systemctl --user restart pronis-surface.service
```

## 6. Check what is really working

`machine/boot/haictl.py status` says which units are up; `machine/doctor/hai-doctor` asks each part and prints its answer. A green board means each service answers its probe, not that every feature works end to end. Some rows say how shallow they are (`agent launchers` notes "up only means each program starts"), optional companions do not turn the board red, and `install: done` does not mean every companion installed. Try the features you care about once (a chat, a Talk tab, a coding run) before trusting them.

The local model loads on its first request, so the first doctor run after a boot can time out on the model row. Run it again once a chat has answered.

On a guest with no desktop, the board is not all green even when everything you can use works. On the 8 December run the doctor's first red line was the vault. These rows are expected there:

- `avatar window` `off` in the doctor and `window` `off` in `haictl status` (masked in step 3), not a fault.
- `agent launchers` until Claude Code and omp are installed. The 19 November run counted it `impaired`; it now reads `missing`, an amber note in the cockpit rather than a red chip, and no longer counts as a fault.
- The vault absent until step 5, the doctor's only red line.
- `texting` absent: its repository is private, so a fresh box does not clone it.
- `hands` absent until it is turned on, and it needs a desktop.
- `activitywatch sync` `off` in `haictl status` (ActivityWatch is not installed on this box), since ActivityWatch has no desktop to watch.

The installer's warnings about xvfb, xdotool, openbox, pasta, Docker and Tailscale are optional parts: the window checks, the coding lane's sandbox, web search and sharing, in that order.

## 7. Use a friend's model or a cloud tier

The local model in the tutorial's step 4 is optional. The gateway starts without one and reaches a model when a chat is sent, so a guest can skip the 3 GB download and use one of the routes below instead.

A friend who shares their model over Tailscale does not show up by itself: discovery covers only your own tailnet's machines. Add theirs in the cockpit's **Sharing** panel (a short name and the address they give you), as [Sharing](../sharing.md) describes.

When a cloud chat fails, the error names the `llamacpp` engine even though the request went out through hai-context to the provider. The status code and the body after it are the provider's: a `429` or `504` is the provider's capacity, not a broken local model or a bad key.

If a coding tier names a model the proxy refuses, look for an `PRONIS_CLOUD_PASSTHROUGH` override on `pronis-context.service` (`systemctl --user cat pronis-context.service`). When set, it replaces the built-in allowlist rather than adding to it.

## 8. Keep the checkouts syncing

The sync timer (`pronis-git-sync.service`) skips a repository with uncommitted changes, so a fix made by hand in the guest stops that repository from updating. Commit it, offer it upstream, or drop it once upstream has the same fix.

When the server refuses this guest's pushes (a protected branch, a read-only token), turn pushing off for that checkout so the sync only pulls:

```sh
git -C ~/Documents/GitHub/pronis/senses config hai.push false
```

## Re-prove this guide from a blank image

`machine/scripts/vm-fresh-install.sh` boots a throwaway headless Ubuntu 24.04 guest under QEMU, follows steps 1 and 2 and the first-box tutorial literally, runs the status and doctor checks, and writes a log of every step's exit code and every place it had to step outside the guide. It checks the host first (QEMU, KVM access, 6 GB of free memory and swap, 25 GB of disk), caches the verified cloud image, and powers the guest off and deletes its overlay at the end. A full run takes about an hour, so start it when the host has the memory to spare.

```sh
machine/scripts/vm-fresh-install.sh --dry-run          # list the steps, boot nothing
machine/scripts/vm-fresh-install.sh --probe --model    # the full run, with a cockpit chat check
```

## Not covered

Nobody has yet passed a GPU through to the guest, run voice in a VM, or run hai-hands against a guest desktop.

Plain chat cannot run `shell_exec`. Chat asks for approval only on a fixed list of tools (`ALWAYS_ASK` in the engine's approval policy), and `shell_exec` is not on it, so it is refused rather than shown as an approval card. The coding lane and Talk tabs are the routes for commands.

## Technical details

**Intro.** Two runs walked this route: a collaborator's, from 29 October to 18 November 2026, in an Ubuntu 24.04 guest on a Fedora host; and one on 19 November 2026 that followed this page literally from a fresh cloud image, in a QEMU guest on a Linux laptop that runs Pronis itself. The problems both hit are folded into the page.

**On a Mac.** That Pronis has no native macOS version is D.146.
