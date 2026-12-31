# The surface

The surface is everything of Pronis the owner sees and touches: the orb that sits on the desktop, the avatar inside it, the cockpit that opens from it, the terminals in the cockpit's tabs and the notifications that appear beside the orb. It lives in the `surface` sidecar. It decides nothing on its own: the engine decides, the surface shows what was decided and carries the owner's answers back.

This page explains how the pieces fit together and connect to the rest of the system.

## The idea in one paragraph

An assistant that lives in a browser tab disappears when the tab does, and an assistant that is part of the engine falls over when the engine does. The surface is neither. It is a separate client of the engine with its own process, so the page keeps working (and says what is wrong) while the engine restarts. It is also a native window that is always on screen, so the box can speak first instead of waiting to be opened. Everything visible is plain HTML and JavaScript served from disk. One small Python process holds the only socket to the engine.

## Four processes

The surface is four systemd user units, all under `pronis.target`:

| unit | what runs | port |
| --- | --- | --- |
| `pronis-surface.service` | the gateway | `127.0.0.1:18700`, WebSocket |
| `pronis-cockpit.service` | a static file server over the cockpit's files | `127.0.0.1:18704`, HTTP |
| `pronis-window.service` | the native window (GTK and WebKitGTK) | none |
| `pronis-cinny.service` | the Matrix web client the Messages view embeds (a unit of the messages addon) | its own |

The cockpit server only serves files. The avatar's pages are reached through a symlink inside the cockpit directory, so one origin (`:18704`) serves both. A page loaded from there opens a WebSocket to `:18700`, and from then on every piece of live data and every action the owner takes travels over that socket.

## What the surface connects to

The gateway is a client of many services and a plugin of none:

