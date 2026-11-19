# Collaborating on HAI OS

Draft. The owner writes this page; until then it holds the one settled entry below and an outline of what it could cover, suggested by Claude.

## Current state: platforms

- **Linux is the only platform the full system runs on.** The installer, the systemd units, the cockpit window, the coding lane's sandbox and the desktop sidecars all assume it.
- **On a Mac, run the VM guide:** no native port (D.146); an Apple-silicon Mac runs an arm64 Linux guest, and [On a Mac](docs/how-to/run-hai-os-in-a-vm.md#on-a-mac) lists what differs.
- **On Windows, only the guest app runs:** it borrows the owner's model over the tailnet. A native Windows port of the full system was inventoried on 2026-11-15 and not started: no one has asked for it, there is no Windows machine to verify on, and it was estimated at two to four months. **Windows users who want to run or contribute to the full system should use WSL2**, which runs the Linux stack unchanged with the cockpit in the Windows browser; the steps are in [On Windows, use WSL2](docs/windows.md#on-windows-use-wsl2). Detail: [`docs/windows.md`](docs/windows.md); decision: D.137 in [`DECISIONS.md`](DECISIONS.md).

## What this page could cover (suggested by Claude)

The central idea could be that HAI OS is built to work for everyone who runs it, not for one person's box. Each item below points at where the rule already lives today, so this page would gather them rather than copy them.

1. **Build for everyone, hardcode nothing.** A choice someone else could make differently is a setting with a safe default, never a constant. Nothing personal goes in a tracked file: no hostname, username, home path, key or real name; a list of people or their ids is a person's own config, and the code holds only the mechanism. Today in [`machine/alignment/ENGINEERING.md`](machine/alignment/ENGINEERING.md) (Build).
2. **Every box gets a change by itself.** Anything a change needs on another box (a config key, a migration, a system package) ships as setup in the same change, idempotent in `machine/install/install.sh`, and a box that missed it heals on the next sync or install rerun. A new config key goes in the `keys()` table of `machine/install/engine_config.py`, so the cockpit's setup card offers it. Today in the "Other boxes" section of [`CLAUDE.md`](CLAUDE.md).
3. **Anything that acts on its own ships off.** Powering off, sending, deleting or spending is off by default on every box; one person's choice goes in their own config.
4. **Features are not judged by one person's accounts or hardware.** A feature for a device or subscription the owner lacks is kept and documented for whoever has it.
5. **Platforms.** What runs where, as in the section above, and what a new platform would cost.
6. **How to contribute.** Getting a box up ([`docs/tutorials/first-box.md`](docs/tutorials/first-box.md)), where each kind of knowledge goes ([`WHERE.md`](WHERE.md)), the gate every repo runs (`./.conductor-check`), and reading [`DECISIONS.md`](DECISIONS.md) before changing behaviour.
7. **Who decides what.** Which calls belong to the person at their own machine, and which to the project.
