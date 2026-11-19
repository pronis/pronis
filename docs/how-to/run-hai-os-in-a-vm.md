# Run HAI OS in a virtual machine and use it from a browser

This guide runs the whole composition inside a Linux virtual machine with no desktop, and uses the cockpit from a browser on the host machine. Any host that runs a Linux VM works: KVM or GNOME Boxes on Linux, UTM or Parallels on a Mac, Hyper-V or VirtualBox on Windows. On Windows, [WSL2](../windows.md#on-windows-use-wsl2) is the lighter variant of the same idea and needs no SSH tunnel; set it up from that page, then steps 5 to 8 below apply to it as written.

The route was first walked by a collaborator between 29 October and 18 November 2026, in an Ubuntu 24.04 guest on a Fedora host. The problems they hit are folded in below; the ones fixed since are named as fixed. A Mac is a host like the others; [On a Mac](#on-a-mac) says what differs.

## On a Mac

HAI OS has no native macOS version (D.146); a Mac runs the Linux guest below and uses the cockpit in its own browser. Read this section first, then follow steps 1 to 8 with the changes it names.

- **Pick the guest's architecture by the Mac's chip.** An Apple-silicon Mac (M1 and later) runs an arm64 guest: download the arm64 Ubuntu Server 24.04 image, and in UTM choose **Virtualize**, never **Emulate**, which runs an x86 guest in software and is far too slow for a model. An Intel Mac runs the x86_64 image as any other host does. UTM, Parallels and Lima all work; UTM is free.
- **The installer handles arm64.** On an aarch64 guest the model step downloads llama.cpp's arm64 build (CPU only) instead of the x86_64 one. The optional companions Syncthing, ActivityWatch, omp and Claude Code are pinned only for x86_64, so there the installer prints "no pinned aarch64 build" and leaves them out: install them by hand if you want them. The chat bridges ship both architectures.
- **The guest has no GPU.** A Linux guest on a Mac cannot use the Mac's GPU, so the local model runs on the CPU and answers slowly; step 7 (a friend's model or a cloud tier) is the way round it. Serving the guest from a llama-server running on the Mac's own GPU has never been tried here.
- **Size the guest against the Mac.** Give it at most half the Mac's memory: 16 GB for the guest is a lot on a 16 GB Mac. A smaller guest needs a smaller model.
- **Keep the checkout on the guest's own disk**, not in a folder shared from macOS: the installer's token files rely on Linux permissions, as with `/mnt/c/` under WSL2.
- **Open the cockpit with `open`** in step 4, where the Linux commands say `xdg-open`:

  ```sh
  open "http://127.0.0.1:18704/?token=$(ssh you@the-guest cat .config/hai/tokens/cockpit)"
  ```

- **A sleeping Mac pauses the guest.** Its services stop, the tunnel drops and nothing runs overnight. On mains power, `caffeinate -s` in a Terminal tab keeps the Mac awake while it runs; after a sleep, restart the tunnel and reload the page.
- **What a Mac cannot reach:** the vault in step 5 lives in the guest. Seeing it in Obsidian on the Mac is not covered (the Syncthing companion is not installed on arm64).

Nobody has yet run this on an Apple-silicon Mac. The arm64 model download is checked by a stubbed script test, and the rest of this section comes from how the tools work, not from a walk-through. Report the first install's differences here.

## What you get and what you lose

Everything headless runs as on a desktop box: the engine, the context proxy, the cockpit, background jobs, the git sync, the coding lane and its sandbox. What needs a Linux desktop does not: the avatar window, hai-hands (it drives the guest's desktop, and there is none), notification capture and desktop idle detection.

A VM rarely gets the host's GPU, so the local model runs on the CPU and answers slowly. A friend's shared model or a cloud tier through hai-context is the usual way round it (see step 7).

## 1. Create the guest

Ubuntu Server 24.04 or later. As a suggestion rather than a measured floor: 4 virtual CPUs, 16 GB of memory (the default 4B model takes about 3 GB on disk and more in memory, beside the services) and 60 GB of disk. Give it a network the host can reach over SSH.

Install the system packages once. The first line is what the installer stops on; the second covers what a minimal server image lacks and the friend's run tripped over (`unzip` for the ActivityWatch companion, Node for the gates and the engine's web UI, `tmux` for the cockpit's terminals):

```sh
sudo apt install git python3 python3-dev pkg-config libcairo2-dev libgirepository1.0-dev
sudo apt install curl unzip nodejs npm tmux ffmpeg
```

Then two settings a desktop box usually already has:

```sh
sudo loginctl enable-linger "$USER"
git config --global user.name "Your Name"
git config --global user.email you@example.org
```

Linger keeps your services running while nobody is logged in and starts them at boot; without it they stop each time your SSH session ends. The git author lets the sync timer merge a checkout that diverged from the server; without one it skips that repository. The installer warns about both.

## 2. Install HAI OS

Follow [Your first HAI OS box](../tutorials/first-box.md) from an SSH session in the guest, steps 1 to 6. The clone can live anywhere: the installer links `~/.local/share/hai/root` to it, and every unit and the cockpit's launchers go through that link.

## 3. Stop the avatar window

The avatar window (`hai-window.service`) needs a graphical session. On a guest without one it fails, restarts two seconds later, and keeps doing so: the friend's guest counted over 1,700 restarts. Mask it, so `hai.target` no longer pulls it up:

```sh
systemctl --user mask --now hai-window.service
```

Nothing else depends on it. `haictl status` keeps a `window` row, which then reads inactive. Undo with `systemctl --user unmask hai-window.service` if the guest later gets a desktop.

## 4. Reach the cockpit from the host

The cockpit listens only on the guest's loopback. From the host, forward its ports over SSH: `18704` serves the page and `18700` carries its live connection (a WebSocket). If you enabled Messages, also forward `18707` (the Matrix server) and `18708`/`18709` (the two Cinny clients).

```sh
ssh -N -o ServerAliveInterval=30 -o ExitOnForwardFailure=yes \
  -L 18704:127.0.0.1:18704 -L 18700:127.0.0.1:18700 \
  you@the-guest
```

Leave that running, and open the cockpit on the host with the token read from the guest:

```sh
xdg-open "http://127.0.0.1:18704/?token=$(ssh you@the-guest cat .config/hai/tokens/cockpit)"
```

The page keeps the token after the first load and strips it from the address bar, so later visits need only `http://127.0.0.1:18704/`.

When the page stops updating while the guest's services are fine, the tunnel dropped: `ssh` exited, or the host slept. Start it again and reload. `autossh` (`autossh -M 0` with the same arguments) restarts it by itself. A check from the host that tells the two apart: `curl -sI http://127.0.0.1:18704/` answers `200` while the tunnel is up, and `curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:18700/` answers `426` (the WebSocket port refusing plain HTTP, as it should).

A launcher that opens a page from inside the guest (the OpenJarvis web UI entry, for instance) has no browser to open in. Forward its port too (`8000` for the engine) and open the address on the host.

## 5. Give it a vault and a journal

The journal saves into a folder you name; with none, the Morning page says "The journal is off". Make a folder for it in the guest (an empty Obsidian vault is enough) and name it in `~/.config/hai/surface.env`:

```sh
mkdir -p ~/vault/Journal
echo 'HAI_JOURNAL_DIR=/home/you/vault/Journal' >> ~/.config/hai/surface.env
systemctl --user restart hai-surface.service
```

## 6. Check what is really working

`machine/boot/haictl.py status` says which units are up; `machine/doctor/hai-doctor` asks each part and prints its answer. Read them as what they are: a green board means each service answers its probe, not that every feature works end to end. Some rows say how shallow they are (`agent launchers` notes "up only means each program starts"), optional companions do not turn the board red, and `hai-install: done` does not mean every companion installed. Try the features you care about once (a chat, a Talk tab, a coding run) before trusting them.

The local model loads on its first request, so the first doctor run after a boot can time out on the model row. Run it again once a chat has answered.

## 7. Use a friend's model or a cloud tier

A friend who shares their model over Tailscale does not show up by itself: discovery covers only your own tailnet's machines. Add theirs in the cockpit's **Sharing** panel (a short name and the address they give you), as [Sharing](../sharing.md) describes.

When a cloud chat fails, the error names the `llamacpp` engine even though the request went out through hai-context to the provider. The status code and the body after it are the provider's: a `429` or `504` there is the provider's capacity, not a broken local model or a bad key.

If a coding tier names a model the proxy refuses, look for an `HAI_CLOUD_PASSTHROUGH` override on `hai-context.service` (`systemctl --user cat hai-context.service`): when set, it replaces the built-in allowlist rather than adding to it.

## 8. Keep the checkouts syncing

The sync timer (`hai-git-sync.service`) skips a repository with uncommitted changes, so a fix made by hand in the guest stops that repository from updating. Commit it, offer it upstream, or drop it once upstream has the same fix. When the server refuses this guest's pushes (a protected branch, a read-only token), turn pushing off for that checkout so the sync only pulls:

```sh
git -C ~/Documents/GitHub/hai-os/hai-senses config hai.push false
```

## Not covered

Nobody has yet passed a GPU through to the guest, run voice in a VM, or run hai-hands against a guest desktop. Plain chat cannot run `shell_exec`: chat asks for approval only on a fixed list of tools (`ALWAYS_ASK` in the engine's approval policy), and `shell_exec` is not on it, so it is refused rather than shown as an approval card. The coding lane and Talk tabs are the routes for commands.
