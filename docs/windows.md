# Pronis and Windows

Pronis runs on Linux. A Windows user who wants the full system runs it inside WSL2: see [On Windows, use WSL2](#on-windows-use-wsl2) below.

Natively on Windows, only the app runs: the assistant and its chat, answered by a friend's Pronis over the tailnet, by a model on the laptop through Ollama (installed first), or by the person's own API key. The full system (cockpit, background operator, sidecars, coding lane) stays on a Linux box. This page also records what a native Windows port would take (see Technical details below), and why it was not started.

## What runs on Windows today

- **The app.** An installer built on Linux carries the engine, so the laptop needs no git, Rust or repository access. The public installer is on the [releases page](https://github.com/pronis/pronis/releases/latest), built by this repository's `app-release.yml` in GitHub Actions on a release tag, and asks at first run which model to use. An owner can still build one with their door compiled in (`scripts/release-guest.sh`), which a setup script installs together with Tailscale and uv. The app keeps its engine child in a Windows Job Object (kill on close), so an update cannot leave an old engine holding the port. The installer is not Authenticode-signed, so Windows SmartScreen warns before the first run.
- **The engine.** EvolveJarvis inherits upstream OpenJarvis's phase-1 native Windows support: guarded `fcntl`, Windows process flags, a scheduled-task service. Upstream itself calls WSL2 the smoother Windows path.
- **Inference** happens where the person chose at first run: on a friend's box through the door (no model or GPU on the laptop), in Ollama on the laptop (installed first), or at an API.

The guest guide (`docs/guest-guide.html`) is the page for guests.

## On Windows, use WSL2

If you are on Windows and want to run or contribute to the full system, use WSL2 (Windows Subsystem for Linux): a real Linux kernel in a light virtual machine, built into Windows 10 (version 2004, build 19041, or later) and Windows 11. Inside it, Pronis installs and runs as on any Ubuntu box, and the cockpit opens in your Windows browser, since the cockpit is a plain HTTP server on localhost. This route has not yet been tried end to end on a Windows machine; report what breaks. The other route is a full Linux VM (Hyper-V, VirtualBox) with the cockpit reached over an SSH tunnel; it has been run end to end: [Run Pronis in a virtual machine](how-to/run-in-a-vm.md). Its steps for the journal, a friend's model and the sync apply inside WSL2 too.

What touches the Windows desktop is lost or reduced: hands (it drives the Linux desktop, not Windows), notification capture, desktop idle detection, the native cockpit window and the avatar. Everything headless (engine, context, the door, background jobs, git sync, the coding lane's sandbox) runs as on Linux.

### 1. Install WSL2 and Ubuntu

Open PowerShell as administrator (right-click, **Run as administrator**) and run:

```powershell
wsl --install -d Ubuntu-24.04
```

Restart Windows when it asks. On first launch, Ubuntu asks for a Linux username and password; they are separate from your Windows account. Check that the distribution runs as WSL version 2:

```powershell
wsl --list --verbose
```

### 2. Turn on systemd

Pronis runs its services as systemd user units, so WSL must boot with systemd. Inside Ubuntu, check `/etc/wsl.conf` and make sure it contains:

```ini
[boot]
systemd=true
```

Then restart WSL from PowerShell with `wsl --shutdown`, open Ubuntu again, and confirm with `systemctl --user status`, which should answer instead of printing "System has not been booted with systemd".

### 3. Keep it running

By default, WSL stops a distribution about 15 seconds after its last terminal closes, which would stop every Pronis service with it. To keep it up while Windows is on, create `%UserProfile%\.wslconfig` (for example `C:\Users\you\.wslconfig`) with:

```ini
[general]
instanceIdleTimeout=-1
```

and run `wsl --shutdown` once for it to take effect. The same settings are also available in the **WSL Settings** app from the Start menu.

### 4. Install Pronis inside Ubuntu

Follow [Your first Pronis box](tutorials/first-box.md) from an Ubuntu terminal, with two differences:

- **Clone into the Linux home** (for example `~/Documents/GitHub/pronis`), never under `/mnt/c/`. Windows drives are mounted over a slow bridge without Linux permissions, and the installer's chmod-protected token files would not hold.
- **Install the packages a fresh Ubuntu lacks** first: the two `apt install` lines, linger and the git author in [step 1 of the VM guide](how-to/run-in-a-vm.md#1-create-the-guest). Linger keeps the user services running when the last Ubuntu terminal closes; `instanceIdleTimeout` above keeps the distribution itself up.
- **Install Tailscale inside Ubuntu** (its Linux install script), not only on Windows, if the repositories or the door are reached over a tailnet. The Windows Git Credential Manager note in the tutorial does not apply inside WSL; `credential.helper store` works as written.

### 5. Open the cockpit

The tutorial's `xdg-open` step has no Linux desktop to open into. Print the address instead and paste it into your Windows browser; WSL forwards `127.0.0.1` ports to Windows by default:

```sh
echo "http://127.0.0.1:18704/?token=$(cat ~/.config/pronis/tokens/cockpit)"
```

### Models and the GPU

WSL2 passes an NVIDIA GPU through for CUDA once the normal Windows NVIDIA driver is installed; do not install a Linux NVIDIA driver inside WSL. Vulkan inside WSL goes through a translation layer and is much slower, so on a machine without an NVIDIA card, expect CPU speeds or point the box at another machine's model.

## Why it was not started

- **No one has asked.** Windows users so far are guests, and the guest app serves them. The boxes running the full system run Linux.
- **It cannot be verified here.** There is no Windows machine in the loop, so each Windows fix would stay unproven until someone ran it on a guest's laptop.
- **It costs on every change.** Each feature would be built and checked twice, and the coding lane would lose its sandbox or need WSL2 anyway.

## Not checked

Whether every voice engine (sherpa-onnx, Kokoro, Whisper) ships a Windows wheel; whether upstream's Windows CI job passes; any build or test on Windows. The inventory was search-based, so a dependency built from a dynamic string could be missing.

## Technical details

**What this page covers.** The native-port inventory was made on 2026-11-15, and the decision is D.137 in `DECISIONS.md`.

**What runs on Windows today.** `engine/scripts/windows/build-installer.sh` cross-builds an NSIS installer on Linux (`cargo-xwin`, target `x86_64-pc-windows-msvc`). It carries the engine as a `git archive`, the Rust wheel and a pinned `uv.exe`. `scripts/windows/setup-guest.ps1` installs Tailscale and uv. The engine inherits upstream OpenJarvis's phase-1 native Windows support (upstream RFC #298; `docs/getting-started/windows-native.md`), with its scheduled-task service in `deploy/windows/`.

**On Windows, use WSL2.** The cockpit is served by `machine/boot/cockpit_server.py`.

### What a native port would need

No code in pronis or its sidecars checks for Windows (no `sys.platform` or `os.name` branch anywhere). The items below come from a read-only inventory of `machine/`, `background/`, `memory/`, `scripts/`, every sidecar and EvolveJarvis, with representative lines spot-checked. Sizes are rough estimates, not a design.

| Area | What is Linux-only | Windows route | Size |
| --- | --- | --- | --- |
| Import blockers | Top-level `import fcntl` in six surface modules (e.g. `statefile.py:12`), context `memory/memoryfield.py:27`, nine files under `machine/` and `background/`; `loop.add_signal_handler`, `os.killpg`, `start_new_session` | `msvcrt.locking`, `CREATE_NEW_PROCESS_GROUP` plus Job Objects | days |
| `/proc`, `/sys`, cgroups | GPU holders (`context guests.py`), unit busy checks (`machine/sync/git_sync.py`), `/proc/net/tcp` peer lookup | psutil for most; cgroup membership has no equivalent | days |
| senses | `config.py:117` rejects any token whose mode allows group or other access, which every file does on Windows; the vitals adapter reads sysfs | check the ACL instead; psutil and WMI | small |
| voice | Audio through `parec` and `pacat` (`devices.py`) | sounddevice (WASAPI) | small |
| context, research, texting corpus | Mostly plain HTTP and Python | as is, after the import fixes; tuwunel (Matrix) has no Windows build, so WSL or Docker | small |
| Installer | 2,158 lines of POSIX shell in 18 scripts (`machine/install/install.sh` is 826), apt and pacman hints, chmod-protected token files, symlinked units | PowerShell or Python installer, winget, ACLs | weeks |
| Supervision | 32 systemd units under `pronis.target`, three socket-activated proxies that load a model on demand and unload it when idle, timers, `pronis` (the control command) and `git_sync` reading systemctl and cgroup state | a supervisor of our own, or NSSM or WinSW plus custom ordering, health checks and idle unload | weeks |
| Cockpit window and terminals | GTK3 and WebKit2 window (`surface/window/window.py`), KWin and Hyprland placement, terminals as tmux over a pty (`terminals/serve.py`) | WebView2 (pywebview or Tauri), Win32 placement, ConPTY through pywinpty, losing terminals that survive a restart | weeks |
| hands | Every backend: xdotool, uinput, KWin scripting, spectacle, AT-SPI | a new backend on SendInput, UI Automation and screenshots; the blocklist keyed on executable names | weeks |
| Notification capture | D-Bus (`surface dbus_notify.py`, `senses-sources adapters/dbus_notify.py`) | UserNotificationListener needs packaged app identity: effectively lost | lost |
| Coding-lane sandbox | bwrap and pasta (`machine/bench/sandbox.py`): namespaces, a tmpfs home, a loopback fence and an egress allowlist; `background/coder.py` and `scout.py` refuse to run without it | no unprivileged Windows equivalent; the lane would run under WSL2 or be switched off | hardest |
| Power and idle | UPower battery gate, logind resume watch, the wakealarm udev rule, Wayland idle protocol | `GetSystemPowerStatus`, `WM_POWERBROADCAST`, Task Scheduler wake, `GetLastInputInfo` | days |

Already portable: the engine's HTTP server and stores, `machine/install/engine_config.py`, the cockpit's HTML and JS, the policy and trust logic, the SQLite stores, llama-server (upstream ships Windows Vulkan and CUDA builds), Syncthing, Tailscale and ActivityWatch.

The estimate for the whole port is two to four months, then a second test matrix for every change after it.
