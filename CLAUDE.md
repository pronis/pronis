# hai-os

- Composition root of HAI OS; read `RULES.md` before any task — it names repos, ports, gates and hard stops.
- Python lives under `machine/`, `background/`, `memory/`; run with EvolveJarvis's venv (`~/Documents/GitHub/hai-os/EvolveJarvis/.venv/bin/python`), stdlib + openjarvis + pytest only.
- The v0.3 prototype in `~/Documents/GitHub/nexus` is read-only source material; never extend its `start.sh`, `core/` or `channels/`.
- Never read a prose bullet of `RULES.md`/`SYSTEM.md` one physical line at a time — they wrap, and the parse silently returns part of the list (`rules_ports` did for a week, `83d1b52`).
- A check over a parsed table or bullet asserts its population is non-empty before asserting anything about the contents; a subset or `all()` over nothing passes.
- Desktop-facing code detects the compositor, never the distro: `HYPRLAND_INSTANCE_SIGNATURE` for the Hyprland/Omarchy path, `/usr/share/omarchy` only for Omarchy-specific policy (`hai-surface/window/hypr.py`).
- Hyprland 0.56+ takes commands as Lua over `hyprctl repl` (which prints the return value; `eval` prints `ok`); `hyprctl keyword windowrule` is rejected outright there.
- Rules go through `hl.window_rule{...}`, never `set_prop`, which accepts any `prop` name and silently does nothing; a rule carrying one unrecognised field is dropped whole, so set one field per rule.
- A GTK window placement reads the size its caller passes: `win.get_size()` answers with the size the window just left until the resize has been through the compositor.
- WebKitGTK hands a key the page did not use back to the toplevel, so one press arrives twice; guard a window-level key handler on `event.time`.
- The framebuffer is not the panel — KDE/X11 drives this 2880x1800 screen at 1920x1200, and Gdk's geometry, scale factor and millimetres all describe the framebuffer; the connector's preferred `xrandr` mode is the panel.
- WebKitGTK keeps media capture off: set `enable-media-stream` and answer `permission-request`, or `getUserMedia` rejects with no visible error.
- `cockpit/selftest.py` serves a fixed path whitelist, not a directory — a new module the page imports 404s there and the whole page fails to render.
- `uv sync` prunes every group it was not given; hai-voice's engines live in `.venv-live` and are synced with `--group live --group stt` together.
- A transparent window on Omarchy is a grey slab until its class is opted out of `decoration.blur` — judge any desktop surface from a `grim` capture, never from the page in a browser.
- A tier or seam is unproven until the real binary answers it once: a fake in `tests/support/` records its author's guess, not a contract (`hai-context` called a `retrieve_relevant` that never existed).
- Registering a tool does not offer it: `[tools] enabled` in the engine config is what the agent is handed,
  and with no such section `cli/serve.py` falls back to `{think, calculator, web_search}` and nothing else.
- That list replaces the engine's defaults rather than extending them, so name the defaults again in it.
- omp's session JSONL nests role, content and usage under `message`; a tool call is a `custom` row whose
  `customType` is `tool_execution_start`, and the exit is one carrying `data.kind` (`normal` when clean).
- `omp -p --mode json` prints the whole session to stdout — never pass that on as a summary; the transcript's
  last assistant message is the run's own handover.
- A plugin module is proven only by importing it with EvolveJarvis's own interpreter: the engine's venv has openjarvis and no sidecar's dependencies, and `load_plugins` logs an ImportError and carries on, so the tool silently never registers.
- A plugin file therefore imports only what that venv can resolve; constants it needs from a heavy sibling are restated and pinned by a test in the repo whose venv can import both (`hai-research/tests/test_plugin.py`).
- Two packaged files claim `org.freedesktop.Notifications` here (dunst's and plasma's); only the per-user
  `~/.local/share/dbus-1/services/` claim, written by `machine/boot/install.sh`, outranks both.
- That claim never beats a running plasmashell, which takes the name unreplaceably whenever the tray's
  `org.kde.plasma.notifications` applet is loaded; keep it out of the tray's `extraItems`/`shownItems` (DECISIONS D.19).
