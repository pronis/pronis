# machine/install — one command from a fresh account to a HAI OS box

```sh
machine/install/install.sh --dry-run   # print every action, execute none
machine/install/install.sh             # do it
```

No sudo, nothing outside `$HOME`. Six steps, in this order:

1. **tools** — `git`, `python3`, `uv`; a missing `uv` is installed user-locally
   from astral.sh (the official standalone installer, `~/.local/bin`).
2. **repositories** — clone or update EvolveJarvis (branch `evolve`) and the
   seven `hai-*` sidecars into the composition root, `~/Documents/GitHub/hai-os`
   (`HAI_REPOS` moves that root, `HAI_GIT_BASE` the origin). A checkout with no `origin` is a Syncthing
   copy — reported and left alone, never re-cloned over.
3. **dependencies** — `uv sync --locked --python 3.12` in each: the committed
   `uv.lock` decides every version, and 3.12 is inside every repo's
   `requires-python` (`HAI_PYTHON` overrides).
4. **token** — `~/.config/hai/token`, 64 hex bytes, mode `0600`, minted once
   under `umask 077` and never rotated by a re-run. Every sidecar reads that
   path by default; `hai-gateway.service` exports it as `LLAMACPP_API_KEY` so
   the engine can authenticate against the proxy it is pointed at.
5. **units + engine config** — `machine/boot/install.sh` (D4's eleven units,
   symlinked, `daemon-reload`), then OpenJarvis's own config file with the
   `[engine.llamacpp] host` of hai-context (`:18701`), from B6's example. An
   existing config that already names the proxy is left unchanged; one that
   does not is **never overwritten** — the two lines to add are printed instead.
### The model backend is a seventh step you run yourself

`install.sh` stops at a box that boots. It does not put a model on it, and
`hai-llama-server.service` starts only if a `llama-server` binary exists at the
path its `ConditionPathExists` names — so on a fresh box that unit skips
*silently*, and every other part comes up green with nothing behind the proxy.

```sh
machine/install/model-backend.sh --dry-run   # print the sizes, download nothing
machine/install/model-backend.sh             # ~656 MB
```

It installs llama.cpp's pinned upstream prebuilt CPU build (16.0 MB) and the
plumbing GGUF `RULES.md` names (609.8 MB), reading both destination paths out of
the unit rather than repeating them. Not folded into `install.sh` on purpose:
the local model is a decision (`RULES.md` — Nemotron 3 Nano is the real default,
this GGUF is the ≤2 GB model the R10 benchmark tests against), and an installer
that quietly spends 656 MB of a tethered connection is wrong even when the bytes
are right. `--dry-run` prints the exact size before anything is spent, and a
transfer that comes up short of the length the server stated fails loudly rather
than leaving a truncated model to be served.

Prebuilt rather than built from source because `cmake` is not on every box and
installing it needs an admin, and because the release ships per-microarch ggml
backends it dispatches between at runtime — the gap to a `-DGGML_NATIVE=ON`
build is small. `HAI_LLAMA_BUILD` moves builds; `HAI_MODEL_URL` moves models.

6. **hai-doctor** — D5, run last, output printed verbatim. Red lines on a first
   install are expected: nothing is started yet, and starting it
   (`systemctl --user enable --now hai.target`) is the owner's call, not the
   installer's. The doctor's exit code is reported, never inherited.

## The surface, deliberately

One command, one secret file, one status page. `--dry-run` and `--help` are the
only flags; everything else is an environment override a normal install never
touches.

## What is tested, and how

`test_install.py` drives the script against a fake `$HOME` and fake checkouts,
with `uv` and `systemctl` stubbed on `PATH` — the two commands that would
otherwise reach the network or the owner's live session bus. Everything else is
real: the token mint, `machine/boot/install.sh`, the engine config, `hai-doctor`.

- the dry run prints every action and leaves the fake home **empty**
- a real run mints `0600`, installs all eleven units, writes the engine config,
  and never echoes the secret it just minted
- a second run says `unchanged` for the token and the config, and the token
  bytes are identical
- an existing engine config is not overwritten
- a checkout with no `pyproject.toml` stops the sync instead of resolving fresh

A real run against the **owner's** `$HOME` cannot happen from a task sandbox
(writes are confined to this repo), so the fake-home run below is the real-run
transcript: same script, same steps, only `uv` and `systemctl` faked.

## Transcript — dry run, this box, 2026-09-04

```
hai-install: DRY RUN — nothing below is executed
hai-install: checkouts in ~/Documents/GitHub, python 3.12, config in ~/.config/hai

== 1/6  tools
   git      git version 2.43.0
   python3  Python 3.12.3
   uv       uv 0.12.7 (x86_64-unknown-linux-gnu) at ~/.local/bin/uv

== 2/6  repositories
   EvolveJarvis has no origin remote (Syncthing checkout) — left as is
   … (the seven sidecars, same line)

== 3/6  dependencies (uv sync --locked, python 3.12)
   --locked: the committed uv.lock decides every version, never the resolver
   would: cd ~/Documents/GitHub/hai-os/EvolveJarvis && ~/.local/bin/uv sync --locked --python 3.12
   … (one per repo)

== 4/6  shared local token
   would: mkdir -p ~/.config/hai
   would: umask 077 && python3 -c 'import secrets,sys;sys.stdout.write(secrets.token_hex(32))' > ~/.config/hai/token
   would: chmod 600 ~/.config/hai/token

== 5/6  systemd --user units + engine config
   would: sh ~/Documents/GitHub/hai-os/machine/boot/install.sh
   ~/.openjarvis/config.toml exists and does not name the proxy — not overwritten.
   Add this to it by hand, then re-run:
       [engine.llamacpp]
       host = "http://127.0.0.1:18701"

== 6/6  hai-doctor
   would: ~/Documents/GitHub/hai-os/machine/doctor/hai-doctor

hai-install: dry run complete — nothing was written
```

Two facts that transcript records about this box: the checkouts are Syncthing
copies with no remote, and `~/.openjarvis/config.toml` already exists pointing
somewhere other than the proxy — so the last wiring step there is the owner's
two-line edit, not a file this installer may replace.

## Transcript — real run, fake box, 2026-09-04 (`rc=0`)

```
== 4/6  shared local token
   + mkdir -p /tmp/.../home/.config/hai
   + umask 077 && python3 -c '…' > /tmp/.../home/.config/hai/token
   + chmod 600 /tmp/.../home/.config/hai/token

== 5/6  systemd --user units + engine config
   + sh …/machine/boot/install.sh
installed 11 units into /tmp/.../home/.config/systemd/user
   + cat > /tmp/.../home/.openjarvis/config.toml <<'TOML'
[engine.llamacpp]
host = "http://127.0.0.1:18701"
TOML

== 6/6  hai-doctor
openjarvis server   absent   — GET http://127.0.0.1:8000/health -> URLError: <urlopen error [Errno 111] Connection refused>
…
shared local token  up       — /tmp/.../home/.config/hai/token: 64 bytes, mode 0600
…
first red line: openjarvis server  absent — …
   (doctor found red lines — expected until the target is started)

hai-install: done
```

Second run, same box (`rc=0`):

```
   /tmp/.../home/.config/hai/token exists and is non-empty — unchanged
   /tmp/.../home/.openjarvis/config.toml already points the engine at http://127.0.0.1:18701 — unchanged
```
