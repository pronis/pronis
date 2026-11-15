# HAI OS and Windows

HAI OS runs on Linux. On Windows, only the guest app runs: a person borrows the owner's model over the tailnet, and the full system (cockpit, background operator, sidecars, coding lane) stays on the owner's Linux box. This page records what a native Windows port would take, as inventoried on 2026-11-15, and why it was not started. The decision is D.137 in `DECISIONS.md`.

## What runs on Windows today

- **The guest app.** `EvolveJarvis/scripts/windows/build-installer.sh` cross-builds an NSIS installer on Linux (`cargo-xwin`, target `x86_64-pc-windows-msvc`). It carries the engine as a `git archive`, the Rust wheel and a pinned `uv.exe`, so the laptop needs no git, Rust or repository access. `scripts/windows/setup-guest.ps1` installs Tailscale and uv and runs the installer silently. The app keeps its engine child in a Windows Job Object (kill on close), so an update cannot leave an old engine holding the port. The installer is unsigned, and no CI job builds it.
- **The engine.** EvolveJarvis inherits upstream OpenJarvis's phase-1 native Windows support (upstream RFC #298; `docs/getting-started/windows-native.md`): guarded `fcntl`, Windows process flags, a scheduled-task service in `deploy/windows/`. Upstream itself calls WSL2 the smoother Windows path.
- **Inference** stays on the owner's machine, through the door, so a guest laptop needs no model or GPU.

The guest guide (`docs/guest-guide.html`) is the reader-facing page for this.

## What a native port would need

No code in hai-os or its sidecars checks for Windows (no `sys.platform` or `os.name` branch anywhere). The items below come from a read-only inventory of `machine/`, `background/`, `memory/`, `scripts/`, every `hai-*` sidecar and EvolveJarvis, with representative lines spot-checked. Sizes are rough estimates, not a design.

| Area | What is Linux-only | Windows route | Size |
| --- | --- | --- | --- |
| Import blockers | Top-level `import fcntl` in six hai-surface modules (e.g. `statefile.py:12`), hai-context `memory/memoryfield.py:27`, nine files under `machine/` and `background/`; `loop.add_signal_handler`, `os.killpg`, `start_new_session` | `msvcrt.locking`, `CREATE_NEW_PROCESS_GROUP` plus Job Objects | days |
| `/proc`, `/sys`, cgroups | GPU holders (`hai-context guests.py`), unit busy checks (`machine/sync/git_sync.py`), `/proc/net/tcp` peer lookup | psutil for most; cgroup membership has no equivalent | days |
| hai-senses | `config.py:117` rejects any token whose mode allows group or other access, which every file does on Windows; the vitals adapter reads sysfs | check the ACL instead; psutil and WMI | small |
| hai-voice | Audio through `parec` and `pacat` (`devices.py`) | sounddevice (WASAPI) | small |
| hai-context, hai-research, hai-texting corpus | Mostly plain HTTP and Python | as is, after the import fixes; tuwunel (Matrix) has no Windows build, so WSL or Docker | small |
| Installer | 2,158 lines of POSIX shell in 18 scripts (`machine/install/install.sh` is 826), apt and pacman hints, chmod-protected token files, symlinked units | PowerShell or Python installer, winget, ACLs | weeks |
| Supervision | 32 systemd units under `hai.target`, three socket-activated proxies that load a model on demand and unload it when idle, timers, `haictl` and `git_sync` reading systemctl and cgroup state | a supervisor of our own, or NSSM or WinSW plus custom ordering, health checks and idle unload | weeks |
| Cockpit window and terminals | GTK3 and WebKit2 window (`hai-surface/window/hai_window.py`), KWin and Hyprland placement, terminals as tmux over a pty (`terminals/serve.py`) | WebView2 (pywebview or Tauri), Win32 placement, ConPTY through pywinpty, losing terminals that survive a restart | weeks |
| hai-hands | Every backend: xdotool, uinput, KWin scripting, spectacle, AT-SPI | a new backend on SendInput, UI Automation and screenshots; the blocklist keyed on executable names | weeks |
| Notification capture | D-Bus (`hai-surface dbus_notify.py`, `hai-senses adapters/dbus_notify.py`) | UserNotificationListener needs packaged app identity: effectively lost | lost |
| Coding-lane sandbox | bwrap and pasta (`machine/bench/sandbox.py`): namespaces, a tmpfs home, a loopback fence and an egress allowlist; `background/coder.py` and `scout.py` refuse to run without it | no unprivileged Windows equivalent; the lane would run under WSL2 or be switched off | hardest |
| Power and idle | UPower battery gate, logind resume watch, the wakealarm udev rule, Wayland idle protocol | `GetSystemPowerStatus`, `WM_POWERBROADCAST`, Task Scheduler wake, `GetLastInputInfo` | days |

Already portable: the engine's HTTP server and stores, `machine/install/engine_config.py`, the cockpit's HTML and JS, the policy and trust logic, the SQLite stores, llama-server (upstream ships Windows Vulkan and CUDA builds), Syncthing, Tailscale and ActivityWatch.

The estimate for the whole port is two to four months, then a second test matrix for every change after it.

## Why it was not started

- **No one has asked.** Windows users so far are guests, and the guest app serves them. The boxes running the full system run Linux.
- **It cannot be verified here.** There is no Windows machine in the loop, so each Windows fix would stay unproven until someone ran it on a guest's laptop.
- **It costs on every change.** Each feature would be built and checked twice, and the coding lane would lose its sandbox or need WSL2 anyway.

## If someone wants the full system on Windows

The route proposed (by Claude, not yet tried) is WSL2 with systemd enabled: the Linux stack runs inside it unchanged, and the cockpit opens in the Windows browser, since `machine/boot/cockpit_server.py` is a plain HTTP server. What touches the Windows desktop would be lost or reduced: hai-hands, notification capture, desktop idle, the native cockpit window and avatar. The work would be mostly a setup script and its documentation, estimated at two to three weeks. It waits for a named person who wants it.

## Not checked

Whether every voice engine (sherpa-onnx, Kokoro, Whisper) ships a Windows wheel; whether upstream's Windows CI job passes; any build or test on Windows. The inventory was search-based, so a dependency built from a dynamic string could be missing.