- **The engine** (EvolveJarvis, behind `pronis-gateway.service`): the event bus, chat, approvals and the agents' sessions. An approval is relayed, never granted: the owner's click is forwarded to the engine, which makes the decision.
- **context**: the model list and model switch the page offers, and the local model unit the switch restarts.
- **voice**: the microphone. The page streams 16 kHz audio over the socket it already holds; the gateway runs `voice` and returns a growing partial transcript and then the final one. The recording is deleted when the call ends and never reaches the session log.
- **tmux**: each cockpit terminal is a session on a tmux server of the surface's own, launched only from the allowlist in `terminals.toml`. A session outlives a closed tab and a gateway restart, and the gateway reattaches it on the next connect.
- **The session bus**: the surface owns `org.freedesktop.Notifications`, so desktop notifications from any application arrive at the surface and are drawn beside the orb. A notification is traced to the terminal its sender runs in, and clicking it opens that tab.
- **The background jobs**: the engine's `notify` tool sends one `notify` message on the gateway's socket, and the gateway relays it to every open page. The observability board reads a snapshot that a background job writes, so it shows something even with the engine down.
- **The doctor** (`doctor`): the impaired strip in the header reads its last report.
  - Each part the report did not find `up` becomes a chip naming its status and how long ago it was asked.
  - The page reads the report every minute, and the cockpit's server has the doctor ask the red parts again before it answers, so a part that came back loses its chip within a minute. The parts that were up are not asked again, so one that fails later shows here only after the next full run.
  - A part nothing calls yet that is `absent` is the expected state and gets no chip. Neither does a part the owner turned off on this box (the laptop's own model, `docs/models.md`).
  - A part the report calls `missing` (optional programs never installed, such as the agent launchers) is an amber chip under a "missing" label, not a red one, and turns the strip amber.
- **Files on disk**: vault notes, coding-agent transcripts (`~/.claude/projects`, `~/.omp/agent/sessions`), the job table, the dial and this Library. Each is read on demand under its own rules (a note must stay inside the vault and be Markdown; a transcript is read a line at a time under a size cap), and none of them enters the snapshot or the session log.
- **Tailscale**: the two dots under the face say whether the server (green) and anyone else (blue) are on the tailnet. The green dot is not a link; pointing at it names the server and its last commit. Pointing at the blue dot shows everyone else on the tailnet once each, under the machine they used last, with the other people's latest commits below. A click on the dot keeps the list open until you click elsewhere.
  - Clicking a person offers **Message**, which opens your chat with them in Messages.
  - Message works once your server knows their Matrix account: a chat you already have with them, or anyone their machines' servers share a room with you. Otherwise it says so, and you start the first chat in Messages with their full address.
  - A tailnet login does not name a Matrix account, so you can name it once in `~/.config/pronis/people.json`, one entry per person keyed by their tailnet login (with or without the part after `@`): `{"people": {"name@github": {"matrix": "@name:their-machine.tailnet.ts.net"}}}`. A Matrix address named there is the chat Message opens. The list reads the file again on every refresh.

Everything the model saw is also written to the session log, so any run can be replayed and audited later.

## The window

The always-on window is one GTK window at three sizes: the orb with its dock (closed), the avatar, and the full cockpit. It holds two WebKit views in a stack, the orb's page and the cockpit, loaded once and then only shown or hidden, so opening the cockpit is instant and a conversation survives closing it. Only the visible view's messages reach the window. Closing the window collapses it to the orb; nothing destroys it.

The window carries the desktop knowledge the pages cannot have: which compositor is running (Hyprland and KDE natively on Wayland, each asked to place the window; any other through XWayland), how to place and float itself, how to stay above other windows without stealing a fullscreen video's focus, and how to draw the notification stack and the approval cards as native cards beside the orb. A card's answer goes back through the page, so the window never holds a token.

**Zoom.** With the cockpit open, Ctrl + and Ctrl − make it larger or smaller in steps, as in a browser (50% to 300%), and Ctrl 0 goes back to the default. This works over a terminal too.

The level you pick is saved for this computer only, in `~/.local/state/pronis/window.json`, so each machine keeps its own, and it applies to F11 fullscreen as well. F11 itself is remembered the same way: the cockpit reopens fullscreen until F11 is pressed again.

Until you pick a level, the cockpit chooses a default from the window's width and the screen's density. A window more than 1280 CSS pixels wide is scaled up to fill it instead of laying out more columns, never past 150%. A narrower window stays at 100%.

## The cockpit page

The cockpit is a grid of panels the owner arranges, grouped into pages; a fresh box has four: Home, Setup, Coding and Cockpit. The header dock survives every page switch: the avatar, a line saying what is running now and the last thing the box said. The compose box is in the Talk panel, with the conversation it belongs to. That line narrates itself from the AG-UI run, step and tool events, so nothing has to report progress to it. It names only work that lasts more than two seconds, and changes at most that often: a quick tool call, such as opening a note (`vault_read`), stays off it and has its row in the Activity panel.

The title's dot is the interface's own health: green while the link to the gateway is live and every part is wired, red when the link is down or a part is impaired (it breathes amber only while connecting). It never turns orange or red for something that needs you instead: an unfinished `install.sh` is the setup card's to say and a program never installed is the strip's amber "missing" chip, so both stay out of the dot. The small orb's dot on the ring follows the same rule. The strip and the setup banner draw only what is wrong, so nothing on a healthy header says "fine". Hovering the dot, or reaching it with Tab, says why it has its colour: green or red with what that means, then one line per cause in its own words (an impaired part and what it said, a setup step still short and its detail, a part not installed, the link). Clicking it opens the doctor in a terminal tab, which asks every part and prints its answer. The engine's own checks (its config, model engines, optional packages, plugins) come from `jarvis doctor` and appear in the same list as `engine: …` rows: only a check that failed there turns the dot red; the engine's advice (a recommended setting, an engine in its config that does not answer) is an amber chip under "advice" and never does, and its plain notes (an engine not configured, a package not installed) stay in `jarvis doctor`. The name beside the dot, Pronis, spells out its letters when you hover it or reach it with Tab (Personal Reasoning Orchestrator: Notices, Interprets, Serves); clicking it, or Enter on it, opens the introduction.

The orb outside the cockpit has two buttons of its own at its top right, shown while the pointer is on it: a bar hides the window in one press, and a cross closes it after a second press ([The orb's hide and close buttons](../surface/docs/window-options.md#the-orbs-hide-and-close-buttons)). Closing ends the window alone; the gateway, the jobs and the terminals keep running.

The buttons left of the face run outwards in this order: the window menu (a small window: restart what changed, edit the layout and the + that opens the Marketplace on its Addons tab, then fullscreen, small orb, hide and shut down Pronis), the microphone, do not disturb (a circle with a bar across, as on a phone; a second press goes on to [focus mode](notifications.md#focus-mode)), shut down after last activity with the arrow for its daily times, the theme (a sun; hovering it lists every theme), and the model menu with the GPU dot furthest out. The music's play button (a stop square while the box talks, so the voice can be cut from any page) starts the line under them, before the playlist menu, the track and its volume.

The window menu's button and its restart button turn green when this window shows older code than what is on disk: a page file of the cockpit, the orb or an add-on panel changed after the page was loaded (a pull, an add-on's own update, or an edit not yet committed), or a running service is behind its code or settings. The window checks the page files once a minute. Pressing the button restarts what changed and reloads the page; when that would cut off a running chat or job, the button is amber instead and its hover text names what.

In a small window the header gives way in steps rather than letting the page buttons run under the controls beside the face:

1. Every page loses its name except the open one.
2. The open page loses its name too, and the model menu narrows.
3. If the numbers still run under the controls, do not disturb, shut down after activity and the GPU dot fold behind one "…" button, which opens them in a small menu, and the model menu shows only the first word of each model's name.
4. The row moves to a line of its own under the music, and that line keeps only the page numbers.
5. If the page numbers still do not fit on their line, the page buttons fold too: the ⌘K button then shows the open page's number, and pressing it opens the page list, the same one Ctrl+K opens.

The window menu needs no step of its own: it is one button at every width, which opens on hover or on a click; one a click opened closes on a click anywhere outside it. Hovering a button still says what its page holds.

Edit mode shows the same page numbers and gives way in the same steps, with two differences:

- It never puts the full names on a line of their own; where normal mode would, it goes straight to the numbers.
- It stops before the pages fold, because renaming and deleting a page needs its button.

Only the open page shows its rename pencil, and once the header is tight only the open page shows its delete × as well, so to delete a page in a small window you open it first. A page's delete × names the page when hovered, and after the first click it reads "click again to delete" followed by that name.

A panel an addon adds never changes your pages by itself. Switching the addon on in the Marketplace leaves every page as it was; the panel waits in the picker's list of panels on no page, and the addon's details (and its card, right after the switch-on) offer an **Add to dashboard** button. Pressing it puts each such panel on the last page at the first free spot that fits a panel of four cells by four, or, when that page has no such spot, on a new page after the last one, named after the addon, and saves the layout; the line under the button you pressed (on the card or in the details) then says which page it went to, and says so plainly when the layout could not be saved. The button does nothing while edit mode is on and says so under the button: leave edit mode and press it again. When a page already holds the panel, the line says which page, and it goes away once the panel is taken off its page. Switching the addon off changes no page, and a panel you removed from a page stays off it until you add it again, from the picker or with this button.

Two panels belong to the engine's own authorship rather than the grid's fixed tiles. **Panels** collects the small cards the engine sends while it works (the AG-UI protocol's a2ui messages), newest first, at most twenty, and reads "No panels yet." until one arrives. **Page** holds one whole page the engine writes for you: a tree of components from a closed catalogue, rewritten as a whole each time, with its live values read from the engine's state. It reads "No page yet." until the engine writes one.

Reading is done in one overlay, the reader, for past coding sessions, logged runs, vault notes and these documents. While it is open the dashboard behind it is hidden, notifications excepted: the window paints without a GPU, and repainting the panels under the reader on every scrolled frame made scrolling stutter. Every string in it arrives from a file on disk and is inserted as text, never as HTML.

The library's Documentation tab lists one main page per subject (**By subject**: the box first, where a newcomer starts, then messaging and mail, talk and models, memory and learning, agents and coding, your day) and the reference files beside them; every other page is reached from its subject's page, and a panel's **?** button still opens that panel's own page directly. The page and the **?** are the same file.

A document the library lists opens as its entry, with its Edit button. Edit shows the file as plain text, with the way back, the character count and **Save** in one row above it, so Save stays on screen however long the file is. Any other document opens read-only, with no Edit button, and only if git tracks it inside the composition root: a gitignored file such as `USER.md` is never reached by path. Each Save first copies the text it replaces to `~/.local/state/pronis/library-history/<entry>/`, newest 50 per entry, because `USER.md` and `SOUL.md` have no git history to fall back on: to undo a save, open the newest copy there and paste it back.

A document written as a page, the handbook first, opens in the cockpit's own colours with its sections listed on its left: click one to go to it, and the one you are reading is marked as you scroll. Its links to other documents open them in the reader, and its links to the web open in your browser. Such a page is an HTML file in a small fixed vocabulary (`docs/plans/2026-11-25-native-doc-pages.md` lists it); the cockpit rebuilds it from that vocabulary, so a script or a style inside it never runs. A page written as a whole HTML document of its own, such as the guest guide, still opens in a closed frame, with its own look.

A Markdown document with two or more `##` sections opens on an **On this page** box: a numbered list of its sections, with each section's `###` headings under it. Clicking an entry unfolds that section and brings it to the top of the reader. Each section folds under its own heading: click the heading, or the arrow before it, to close it, and again to open it. Every section starts open. Headings and list bullets take the theme's accent colour, **bold** words a warm highlight and `code` a violet tint, each mixed with the text colour so it stays readable on a dark or light theme.

A link inside one of these documents to another document by relative path (`../windows.md`, say) opens that document in the same reader, even when the library's tabs do not list it. A link to a heading in another document opens that document at its top; a link to a heading in the same document unfolds that heading's section and scrolls to it. A file opened by following a link shows **‹ Back**, which returns to the file the link was in, as many times as links were followed. A file opened from the library list, a panel's **?** or any other button shows **‹ All files**, which returns to the library.

A word Pronis uses in its own sense (lane, tier, dreaming, memoryfield and the rest of the [lexicon](lexicon.md)) shows a faint dotted line under it the first time it appears under each heading of a library page, never inside code, a link, a heading, a diagram or a control. Rest the pointer on it, press Tab to it, or tap it, and its definition appears; Escape hides it. Everyday words that Pronis only sometimes uses in its own sense (box, door, guest, engine) are defined in the lexicon and the handbook but not underlined, and Talk, Morning, Inbox and Marketplace are marked only when capitalised mid-sentence. A word inside a collapsed section is left until it opens. The handbook's lexicon section lists them all. The words come from `docs/lexicon.md`; a box without that file marks nothing.

### Sharing a page

The handbook and the blueprint have a **Share** button, on the reader's top row for the handbook and in the blueprint's own bar. It saves the page as one HTML file in your download folder (the desktop's Downloads folder, named `hai-os-handbook-<date>-<time>.html`) and says where; **Show** opens that folder. Send the file to anyone: it opens in any browser, offline, in the colours you had when you saved it, and needs nothing from your computer. A link to another library page reads as that page's name, since the library is not there to open it. The blueprint's file keeps the parts you had picked, and its Ask an AI downloads its question as a Markdown file. Nothing is uploaded anywhere.

## The tour

A tour walks you through the cockpit while the box narrates. The welcome tour starts at the face, which opens the library, and stays there for the guides under How-to, the main document and `CONTRIBUTING.md` before pointing at the library's Close. Then come the four pages, with the model menu in the header and its options and lending and borrowing models in the Sharing panel while it is on Setup, and the do not disturb button with its second step, focus mode; on the Coding page, the Activity line that starts getting to know the computer (the agent looks at the storage, applications, synchronisation and scheduled jobs without changing anything, and asks before every change; see [Notifications](notifications.md)); the window menu; edit mode (moving, resizing and removing a panel, adding one on an empty cell, the page strip, fit and restore, and leaving it through the pencil); the Marketplace's three tabs and its Close; the engine underneath; closing the cockpit with a right click; how to replay tours; and the **?** and play buttons on a panel's heading. It ends in Talk, in about eight minutes.

- **It never starts by itself.** Until the welcome tour has been taken or dismissed on a box, a gold ring turns around the face in every cockpit that opens there, and a chip under it reads "New here? Take the tour". Clicking the face or the chip starts the tour, and the chip's × puts it away. The tour's first step then rings the face, and clicking it opens the library, as it does outside the tour. Either one writes `~/.config/pronis/tour-done` (or the file `PRONIS_TOUR_FILE` names), and the cue stops lighting in every browser on that box. Each page asks the gateway on connect (`tour.state`), so a reload, a second browser or the always-on window never takes the cue from the person who has not seen it yet. When the desktop asks for reduced motion, the ring holds still.
- **Each step** rings what it is about, dims the rest unless the step is about the page behind, and shows a card beside it. A step can act on the page: switch to a page, open the library or a document, open the window menu, turn edit mode on, or open a Marketplace tab. Next never just moves you somewhere: before any step that changes the page, or opens or closes the library, the Marketplace, the menu or edit mode, the step before rings the control that does it (a tab, Close, the pencil), and clicking it or Next goes on. The tour also leaves edit mode and closes what it opened when it ends. **Next** (or → and Enter) goes on, **Back** (or ←) goes back, a dot jumps to any step, and Escape or the × ends the tour.
- **Click it, or press Next.** When a step rings a control you would use yourself (the face, the name, the window menu button, the pencil, the +), its card says so in gold. Clicking that control moves on, and the next step does what the control does, so the handbook, the library, the menu, edit mode or the Marketplace opens the same way whichever you pressed. Other steps leave the page's clicks alone.
- **The narration** is fixed text, written in `surface/cockpit/tour-steps.js` and never generated by a model. Each step's words are written into the live talk as the box's own message, so you can ask about them afterwards; a talk nobody had written in yet is listed under the tour's name ("The tour of Pronis", or "Tour of" and the panel's name) instead of as untitled, and keeps that name when you ask something in it. The steps are also read aloud while Talk's **speak** switch is on. The speaker button on the card stops the reading for tours only.
- **Only in the window.** The step about the right click (a right click anywhere in the cockpit closes it back to the orb, and a right click on a notification card puts it away) is shown only in the desktop window, where the right click does that; a browser tab skips it.
- **It ends in Talk.** The last step rings Talk, where every step was written. Its card has two buttons instead of Back and Next: **Ask here** ends the tour with the cursor in Talk's box, and **Keep discovering** ends it and outlines the play button under the face for a few seconds.
- **Panel tours.** Terminal (its launchers in depth: claude, omp and omp-door, coder and the coding lane, openjarvis), Trust, Talk, Local model, Sharing, Background and Memory each have a tour of their own, started by the play button left of the panel's **?**.
- **To replay** the welcome tour, press the small play button under the face's bottom-right corner (hidden while the gold cue is lit). Or press Ctrl+K and type "tour": **Take the tour** plays the welcome again, and **Tour:** followed by a panel's name plays that panel's. **Tour: Edit layout** replays the edit-mode steps on their own; it belongs to no panel, so the palette is its only way in.

## Shutting down and turning on by the clock

The power button in the cockpit's header has two daily times, and on a box that runs the owner's Claude Code hooks a third, in a drawer that the small arrow beside the button slides open. It stays open until you press the arrow again or click anywhere outside it, also across a reload, and while it is open the shutdown countdown, or the button's own question ("Click again"), is shown at its top instead of under the button.

- Each row is a name, a time and a switch, lined up in three columns. The switch turns the row on or off; off keeps the time, greyed, and a click on that greyed time (or on the row's name) turns it back on at that time. Changing a time turns its row on too. A time never set shows 20:00 for the shutdown and 08:00 for the turn-on until you switch it on; the last time each was on at is kept in the cockpit for the next time.
- Hovering a row says what it does; hovering its switch says what a click changes.
- **Auto shut down** is off until you switch it on on this box. The first time it is on, a line in the drawer says what it does (it waits for quiet, then shuts down) until you close the drawer. When the time passes, the gateway arms the same watch as "Shut down after last activity".
  - An agent that is working, waiting on you or running background work holds the shutdown. So does anyone using the desktop: a key, the mouse or a gamepad in the last minute, a Moonlight stream's input included, or a playing video. The box powers off once all of that has been quiet for the idle minutes.
  - The desktop is read from the compositor's idle clock (KWin and Hyprland). Where none answers, the terminals alone decide.
  - A box switched on after that time stays up for the evening, and the time fires once a day.
  - While the shutdown is armed, whatever holds it is written to the gateway's log (`shutdown: held by claude-1`) each time that changes, and `system_status` names it, so the assistant can answer "why is the computer still on?".
  - A tab waiting on a permission prompt or a question holds the shutdown for one hour at most. After that the box powers off, and the prompt is still there in the morning. Change the hour with `PRONIS_SHUTDOWN_WAITING_MINUTES` in pronis's `local.env` (read at every check, no restart needed).
- **Auto turn on** is off until you switch it on. The box is woken by the clock's RTC alarm, which the gateway writes just before the shutdown and which only root may write by default. The field says so while the one-time setup is missing, and `machine/install/install.sh` prints the exact command.
- **Soft shutdown** is the evening hour after which every Claude Code session winds down instead of stopping: it finishes the step it is on, stores what it learned, updates its plan, starts nothing new and ends with the line to resume from in the morning. Nothing powers off. The hook counts whole hours, so 21:30 is kept as 21:00, and the wind-down lasts until 05:00. Off keeps its hour in the file, so it comes back at the same hour on either box.

  Unlike the two times above, this one is shared by both boxes. It lives in `~/.claude/pack-up.json`, which Syncthing carries, and the hook that reads it injects the wind-down rule. The row is hidden on a box without that hook.

Both times are kept per machine. Every automatic shutdown, idle or scheduled, first powers off an inference box plugged in by USB (the Tiiny) and waits for it to go down, then powers off the machine. On a machine with the `poweroff-whatsapp-family` unit, both also send its one message, only when the charger is plugged in and no battery is discharging; a manual or battery poweroff sends nothing.

## Technical details

**The surface.** The per-module reference is `surface/docs/ARCHITECTURE.md`; the rules a coding agent follows there are `surface/CLAUDE.md`.

**Four processes.** The gateway is `surface/src/surface/gateway.py`, the static file server is `machine/boot/cockpit_server.py` over `surface/cockpit/`, and the native window is `surface/window/window.py`. The port split is deliberate. The engine's model registry probes some ports for inference servers, and it never probes `:18704`. The gateway is WebSocket-only, so a stray GET gets a 4xx, which the boot health check still counts as alive.

**What the surface connects to.** Approvals go through `/v1/approvals/...`, and context is at `:18701`. The tmux server uses socket `cockpit` (`hai` on a box that has not run setup since the rename, read until R7) and config `terminal.tmux.conf`. `dbus_daemon.py` owns `org.freedesktop.Notifications`. The background jobs are in `pronis/background/`: the observability board (`snapshot.js`) reads `snapshot.json`, which `background/observe.py` writes. The doctor's report is `machine/doctor/last.json`, which `pronis-cockpit.service` links in as `data/doctor.json`, read with the cockpit's token. The session log is `sessionlog.py`.

**The window.** The two views are the orb's page (`avatar/index.html`) and the cockpit (`cockpit/index.html`).

**The cockpit page.** The layout is `layout.js`, saved through `layout.save`, and `cockpit/layout-default.json` ships the pages. The header's steps are in `header.js` `fitHeader`, and the window menu is described in `window-options.md`. The format of the Page panel is in `surface/cockpit/PAGE_FORMAT.md`. The reader is `reader.js`, and the path rule is `library._linked`.

**Shutting down and turning on by the clock.** The idle clock is Wayland `ext-idle-notify-v1`. The soft shutdown's hook is `memoryfield/claude/hooks/context-rules.sh`, which injects `claude/rules/pack-up.md`. Both times are kept per machine in `~/.config/pronis/shutdown.json`.

### How a page talks to the box

The gateway speaks two things over one socket.

**AG-UI out.** The gateway reads the engine's event bus (`/v1/agents/events`) and translates each frame into AG-UI events: runs, steps, tool calls, text messages and custom events such as notifications. The translation table, `translate.py`, is the Spec 1 contract as code, and the engine's seam tests in `machine/contracts/` assert it. A chat turn from the page is relayed to the engine's `/v1/chat/completions` and its reply streamed back the same way.

**Snapshot first.** On connect, and on any `resync`, the gateway sends the whole current state (`state.py`) before any event. The stream only optimises that state, so a page that reconnects after a restart is correct without replaying history. A short activity feed rides with the snapshot so the page can show what happened just before it opened.

**Requests in.** Everything else the page does is a typed message on the same socket: `library`, `jobs`, `dial`, `layout.save`, `morning`, `inbox.draft`, `research.run`, `transcript`, `voice` and several dozen more, each dispatched in `gateway.py` to one module under `src/surface/` (one module per panel: `library.py`, `jobs.py`, `inbox.py`, `morning.py`, `research.py` and so on). Each module reads or writes the file or service that owns the data and answers only the client that asked. The page never reads a file itself and never names a command line: it names a key, and the gateway decides what that key means.

**Authentication.** Every socket presents the shared local token, as a header or, from a browser that cannot set one, as its first message. Without it the socket closes with code 1008. The token is read from `~/.config/pronis/tokens/`; the gateway passes its own token (`surface`) upstream, and only that principal may write long-term memory.

### Checks

`surface/.conductor-check` is the gate. It runs every leg in parallel: the Python tests and lint, and a headless-browser check for the avatar, the cockpit, the cross-surface integration and the window (the window under a virtual X display, never the real desktop). A leg whose inputs have not changed since its last pass is not run again. When other work keeps the computer busy, the gate waits for free processor time. If a browser check still fails while it was starved, the gate ends with `BUSY` instead of `FAIL`. That result says nothing about the code, so run it again when the computer is quieter. If a new commit lands while the gate runs, such as a sync from your other computer, it ends with `MOVED`: the checks read some files from before the commit and some from after it, so run it again.

### Decisions

The contract is Spec 1 (`machine/SPEC1-OPEN-ITEMS.md`). The surface's own design calls are in `surface/cockpit/PAGE_FORMAT.md`, `surface/avatar/BODY-PLAN.md` and `surface/BATCH.md`; the composition's are in `DECISIONS.md` (for example D.65 for the local model unit, D.81 for the Messages view).
