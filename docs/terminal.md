# The terminal

The terminal is the cockpit panel that runs real programs on this machine without leaving the page: a coding agent, a health check, the installer, or a command of your own. Each tab is a full interactive terminal, the same as one opened on the desktop, and it keeps running when you close the page, reload it, or restart the cockpit. The play button left of the panel's **?** plays a narrated tour of it: the launchers in depth (claude, omp and omp-hai, coder and the coding lane, openjarvis), tabs and folders ([The tour](surface.md#the-tour)).

## The idea in one paragraph

Anything that can reach the cockpit holds its token, so a terminal that ran whatever text the page sent would turn that token into full control of your account. The page therefore never sends a command. It sends the _name_ of a launcher, and the server starts the one fixed program written down under that name. What you can start is the list of buttons on the panel, and nothing else. Once a program is running you type into it freely: the limit is on which program starts, not on what you do inside it.

## The launchers

The first row of buttons is the list of launchers, in the order `surface/terminals.toml` lists them, with launchers you added yourself after them. Hovering a button shows its full title.

The row starts simple: one button per coding agent, **claude** and **omp**. Their variants (**claude-hai**, **omp-hai** and **omp-cloud**, described below) have no button until you turn them on. The first click on **claude** or **omp** opens a card under the row saying what each variant is, with a **show** button per variant that adds it to the row and **hide** to take it off again. Shift-click the agent's button to open the card again, or click **+**: ahead of the custom command's fields it has the same **show**/**hide** switch for every variant, and hovering one says what it is. Each window remembers which variants you turned on. A tab already running from a hidden variant stays in the tab row.

A button drawn faint with a dashed border is a launcher whose program is not on this computer. It still answers a click: for **claude** or **omp** the card opens with an **Install claude** or **Install omp** button. It downloads that app into `~/.local/bin` in the background, without opening a tab, and shows the progress and, if it fails, the reason. Then click the agent's button again. Claude Code still needs you to sign in to your own Claude account the first time it starts.

Right of the agents, just before **+**, the **coder** button hands a goal to the [coding lane](coding-lane.md) instead of opening a tab. Like **+**, a click opens a form on its own line under the row. The form has:

- the goal;
- the repository it works in. It follows the folder the terminal is in, changing with every hop in the directory row and written with `~` so its end shows; while a run is going it keeps that run's repository. It stays editable. A run starts only from the top folder of a git repository inside the folder that holds Pronis's own checkout (`~/Documents/GitHub` on a usual install), so after a hop into a subfolder, go back up to the repository or type its path;
- an optional check that must pass after every task. A goal that comes with its tests already written gets far better work from a local model: [What a local model can code](research/2026-11-local-coding-bench.md) has the measurements and how to use the lane best;
- two menus, "reasoning" for the model that plans the goal and "coding" for the one model every task runs on. Both read "auto" to leave the choice to the lane.
- an **Internet** box, off by default: ticked, the coding agents can reach the internet for the run, to install packages and read documentation; unticked, they work with no network (`--web` in [the coding lane](coding-lane.md)).

**start** sends the form. **cancel**, Escape or a second click on **coder** closes it. Beside the buttons a grey line says what happened: "planning…" once sent, the reason when the run is refused (for example a folder outside `~/Documents/GitHub`, a folder that is not the top of a repository, or a run already going) or fails, and the last run's result once it ends.

When the run starts the form closes and the button reads **coder · running** until it ends. Hovering it shows the goal and the models picked, and after the run, its result. The lane runs one goal at a time, so while a run is going the form's fields are locked, including in another cockpit window. The run's end also arrives as a notification, which opens the run ledger, where every coding run is listed.

Each of the panel's three rows (the launchers, the directories and the tabs) stays on one line, so a small or up-close terminal keeps its height for the screen. A row with more buttons than fit scrolls sideways: swipe it, or turn the mouse wheel over it. Picking a tab scrolls it into view. The tab row first shrinks its labels, down to about eight letters each, and scrolls only once even that does not fit.

### What each launcher starts

- **claude** starts Claude Code as you run it everywhere else: your own install, account and settings. One addition: when it asks permission for something, the same question also appears in the cockpit's approvals, so you can answer from the orb while this tab is out of sight. When the trust dial is on Experimental, it starts without asking permission at all (see [Trust, approvals and spending](trust.md)).
- **claude-hai** starts the same Claude Code with the shared Pronis setup instead of yours: the instructions, rules, hooks and plugins kept in `memoryfield/claude`, plus this project's configuration, and none of your personal settings, MCP servers or global `CLAUDE.md`. It is the setup we advise for working on Pronis ([Contributing](../CONTRIBUTING.md)). It uses your own login and keeps its conversations with your other Claude Code sessions, so it costs the same as `claude` and its tabs resume and come back after a reboot like any other. The setup is read from the checkout each time a tab starts, so a pull that changes it reaches the next tab; if it cannot be read, the tab does not open and says why. Its plugins are installed by `machine/install/install.sh`, which leaves your own Claude Code settings as they were, so plain `claude` gains none of them.
- **omp** starts the omp coding agent exactly as you have it configured, with your own models and keys. Nothing it does passes through this system.
- **omp-hai** starts omp with its model traffic routed through hai-context, so every turn is counted, redacted and logged like any other model call, and every tool call is checked against the permission gate first. It needs the engine running; if the gate cannot be reached, the tool call is blocked rather than allowed.
  - It runs in a sandbox, so a small model's mistake or an instruction planted in a web page cannot reach the rest of your files. It can change only the tab's folder. It can read the Pronis installation and its own omp settings. It can reach the internet, to install packages or read documentation; packages a program needs come from conda-forge through a `micromamba` command the sandbox provides, since there is no sudo. A program that crashes in it leaves no core dump, so no crash notice appears on your desktop for it. Your home folder looks empty to it: your keys (`~/.ssh`), the engine's tokens (`~/.config/pronis`) and your other projects are not there. On this computer it reaches only hai-context, the permission gate and the memoryfield's search; every other local service is out of reach. The tab's working, waiting and done dot still works. To turn the sandbox off on one computer, run `systemctl --user edit hai-surface`, add the two lines `[Service]` and `Environment=PRONIS_TAB_SANDBOX=0`, then restart the cockpit with `systemctl --user restart hai-surface`; tabs opened after that run without it.
  - Its model is the one your inference box runs (a Tiiny), whether the box is plugged into this computer or into another of yours on the tailnet, and this computer's own model when no box runs one. The choice is made per request and remembered for 30 seconds.
  - It can search and read the memoryfield, the shared notes every agent here consults, but it cannot write a page there: whether its small local model may is still your decision to make. It can also look up a library's current documentation through context7, which needs no key or login.
  - The context size in its status bar is the real one of the model answering, as hai-context reports it: 131K while the Tiiny runs Qwen3.6, 256K on Qwen3.8, a friend's lent model at the size its door lists, 32K on this computer's own model. It is read when the tab opens and again before each message you send, so after the box switches models the next message sizes and compacts by the new one.
  - When the conversation outgrows the window, omp-hai does not summarise it. The model keeps a short notebook of the task (state, decisions, files changed, next steps), carries on with that and the most recent turns, and reads any older turn back from the full history when it needs it. The whole conversation stays in the session file. omp marks this mode experimental.
  - Your own messages sit on a blue-grey band, so they stand apart from the model's replies; omp-cloud uses the same colours.
- **omp-cloud** starts omp on your ChatGPT subscription, going straight to OpenAI: nothing passes through hai-context, and the plan's own limits are what it spends. It offers no Claude models. omp's own Claude login pretends to be Claude Code, and the one bridge that drives the real Claude Code rewrites its requests under your Claude login; both come too close to what Anthropic's terms bar for a subscription, so use **claude** for Claude.
  - Its ChatGPT login is a step you take once on each computer, in any terminal: `omp --profile cloud login openai-codex`, which opens your browser. Pick the model with `/model` inside the tab; the choice is kept for the next tab.
  - It keeps its own login, model pick and conversations, apart from your plain `omp`.
  - It reads your `~/.claude` setup (your `CLAUDE.md`, skills, commands and MCP servers) and your `~/.codex` one, but not Claude Code's permissions.
  - It runs the hooks in your `~/.claude/settings.json`, but not the ones a plugin brings in its own `hooks.json`. A rule that loads when code is touched arrives with the first command or edit that touches a code file, not when one is read. The reminders that depend on the conversation's length (to store what it learned, to compact itself) never come, because omp's conversation file is not shaped like Claude Code's.
  - An MCP server that signs in with a login Claude Code holds (Leexi, for example, or a plugin's server whose key Claude Code fills in) fails to connect there, and omp lists it as failed when the tab starts. context7 is the exception: every omp tab gets its own context7 entry, which needs no login, in place of the Claude Code plugin's.
  - Every tool call goes through the same permission gate as omp-hai, so it needs the engine running, and its approvals are labelled omp-cloud.
- **doctor**, **status** and **smoke** run a check once and stop: what every part reports about itself, which services are up, and one end-to-end test. Their output stays on screen after they finish.
- **install** re-runs the installer, the same script you would run by hand. The setup banner sends you here when the machine is not fully set up. Every run started on a terminal, here or by hand, is also kept in the system journal, so it can be read after the tab closes: `journalctl --user -t install -t hai-install` (the old tag holds the runs made before it lost its prefix).
- **openjarvis** starts the engine if it is down and opens OpenJarvis's own page in your browser. The page looks like the app your guests use, with the same defaults, but with the advanced pages (Agents and Cockpit) shown from the start; Settings → "Show advanced pages" hides them. It runs on your own engine and model, signed in with the cockpit's key, which the address carries once and the page then removes. Chats there add to your long-term memory, as the cockpit's own chat does; on a computer set up before this, the setup card offers that line once. What the tab printed is also kept in the system journal: `journalctl --user -t openjarvis-open`.
  - The first open builds the page, and so does any open after the OpenJarvis interface's code changed, so the page never lags the engine. A build takes about a minute and shows in the tab. A browser that kept the previous version opens on it for a moment, then reloads itself onto the new one.
  - With no model answering (the local model switched off, the model box unplugged), the page still opens and the tab says a chat will fail until a model answers.
  - The build needs a newer Node than some Linux releases ship (Ubuntu 24.04's is too old). It then uses one installed through nvm, mise or fnm, and setup warns when there is none (`nvm install --lts` fixes it, no sudo needed).
- **shell** is a plain login shell. A shell runs every command the moment it arrives, with nothing asking you first, so it appears only on the trust dial's **unsafe** position (locked until `pronis trust unlock-unsafe` is run in a terminal, `trust.md`), where Claude Code already runs without its permission prompts and a shell adds nothing anyone holding the cockpit could not already do, or when the cockpit's server was started with `PRONIS_TERMINAL_SHELL=1`. Moving the dial off **unsafe** takes the button away when the page next connects, and a button still showing until then is refused when pressed. The same rule applies to a custom launcher: `bash` or `zsh` on its own is refused without one of the two, while `sh -c '...'` with a fixed command is fine.
- **nvim** opens Neovim on the folder the directory row reached, with your own Neovim configuration, so you can read the code an agent is changing in the tab beside it. It appears under the same rule as **shell**, because Neovim can run any command from inside (`:!` and `:terminal`). To turn both on without the **unsafe** position, add `PRONIS_TERMINAL_SHELL=1` to `~/.config/pronis/surface.env` and restart the cockpit's server: press the circular arrow in the window menu, which turns dark green once the file is saved, or run `systemctl --user restart hai-surface`. The box's next sync restarts it on its own if you do neither.

### The directory and the status chip

The second row picks the directory the next launcher starts in: the current path, a button to go up, and one button per folder below it. It cannot leave your home directory.

The folder the next launcher starts in is also written in the panel's heading, left of self-compact. When the heading runs short of room it is cut from the left, so its last folder stays readable. Click it (or focus it and press Enter) to open that folder in your file manager; it turns the accent colour and underlined when you hover it.

In the directory row, the folders recent agent sessions ran in are blue and come first, the most used first. Such a folder, drawn in the accent colour, is one your recent coding-agent sessions (the newest 200 Claude Code and oh-my-pi conversations) ran in or below. Its border is tinted as well, and hovering it says how many sessions. The counts refresh every five minutes.

In the pronis folder itself the row opens with folders from anywhere in your home, named by their last part (hover one for its whole path): first your favourite places, then the six folders agents ran in most. Your places are the `"places"` list in `~/.config/pronis/favorites.json`, on this computer only, for example `{"places": ["~/Documents/vault", "~"]}`; without it the row shows only the most used. A folder already one click away is not repeated, and a most-used folder inside a hidden one (such as `~/.local/state/pronis`, where Pronis's own background agents run) is never pinned. Anywhere else the row has no pinned folders.

The grey chip beside the panel's heading speaks for the tab on screen. Each tab keeps its own line, and switching tabs shows that tab's:

- "pick a launcher" when no tab is open, and "connecting" for a tab the gateway has not answered yet;
- "running" and the tab's name when a launcher starts it;
- "attached" and the tab's name when the page reconnects to it;
- "exited" with the exit code when its program ends;
- the error text when that tab was refused or lost its connection to the gateway.

The result of a one-off action shows for four seconds, then the tab's line comes back: "opened" and the path after a Ctrl+click or a click on the folder path, "resumed" after **resume idle**, or the refusal when such an action was refused.

While a tab is running or attached, hovering the chip says what that launcher is (for example "Claude Code — the agent this is built with") and how to work with the tab. When the heading runs short of room, the folder path shrinks first, then this chip, which ends in "…" and shows the whole line when you hover it. Self-compact, the **⛶** and the **?** always stay in view.

## Tabs, and why they survive

Every launcher you start opens a tab in the third row, and any number can run at once. Click a tab to switch to it, or, while a terminal has the keyboard, press **Ctrl+1** to **Ctrl+9** for the first nine tabs in the row; the others keep running in the background. Anywhere else on the page the same chord opens that page of the cockpit (Home, Setup and so on, in the order of the page buttons). Both go by the key's place on the keyboard, so the top row works on an AZERTY layout without Shift.

A tab is a tmux session on a private tmux server that belongs to the cockpit, not to the page. Closing the page, reloading it or losing the connection only detaches from the session. The program inside keeps running, and the tab reappears with its scrollback the next time the page opens.

A tab's label shows what the program inside says it is doing (Claude Code writes its current task there), and a marker for agents: **working**, **waiting** for you, or **done**. A notification about a waiting agent opens the cockpit straight on that tab.

The marker is a small dot before the label, and it comes from the agent's own hooks. A tab with no state has no dot.

- **Violet** is working. A turn that ends while a background subagent is still running stays violet; the tab turns done when the last subagent stops. A conversation being compacted is violet too, even after its turn ended; when the compaction ends, the tab goes back to the dot it had, so a finish you already looked at stays dim.
- **Amber with a glow** is waiting for you, even while a background subagent of that agent keeps working. It is the only dot that glows, because it is the only state that wants you.
- **Green** is done. Once you have looked at the tab, the green dims, so the bright green dots left on the row are the finished agents you have not yet read. The cockpit remembers which finish you saw in the browser, so a reload does not light every tab again.
- **Pale green with a ring** is done, but a command the agent started is still running in the background, such as a test suite. It never dims; once the command ends, the dot turns into the plain green of a finished tab.
- **Red** is a launcher whose program ended with an error, such as openjarvis giving up on the engine or a failed install. Its output stays in the tab; read its last lines for why. It stays red after you have looked at it.

The tab you are on is drawn in the accent colour with a teal tint. A label longer than 28 characters is cut short; hovering the tab shows the whole of it as the tab's name, its title, the task, its state ("failed" for a red dot), and "command running" when a background command is still going, separated by dashes.

Ending a tab is always a deliberate act: the **stop** button at the end of the tab row ends the one on screen, and it is the only way to end one. It takes two clicks: the first turns the button red, the second ends the tab. It also turns red when you hover it. A program that exits on its own leaves its last screen in place, marked **done**, until you stop the tab.

Left of **stop**, the **save** button keeps the tab's conversation for later. One click marks the session saved and the button reads **saved**, highlighted; another click unsaves it. Saving never stops the tab. Only an agent's tab (Claude Code, oh-my-pi) has a conversation to save; on a plain shell the button is greyed out. Both buttons stay at the row's right end while the tabs scroll beside them.

A saved session carries a small star before its title in **Past sessions**, and the panel's **saved** order lists it however old it is. Both boxes share one saved list, carried by Syncthing like the sessions themselves, so a session saved on one box shows its star on the other once the folder has synced. Saving on both boxes in the same moment leaves a Syncthing conflict copy rather than a merge.

## Using a tab

- **Scrolling.** The mouse wheel scrolls the tab's history; in a program that handles the mouse itself, such as Claude Code or `less`, it scrolls that program instead. Any key returns to the prompt.
- **Copying.** Drag to select; releasing the button copies the selection to your clipboard.
- **Opening a file the tab names.** A file path in the tab's output, such as `src/app.py:12` or `~/notes/plan.md`, is underlined when the mouse is over it. **Ctrl+click** it to open the file in your editor at that line; a plain click does nothing, so selecting text still works. A path without a folder in it opens only when it carries a line number (`app.py:12`), so ordinary words with a dot are left alone. A relative path is read from the folder the tab started in. Only a file inside your home directory opens; anything else shows an error in the grey chip for a few seconds, which otherwise says what was opened. Route folders such as SvelteKit's `(app)` or `[slug]` count as part of the path. A path broken across two lines of the terminal is not recognised.
- **Which editor opens.** The editor is the `PRONIS_EDITOR` line in `~/.config/pronis/surface.env`, a command with `{path}` and `{line}` in it, for example `PRONIS_EDITOR=kate --line {line} {path}`; restart the cockpit's server after changing it. Without that line, Zed opens the file at its line when it is installed, and otherwise your desktop's default app for that kind of file opens it, at its start.
- **From Zed.** In Zed, the task picker (the command `task: spawn`) lists three HAI tasks for the open project. **HAI: new Claude tab in this project** and **HAI: new omp tab in this project** start a cockpit tab in the project's folder, exactly as the launcher row would, and show it in a Zed terminal. The tab appears in the cockpit's tab row too, is remembered like any other and comes back after a reboot. **HAI: join a cockpit tab in this project** shows a tab already running in that folder or below it, and asks which one when there are several. Both windows show the same session, which takes the size of whichever window you used last. Closing Zed's terminal only leaves the session; it carries on in the cockpit. The installer adds these tasks to `~/.config/zed/tasks.json` beside your own when Zed is installed, and so does installing Zed from its card on the Marketplace's Companions tab. A project outside your home folder is refused, as in the cockpit. Zed's own AI panel is a separate thing: its Claude conversations appear in **Past sessions**, but not as live tabs. The steps, with the editor setting and the Neovim launcher, are in [How to read and edit code with an editor](how-to/read-and-edit-code-with-an-editor.md).
- **A new line without sending.** **Shift+Enter** or **Ctrl+Enter** starts a new line in what you are typing instead of sending it. Both type a line feed, the same as Ctrl+J, which Claude Code and omp read as a new line.
- **Pasting an image.** Pasting an image from the clipboard saves it and types its file path into the tab, which is how you hand a screenshot to an agent.
- **Up close.** The **⛶** button at the right end of the panel's heading, beside the **?**, lifts the terminal out of the page into a large floating window over the cockpit. Drag its heading to move it, and drag the striped corner at its bottom right to resize it; it stays inside the cockpit. Each time it opens, it fills the cockpit with a small margin, whatever size you left it at before. Press **⛶** again to put it back in its panel.
- **Hiding the launchers and folders.** The teal **▾ launchers** button right of the grey chip folds the launcher row and the folder row away, so the terminal gets their height; the tab row stays. Click it again to bring them back. Each window remembers whether you left them folded. Folded, the button reads **▸ launchers**.
- **Resuming every idle agent.** Right of **▾ launchers**, **resume idle** sends the word "resume" (typed, then Enter) to every agent tab that is not doing anything: a plain green dot (done, with no background command still running) or no dot at all (a tab that has not reported yet, such as one brought back after a restart). Use it after a restart, or when the agents stopped because the usage limit ran out. The count in brackets is how many tabs that is right now; with none, the button is greyed out. A tab whose input box is not empty (text you half typed, or a question on screen) is left alone, and so is a plain shell. The grey chip says how many were resumed and how many were skipped. Only Claude Code's input box is recognised, so an oh-my-pi tab is always skipped.
- **When Claude Code compacts itself.** Right of the folder, the heading reads **self-compact** and a number in thousands of tokens, 170 to start with. Once a Claude Code conversation grows past that many tokens, the end of its turn is held until the agent has stored what it learned and queued its own compaction. Type another number and press Enter to move the threshold. Click the word **self-compact** to switch this off: the word is struck through and the number greys out until you click the word again. The setting applies to every Claude Code session on both boxes, including ones started outside the cockpit.
- **Which agent an ask opens.** Right of **self-compact** and left of the **⛶**, the menu after **debug tool** names the agent that opens when you double-click a Pronis notice to ask about it, or press **Ask an AI** on the blueprint page. The blueprint page saves the build you picked as a Markdown file under `~/.local/state/pronis/asks/` and hands the agent its path, asking how much it would take to build. The menu offers Claude Code to start with, and every launcher that can be handed text, such as **omp-cloud**. It lists only the agents installed on this computer, so without Claude Code it starts on the first omp launcher instead. It appears once the gateway has said which launchers can, and each browser keeps its own pick. With an omp agent the question arrives typed into its input box, unsent: read it, change it, and press Enter yourself. A pick that is no longer offered falls back to Claude Code.
- **On a touch screen.** Tapping a tab with a finger or a pen opens the on-screen keyboard, as tapping a text box anywhere in the cockpit does; a mouse click does not. On KDE Plasma the window asks Plasma for it, and only while the on-screen keyboard is switched on in Plasma (its icon in the system tray). The keyboard does not press keys: it writes into the tab and often rewrites the word you are typing, for a prediction or a correction. The tab compares what it holds with what it has already sent and sends only the difference, a backspace for each letter the keyboard took back, so each word reaches the program once. While the keyboard still holds a word open, the letters not yet sent show in a small box at the cursor.
- **No tmux shortcuts.** Every tmux key, including Ctrl-b, is switched off on purpose: one of them opens a new window with a plain shell, which would get around the launcher list. Every key you press goes to the program.

## Past sessions

The **Past sessions** panel lists the conversations Claude Code and oh-my-pi have saved on this box, and clicking one opens it to read. They are ordered by when each was last used, the time shown on its row. A star before a row's title marks a saved session in every order. The list reads itself again whenever a cockpit tab opens, resumes or closes a session, so a new session shows up and a closed one moves to its place without reloading the page. A brand-new Claude Code session may appear only after its first message, when it starts writing its log.

The **details** button at the right end of the heading opens a dim line per agent under it, counting what that agent has kept, read from the system snapshot: for example "claude-code 14 sessions · 3 projects · 2.5 MB · last 1h ago". Press it again to close the lines; the panel remembers which you chose. The button is not shown until a system snapshot has been written.

The **by use** button in the heading cycles through three orders:

- **by use** orders sessions by when each was last used.
- **by start** orders them by when each began, so a session resumed days later sits at the top in one view and where it was started in the other.
- **saved** lists only the sessions saved with a terminal tab's **save** button or a row's ☆ (resume one with its ▶), by when each was last used and however old it is.

A third click goes back to **by use**. Both times are read from the session's own records, not the file's modification time, which Claude Code keeps bumping on an open session hours after its last turn. A Claude Code session that was closed counts as used when it was closed: Claude Code writes one last record as it exits, so the file's modification time is then the moment it closed.

The number in the heading is how many sessions are shown: 50 by default. Click it to show the newest 100, and click again to go back to 50. Older sessions are still on disk; the list stops at those two lengths so it opens quickly. Claude Code itself deletes a session 30 days after it was last used, unless `cleanupPeriodDays` in `~/.claude/settings.json` says otherwise.

Each row shows the session's title (or "(untitled session)" when it has none), a chip naming the agent (**claude-code**) or, for an oh-my-pi session, the launcher that resumes it (**omp**, **omp-hai**, **omp-cloud**), the project's short name (the last two folders of its path), and when it was last used as a number of minutes, hours or days ago. An empty list reads "No coding-agent sessions found", with a note that Claude Code and oh-my-pi write one log per session.

oh-my-pi sessions are gathered from its own folder, from each omp profile's (`~/.omp/profiles/<name>/`), and from each cockpit tab's folder; a session found in two of them shows once. A profile no launcher starts has its rows' ▶ greyed out (hover text "No launcher passes this session's profile").

A session that started subagents, Claude Code's or oh-my-pi's, has a caret before its row, **▸ 3** when folded and **▾ 3** when open; hovering it says "3 subagents — show" or "hide". Opened, the subagents sit under their session as indented rows with a teal line on the left, each with a chip for its kind in place of the agent's name. Clicking one reads it like any other session.

Each row ends with three buttons: ▶, ☆ and the bin.

The **▶**, first of the three, turns teal under the pointer and (hover text "Resume this session in a terminal") opens a new terminal tab in the session's own directory and resumes that conversation (Claude Code by its id, oh-my-pi by its file). A session from a directory outside your home starts in your home instead, and Claude Code will not find it there. When the session is already open in a tab, the button reads **↗** instead (hover text "Go to the tab this session is open in") and takes you to that tab rather than resuming the conversation a second time. Claude Code and oh-my-pi tabs both report which conversation they hold, so the **↗** and the greyed bin work for either.

The ☆ saves the session for later (hover text "Save for later"); a saved session shows a filled ★ instead (hover text "Saved; click to unsave"), and clicking it unsaves the session. It is the same saved list as the terminal tab's **save** button.

The bin at the right of a session deletes it. Its hover text is "Move this session to the Trash", and the bin turns red under the pointer. The first click arms it and the button reads "delete?"; a second click within three seconds moves the session's log, and the logs of any subagents it started, to the desktop Trash. Nothing is erased: the file manager's Trash can restore it. A session open in a cockpit tab keeps writing to its log, so its bin is greyed out until that tab is closed (hover text "Open in a terminal tab; close it there to delete").

## Adding your own

The **+** at the end of the launcher row adds a launcher of your own. Give it a name (lowercase letters, digits, `-` and `_`, starting with a letter) and a command. The command is saved once to `surface/user_terminals.toml` and never changes afterwards; to change it, remove the launcher with its **×** and add it again. The **×** turns red on hover, and the first click arms it (it then reads in capitals) so that a second click removes the launcher. Only launchers you added have a **×**; the shipped ones are edited by hand in `terminals.toml`.

The command is split into words the way a shell would, quotes included, but it is not run by a shell. A `~` at the start of a word is expanded to your home directory, but pipes, `&&` and `$VARIABLES` do not work unless you write the shell yourself: `sh -c 'git log --oneline | head -20'`.

Because a finished program's output stays on screen, a custom launcher is also a way to show a static page in a cockpit tab:

- `bat --paging=always ~/notes/today.md` for a document you can scroll;
- `sh -c 'cat ~/notes/cheatsheet.txt'` for text that should just sit there;
- `watch -n 60 df -h` for something that refreshes itself.

A static page reopens after a reboot like any other tab, and re-reads its file when it does.

## After a restart or a reboot

tmux sessions survive the page but not a reboot or a logout. So the cockpit also writes down every open tab, one file per box, so the other box never restores this one's tabs. The first time the page opens against an empty tmux server, it starts every recorded tab again, in the directory it was in.

- **Claude Code** tabs come back as the same conversation, resumed where they left off. Claude Code remembers that you trust your home folder for one session only, so a tab started there would stop on its "Is this a project you created or one you trust?" question every time; the cockpit answers "Yes, I trust this folder" for you, in the home folder only. In any other folder the question stays yours, and Claude Code remembers your answer.
- **omp** tabs resume the conversation the tab last reported holding, wherever omp saved it; when it reported none, or that file is gone, they resume the newest conversation in the tab's own folder.
- **Everything else** simply runs its command again.

Both Claude Code's conversations and the record of open tabs are synced between machines, so a tab opened on one box can come back on the other with its history.

That makes a tab the place to leave one focused task for later: start a Claude Code tab, give it the task, and interrupt it with Escape if it should not run yet. The conversation is recorded, and the tab is still there the next day, restart or not, resumed where it stopped. Only **stop** throws it away.

Nothing is restored while any session is still running: a missing tab on a live server is one that finished while nobody watched, and bringing it back would undo that. A tab you stopped is forgotten and never comes back.

An empty server means tmux said that no server is running. When tmux does not answer at all (it timed out, or it failed for another reason), nothing is restored and the tabs wait, because a server may still be alive behind it and starting the tabs again would run every agent twice. The idle shutdown counts such a moment as busy. When the socket file was removed while the server kept running, the cockpit finds that server by its socket and has it recreate the file, so the tabs come back as they were instead of being restarted.

### The one-time move to new tab names

Tabs used to be named with a `hai-` prefix (`hai-claude-1`) on a tmux server called `hai`; they are now named `claude-1` on a server called `cockpit`. After the code update, the tabs already open keep running on the old server, and the cockpit keeps using it. The setup card then says that the open terminals will close once, when every terminal is idle. When you run setup, or setup runs by itself after an update, a background step starts once setup has finished (setup's own tab is one of those that close) and waits until nothing would be cut off: no agent in a tab working on a turn or waiting on your answer, no tab printing output, no Talk turn, coding run or research run in progress, and no setup still running. It looks again every minute. At the first moment all of that is idle, it saves the list of open tabs, stops the cockpit for a moment, ends the old server and starts the cockpit again. If something is still busy six hours later, it gives up, says so in the Activity panel, and the next setup run tries again. When the page reconnects, every tab comes back under its new name, resumed where it was, as after a reboot. An install or update tab is not brought back, so setup never runs twice. The list as it was before the move is kept beside the record of tabs, as `sessions-<hostname>.before-cockpit.json`.

A tab can also redraw itself while everything keeps running. If the terminal drawing on the page stops taking in output for five seconds, the tab replaces it with a fresh one and attaches again: the screen blinks and the session's history is drawn back from tmux.

## When it looks wrong

- **A tab says "… is not installed on this computer".** The launcher's program is not on this computer, or not where the cockpit looks: `~/.bun/bin`, `~/.local/bin`, mise's shims folder, `~/.npm-global/bin` and the system directories. For omp, omp-hai and omp-cloud the tab shows an **Install omp** button (and claude or claude-hai an **Install claude** one): it downloads omp into `~/.local/bin` in the background and shows the progress on the button. Then open the launcher again. For your own launcher, check its command.
- **A tab opens blank and ends at once.** The program started and exited without printing anything. Run the launcher's command in a terminal to see why.
- **omp-hai says "tab sandbox: … this tab has no internet".** pasta, which gives the sandbox its internet, is missing or too old. The tab still works, sandboxed, without the internet. `install.sh` prints the command that installs pasta.
- **omp-hai cannot find a file outside its folder.** The sandbox shows it only the tab's folder and the Pronis installation. Open the tab in the folder it should work in.
- **omp-hai or omp-cloud blocks every tool call.** The engine is down, so the permission gate cannot answer. Start it, or use `omp`.
- **omp-cloud says no model is selected.** Its ChatGPT login has not been done on this computer: run `omp --profile cloud login openai-codex` once.
- **Tabs did not come back after setup's move to the new names.** Open the cockpit page: the tabs come back when it connects. If they still do not, the list from before the move is in `.hai-shared/terminals/sessions-<hostname>.before-cockpit.json`, and the step's log says why, or what it is still waiting for (`journalctl --user -u pronis-terminals-switch`).
- **Tabs did not come back after a reboot.** Restore happens only when the page first opens on an empty tmux server; if something was started before the page was opened, nothing is restored. A tab whose directory exists only on the other box is skipped and tried again next time.

## Technical details

**The terminal.** The code lives in `surface/src/surface/terminal.py` (starts and tracks the programs), `surface/cockpit/terminal.js` (the panel), and three configuration files in `surface/`: `terminals.toml` (the shipped launchers), `user_terminals.toml` (the ones you add) and `terminal.tmux.conf`.

**What each launcher starts.** omp-cloud runs the hooks in your `~/.claude/settings.json` through `machine/policy/omp-hooks`.

**Tabs, and why they survive.** The shared saved list is `.hai-shared/saved-sessions.json`. A list a box kept on its own before that is merged in on its first read and renamed `.migrated`.

**Using a tab.** The window asks for the on-screen keyboard in `surface/window/kde.py`, `show_keyboard`. Text from an on-screen keyboard or another input method is handled in `surface/cockpit/terminal.js`, `softKeys`, rather than by xterm, whose own handling assumes text only lands at the end and repeated parts of each word. The self-compact setting is kept in `~/.claude/self-compact.json`.

**Past sessions.** The **details** button is not shown until `background/observe.py` has written a snapshot.

**After a restart or a reboot.** The recorded tabs are in `.hai-shared/terminals/sessions-<hostname>.json` at the root of the pronis checkout. An omp tab with no conversation to resume uses the newest one in the tab's own folder under `.hai-shared/terminals/`. Claude Code's conversations are in `~/.claude/projects`, and the record of open tabs is that `.hai-shared/terminals/` folder. The idle shutdown counts an unanswered tmux as busy ("terminals"). The socket file is under `/tmp/tmux-<uid>/`, and recreating it is tmux's own remedy, the `USR1` signal. The redraw replaced a freeze: one error in the drawing code used to leave a tab on its last frame, with keystrokes still reaching the session unseen.