- A D-Bus activated daemon respawns on the next call, so handing HAI OS the name needs `mask`, never `stop`.
- Test file basenames must be unique repo-wide: pytest collects from the root and two `test_install_sh.py`
  abort the whole gate at collection.
- Sidecar auth is per principal: `auth.principal()` names the caller from `~/.config/hai/tokens/<principal>`; a box with only the legacy `~/.config/hai/token` authenticates that secret as `gateway`.
- Only `gateway` may escalate to hai-context's cloud lane for any purpose; another principal only for what `cloud.PRINCIPAL_PURPOSES` names (`scheduler` → `wrap`). The 403 lives at `escalate()`'s entrance in `hai-context/src/hai_context/app.py`, never at a call site.
- Write anneal only through this composition's own store (`HAI_ANNEAL_MCP_COMMAND` on `hai-gateway.service`); the owner's store has a server holding it, and two servers unlink each other's WAL.
- Commit on `main`; never push from a conductor child.
- A cockpit browser check serves fixtures, not the snapshot: render `background/observe.py`'s real output before calling a layout done.
- `machine/install/test_model_backend.py` pulls 610 MB into `/tmp` (a 7.6 GB tmpfs); a full gate run on a box with stale `pytest-of-*` GGUFs there fills it and earlyoom kills `llama-server`.
- A GridStack container holding only absolutely positioned items has no height of its own; a cell height computed from that container's own height collapses every row to a pixel — compute it from the scrolling parent instead.
- GTK's `set_size_request` doubles as the window manager's minimum-size hint; a window left with a request equal to its current size can be grown but never shrunk.
- `set_resizable(False)` pins the min and max size hints together, and a window manager honours those over a `begin_resize_drag` request.
- A cockpit gate assertion read straight after `Page.navigate` answers from the previous document; anchor it on something from the new URL instead.
- A panel's size comes from the layout document, never a CSS `min-height`: one on a grid item holds it taller than its rows and it covers the cells below it.
- A `background` on `<body>` with none on `<html>` is propagated to the canvas and painted square over the whole viewport; give the root its own background or a `border-radius` on `<body>` is never visible.
- A window manager clamps a move against the size and minimum-size hint it currently knows: place with one `Gdk.Window.move_resize` (hints published first), never `win.move()` after `win.resize()`.
- A window check with no window manager grants every move verbatim and grades no placement; `window/selftest.py` starts `kwin_x11` on its virtual display for that reason.
- WebKit keeps painting the old document while the window resizes under it: hide the view across a page swap and show it on `LoadEvent.FINISHED`, under a timeout that shows it anyway.
- GridStack leaves `gs-h` off an item one row tall (its default), so the one-row selector is `:not([gs-h])`, and it hides a resize handle until the item is hovered, so an unhovered handle measures as nothing.
- A systemd user service inherits a system-only PATH, so a launcher whose shebang is `#!/usr/bin/env bun` (`~/.bun/bin/omp`) fails until the child's PATH carries `~/.bun/bin` (`hai-surface/src/hai_surface/terminal.py`).
- `confirm()`, `alert()` and `prompt()` block WebKitGTK's renderer main thread in the cockpit window, freezing the page; an undecorated always-on-top window may never show the modal at all, so arm a button in two clicks or take the text in an inline form instead.
- A `{resize}` handed to a terminal tab's socket before it is open is dropped silently: refit again on the `started`/`attached` ack.
- The gateway's `tmux attach` client has no controlling terminal, so `TIOCSWINSZ` alone never signals it; `Attachment.resize` must send SIGWINCH itself (`hai-surface/src/hai_surface/terminal.py`).
- A tmux server hosting an allowlisted launcher must unbind every key table and set both prefixes to `None` — a bound prefix opens a window running a shell, which bypasses `terminals.toml` entirely (`hai-surface/terminal.tmux.conf`).
- What arrives on a socket attached to tmux is a screen redraw, not the child's bytes in write order: assert on the accumulated output, never on one frame.
- The avatar and the cockpit are one GTK window at three sizes, skip-taskbar and skip-pager, so the orb is its only handle: nothing may destroy it (`delete-event` collapses to the orb) and `Restart=on-failure` never brings an exit 0 back.
- A KDE 5 global shortcut for a command is a khotkeys entry in `~/.config/khotkeysrc` plus `reread_configuration` on `/modules/khotkeys`; a `[services][x.desktop]` block in `kglobalshortcutsrc` and an `X-KDE-Shortcuts=` line register nothing on their own.
- A systemd user service has no `TERM`, and `tmux attach` under one fails with "open terminal failed: terminal does not support clear" before argv matters; a suite run from a shell inherits a working TERM and never sees it (`hai-surface/src/hai_surface/terminal.py`).
- `cockpit/selftest.py`'s `until` returns the last value it polled when it times out, not `None`; a leg that only checks `if not value` reads a never-matching dict as success — re-assert the predicate on what comes back.
- A test that isolates the token file must isolate the token store too: `TOKEN_FILE`/`--token-file` alone leaves `~/.config/hai/tokens/<principal>` answering, and the fail-closed path under test never runs.
- The engine routes chat by model name, so a request must carry a name its `MultiEngine` owns; `/v1/info` answers with the running backend, `/v1/models` leaves it out.
- tmux's `session_activity` does not move with pane output; `window_activity` does, and it is what tells a working terminal from one sitting at its prompt (`hai-surface/src/hai_surface/terminal.py`).
- The engine authenticates only with a credential to check: `require_auth = true` without `OPENJARVIS_TOKEN_DIR` on `hai-gateway.service` makes every `/v1/*` path 401, its own callers included.
- The box's own voice is hai-voice's long-lived `--speak` process (JSON lines in, `spoke`/`stopped` out); a barge-in is a `{"stop": true}` line, never a kill, because reloading Kokoro costs seconds.
- A `pacat` write only fills the server's buffer: `drain()` waits the audio out, `stop()` kills the player, and a caller that exits without either cuts its own tail off.
- Kokoro's G2P loads spaCy's `en_core_web_sm` by name, so hai-voice's live group names it as a wheel URL; `uv sync` there needs `UV_PROJECT_ENVIRONMENT=.venv-live` or it fills the lean `.venv` instead.
- llama-server runs with `LLAMA_ARG_REASONING=off` (D.22 stopgap); with thinking on, Nemotron can return `content` `""` with the answer in `reasoning_content`.
- A Claude Code `PermissionRequest` hook runs while its own dialog is on screen and is killed the moment the dialog is answered; printing no decision leaves the dialog in charge, and it never fires under `bypassPermissions`.
- `AskUserQuestion` and `ExitPlanMode` arrive at that same hook; an allow/deny closes them unanswered, so they only notify (`TERMINAL_ONLY` in `machine/policy/claude_permission_hook.py`).
- `/v1/approvals/pending` nests the tool, the agent and the arguments inside `payload` and leaves the sentence in `description`; a surface reading the top level alone names no tool.
- The orb's dock reports the height it needs to the window as `{dock: px}`, and `grow_dock` is what sizes the closed window to it (`hai-surface/window/hai_window.py`).
- The page posts `{ask: {...}|null}` and the window draws that question as a card in its notification stack beside the orb; the answer goes back through the page (`window.answerAsk`), so the window holds no token.
- That stack is one TOPLEVEL with `set_focus_on_map(False)`, never a POPUP: an override-redirect window is never given the keyboard, so its message box could not be typed into.
- It is titled `ASK_TITLE` while a question is in it and `TOAST_TITLE` otherwise — an undecorated window's title is read by nothing but the checks, which need to tell the two apart.
- A GTK card built and packed with `show()` shows an empty box: `show_all()` on the card, then hide the lines with no text, or the stack draws as padding.
- The window reloads the avatar page on every close, so a check driving it over a socket must re-send until the current document answers — the live socket may belong to a document already gone (`window/selftest.py`).
- A lane that needs bare JSON still sends `"chat_template_kwargs": {"enable_thinking": false}` itself (`hai-research` `synth.proxy_chat`, `hai-texting` `call_ctxproxy`), so it survives thinking coming back on.
- xterm.js paints from its own `theme`, never the page's CSS; a cockpit colour token reaches the terminal only through `termTheme()` in `hai-surface/cockpit/terminal.js`.
