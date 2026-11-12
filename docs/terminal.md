# The terminal

The terminal is the cockpit panel that runs real programs on this machine without leaving the page: a coding agent, a health check, the installer, or a command of your own. Each tab is a full interactive terminal, the same as one opened on the desktop, and it keeps running when you close the page, reload it, or restart the cockpit.

The code lives in `hai-surface/src/hai_surface/terminal.py` (starts and tracks the programs), `hai-surface/cockpit/terminal.js` (the panel), and three configuration files in `hai-surface/`: `terminals.toml` (the shipped launchers), `user_terminals.toml` (the ones you add) and `terminal.tmux.conf`.

## The idea in one paragraph

Anything that can reach the cockpit holds its token, so a terminal that ran whatever text the page sent would turn that token into full control of your account. The page therefore never sends a command. It sends the _name_ of a launcher, and the server starts the one fixed program written down under that name. What you can start is the list of buttons on the panel, and nothing else. Once a program is running you type into it freely: the limit is on which program starts, not on what you do inside it.

## The launchers

The first row of buttons is the list of launchers, in the order `hai-surface/terminals.toml` lists them, with launchers you added yourself after them. Hovering a button shows its full title.

Each of the panel's three rows (the launchers, the directories and the tabs) stays on one line, so a small or up-close terminal keeps its height for the screen. A row with more buttons than fit scrolls sideways: swipe it, or turn the mouse wheel over it. Picking a tab scrolls it into view. The tab row first shrinks its labels, down to about eight letters each, and scrolls only once even that does not fit.

The folder the next launcher starts in is written in the panel's heading, left of self-compact; when the heading runs short of room it is cut from the left, so its last folder stays readable. In the directory row, the folders recent agent sessions ran in are blue and come first, the most used first. In the hai-os folder itself the row opens with folders from anywhere in your home, named by their last part (hover one for its whole path): first your favourite places, then the six folders agents ran in most. Your places are the `"places"` list in `~/.config/hai/favorites.json`, on this computer only, for example `{"places": ["~/Documents/vault", "~"]}`; without it the row shows only the most used. A folder already one click away is not repeated.

- **claude** starts Claude Code as you run it everywhere else: your own install, account and settings. One addition: when it asks permission for something, the same question also appears in the cockpit's approvals, so you can answer from the orb while this tab is out of sight. When the trust dial is on Experimental, it starts without asking permission at all (see [Trust, approvals and spending](trust.md)).
- **claude-hai** starts the same Claude Code with only this project's configuration: none of your personal settings, plugins, MCP servers or global `CLAUDE.md`. Use it to see what an agent knows from the project alone. It is the same account and costs the same as `claude`.
- **omp** starts the omp coding agent exactly as you have it configured, with your own models and keys. Nothing it does passes through this system.
- **omp-hai** starts omp with its model traffic routed through hai-context, so every turn is counted, redacted and logged like any other model call, and every tool call is checked against the permission gate first. It needs the engine running; if the gate cannot be reached, the tool call is blocked rather than allowed. Its model is the one your inference box runs (a Tiiny), whether the box is plugged into this computer or into another of yours on the tailnet, and this computer's own model when no box runs one; the choice is made per request and remembered for 30 seconds. It can search and read the memoryfield, the shared notes every agent here consults, but it cannot write a page there: whether its small local model may is still your decision to make.
- **omp-cloud** starts omp on your ChatGPT subscription, going straight to OpenAI: nothing passes through hai-context, and the plan's own limits are what it spends. It offers no Claude models. omp's own Claude login pretends to be Claude Code, and the one bridge that drives the real Claude Code rewrites its requests under your Claude login; both come too close to what Anthropic's terms bar for a subscription, so use **claude** for Claude. It reads your `~/.claude` setup (your `CLAUDE.md`, skills, commands and MCP servers) and your `~/.codex` one, but not Claude Code's permissions. It runs the hooks in your `~/.claude/settings.json` through `machine/policy/omp-hooks`, but not the ones a plugin brings in its own `hooks.json`; a rule that loads when code is touched arrives with the first command or edit that touches a code file, not when one is read, and the reminders that depend on the conversation's length (to store what it learned, to compact itself) never come, because omp's conversation file is not shaped like Claude Code's. An MCP server that signs in with a login Claude Code holds (Leexi, for example, or a plugin's server whose key Claude Code fills in) fails to connect there, and omp lists it as failed when the tab starts. Every tool call goes through the same permission gate as omp-hai, so it needs the engine running, and its approvals are labelled omp-cloud. It keeps its own login, model pick and conversations, apart from your plain `omp`. Its ChatGPT login is a step you take once on each computer, in any terminal: `omp --profile cloud login openai-codex`, which opens your browser. Pick the model with `/model` inside the tab; the choice is kept for the next tab.
- **doctor**, **status** and **smoke** run a check once and stop: what every part reports about itself, which services are up, and one end-to-end test. Their output stays on screen after they finish.
- **install** re-runs the installer, the same script you would run by hand. The setup banner sends you here when the machine is not fully set up.
- **openjarvis** starts the engine if it is down and opens OpenJarvis's own page in your browser. The page looks like the app your guests use, with the same defaults, but with the advanced pages (Agents and Cockpit) shown from the start; Settings → "Show advanced pages" hides them. It runs on your own engine and model, signed in with the cockpit's key, which the address carries once and the page then removes. Chats there add to your long-term memory, as the cockpit's own chat does; on a computer set up before this, the setup card offers that line once. The first open builds the page, and so does any open after the OpenJarvis interface's code changed, so the page never lags the engine; a build takes about a minute and shows in the tab.
- **shell** is a plain login shell. It appears only when the cockpit's server was started with `HAI_TERMINAL_SHELL=1`, because a shell runs every command the moment it arrives, with nothing asking you first. The same rule applies to a custom launcher: `bash` or `zsh` on its own is refused without that variable, while `sh -c '...'` with a fixed command is fine.

The second row picks the directory the next launcher starts in: the current path, a button to go up, and one button per folder below it. It cannot leave your home directory. A folder drawn in the accent colour is one your recent coding-agent sessions (the newest 200 Claude Code and oh-my-pi conversations) ran in or below; its border is tinted as well, and hovering it says how many sessions. The counts refresh every five minutes.

The grey chip beside the panel's heading says what the terminal last did. It reads **idle** or "pick a launcher" before anything is chosen, "running" and the launcher's name when a launcher starts, "attached" and the tab's name when you return to a tab, and "exited" with the exit code when a program ends. A refusal or a connection problem (the gateway closing the terminal, or not being reachable) shows there as the error text. When the heading runs short of room, the folder path shrinks first, then this chip, which ends in "…" and shows the whole line when you hover it. While a tab is running or attached, hovering the chip says what that launcher is (for example "Claude Code — the agent this is built with") and how to work with the tab; self-compact, the **⛶** and the **?** always stay in view.

## Tabs, and why they survive

Every launcher you start opens a tab in the third row, and any number can run at once. Click a tab to switch to it, or, while a terminal has the keyboard, press **Ctrl+1** to **Ctrl+9** for the first nine tabs in the row; the others keep running in the background. Anywhere else on the page the same chord opens that page of the cockpit (Home, Setup and so on, in the order of the page buttons). Both go by the key's place on the keyboard, so the top row works on an AZERTY layout without Shift.

A tab is a tmux session on a private tmux server that belongs to the cockpit, not to the page. Closing the page, reloading it or losing the connection only detaches from the session. The program inside keeps running, and the tab reappears with its scrollback the next time the page opens.

Ending a tab is always a deliberate act: the **stop** button at the end of the tab row ends the one on screen, and it is the only way to end one. It takes two clicks: the first turns the button red, the second ends the tab. It also turns red when you hover it. A program that exits on its own leaves its last screen in place, marked **done**, until you stop the tab.

Left of **stop**, the **save** button keeps the tab's conversation for later. One click marks the session saved and the button reads **saved**, highlighted; another click unsaves it. Saving never stops the tab. A saved session carries a small star before its title in **Past sessions**, and the panel's **saved** order lists it however old it is. Both boxes share one saved list (`.hai-shared/saved-sessions.json`, carried by Syncthing like the sessions themselves), so a session saved on one box shows its star on the other once the folder has synced; saving on both boxes in the same moment leaves a Syncthing conflict copy rather than a merge. A list a box kept on its own before that is merged in on its first read and renamed `.migrated`. Only an agent's tab (Claude Code, oh-my-pi) has a conversation to save; on a plain shell the button is greyed out. Both stay at the row's right end while the tabs scroll beside them.

A tab's label shows what the program inside says it is doing (Claude Code writes its current task there), and a marker for agents: **working**, **waiting** for you, or **done**. A notification about a waiting agent opens the cockpit straight on that tab.

The marker is a small dot before the label, and it comes from the agent's own hooks. A tab with no state has no dot.

- **Violet** is working. A turn that ends while a background subagent is still running stays violet; the tab turns done when the last subagent stops. A conversation being compacted is violet too, even after its turn ended; when the compaction ends, the tab goes back to the dot it had, so a finish you already looked at stays dim.
- **Amber with a glow** is waiting for you. It is the only dot that glows, because it is the only state that wants you.
- **Green** is done. Once you have looked at the tab, the green dims, so the bright green dots left on the row are the finished agents you have not yet read. The cockpit remembers which finish you saw in the browser, so a reload does not light every tab again.
- **Pale green with a ring** is done, but a command the agent started is still running in the background, such as a test suite. It never dims; once the command ends, the dot turns into the plain green of a finished tab.

The tab you are on is drawn in the accent colour with a teal tint. A label longer than 28 characters is cut short; hovering the tab shows the whole of it as the tab's name, its title, the task, its state, and "command running" when a background command is still going, separated by dashes.

## After a restart or a reboot

tmux sessions survive the page but not a reboot or a logout. So the cockpit also writes down every open tab in `.hai-shared/terminals/sessions-<hostname>.json` at the root of the hai-os checkout, one file per box, so the other box never restores this one's tabs. The first time the page opens against an empty tmux server, it starts every recorded tab again, in the directory it was in.

- **Claude Code** tabs come back as the same conversation, resumed where they left off.
- **omp** tabs resume the conversation the tab last reported holding, wherever omp saved it; when it reported none, or that file is gone, they resume the newest conversation in the tab's own folder under `.hai-shared/terminals/`.
- **Everything else** simply runs its command again.

Nothing is restored while any session is still running: a missing tab on a live server is one that finished while nobody watched, and bringing it back would undo that. A tab you stopped is forgotten and never comes back.

That makes a tab the place to leave one focused task for later: start a Claude Code tab, give it the task, and interrupt it with Escape if it should not run yet. The conversation is recorded, and the tab is still there the next day, restart or not, resumed where it stopped. Only **stop** throws it away.

A tab can also redraw itself while everything keeps running. If the terminal drawing on the page stops taking in output for five seconds, the tab replaces it with a fresh one and attaches again: the screen blinks and the session's history is drawn back from tmux. Until that existed, one error in the drawing code froze a tab on its last frame, with keystrokes still reaching the session unseen.

Both Claude Code's conversations (`~/.claude/projects`) and this folder are synced between machines, so a tab opened on one box can come back on the other with its history.

## Adding your own

The **+** at the end of the launcher row adds a launcher of your own. Give it a name (lowercase letters, digits, `-` and `_`, starting with a letter) and a command. The command is saved once to `hai-surface/user_terminals.toml` and never changes afterwards; to change it, remove the launcher with its **×** and add it again. The **×** turns red on hover, and the first click arms it (it then reads in capitals) so that a second click removes the launcher. Only launchers you added have a **×**; the shipped ones are edited by hand in `terminals.toml`.

The command is split into words the way a shell would, quotes included, but it is not run by a shell. A `~` at the start of a word is expanded to your home directory, but pipes, `&&` and `$VARIABLES` do not work unless you write the shell yourself: `sh -c 'git log --oneline | head -20'`.

Because a finished program's output stays on screen, a custom launcher is also a way to show a static page in a cockpit tab:

- `bat --paging=always ~/notes/today.md` for a document you can scroll;
- `sh -c 'cat ~/notes/cheatsheet.txt'` for text that should just sit there;
- `watch -n 60 df -h` for something that refreshes itself.

A static page reopens after a reboot like any other tab, and re-reads its file when it does.

## Using a tab

- **Scrolling.** The mouse wheel scrolls the tab's history; in a program that handles the mouse itself, such as Claude Code or `less`, it scrolls that program instead. Any key returns to the prompt.
- **Copying.** Drag to select; releasing the button copies the selection to your clipboard.
- **A new line without sending.** **Shift+Enter** or **Ctrl+Enter** starts a new line in what you are typing instead of sending it. Both type a line feed, the same as Ctrl+J, which Claude Code and omp read as a new line.
- **Pasting an image.** Pasting an image from the clipboard saves it and types its file path into the tab, which is how you hand a screenshot to an agent.
- **When Claude Code compacts itself.** Right of the folder, the heading reads **self-compact** and a number in thousands of tokens, 170 to start with. Once a Claude Code conversation grows past that many tokens, the end of its turn is held until the agent has stored what it learned and queued its own compaction. Type another number and press Enter to move the threshold. Click the word **self-compact** to switch this off: the word is struck through and the number greys out until you click the word again. The setting applies to every Claude Code session on both boxes, including ones started outside the cockpit, and is kept in `~/.claude/self-compact.json`.
- **Which agent an ask opens.** Right of **self-compact** and left of the **⛶**, the menu after **ask with** names the agent that opens when you double-click an HAI OS notice to ask about it: Claude Code to start with, and every launcher that can be handed text, such as **omp-cloud**. It appears once the gateway has said which launchers can, and each browser keeps its own pick. With an omp agent the question arrives typed into its input box, unsent: read it, change it, and press Enter yourself. A pick that is no longer offered falls back to Claude Code.
- **Hiding the launchers and folders.** The small arrow right of the grey chip folds the launcher row and the folder row away, so the terminal gets their height; the tab row stays. Click it again to bring them back. Each window remembers whether you left them folded.
- **Up close.** The **⛶** button at the right end of the panel's heading, beside the **?**, lifts the terminal out of the page into a large floating window over the cockpit. Drag its heading to move it, and drag the striped corner at its bottom right to resize it; it stays inside the cockpit. Each time it opens, it fills the cockpit with a small margin, whatever size you left it at before. Press **⛶** again to put it back in its panel.
- **No tmux shortcuts.** Every tmux key, including Ctrl-b, is switched off on purpose: one of them opens a new window with a plain shell, which would get around the launcher list. Every key you press goes to the program.

## Past sessions

The **Past sessions** panel lists the conversations Claude Code and oh-my-pi have saved on this box, and clicking one opens it to read. They are ordered by when each was last used, the time shown on its row. The **by use** button in the heading cycles through three orders. **by start** orders them by when each began, so a session resumed days later sits at the top in one view and where it was started in the other. **saved** lists only the sessions saved with a terminal tab's **save** button or a row's ☆ (resume one with its ▶), by when each was last used and however old it is. A third click goes back to **by use**. Both times are read from the session's own records, not the file's modification time, which Claude Code keeps bumping on an open session hours after its last turn. The number in the heading is how many are shown: 50 by default. Click it to show the newest 100, and click again to go back to 50. A star before a row's title marks a saved session in every order. Older sessions are still on disk; the list stops at those two lengths so it opens quickly. Claude Code itself deletes a session 30 days after it was last used, unless `cleanupPeriodDays` in `~/.claude/settings.json` says otherwise.

Each row shows the session's title (or "(untitled session)" when it has none), a chip naming the agent (**claude-code**) or, for an oh-my-pi session, the launcher that resumes it (**omp**, **omp-hai**, **omp-cloud**), the project's short name (the last two folders of its path), and when it was last used as a number of minutes, hours or days ago. An empty list reads "No coding-agent sessions found", with a note that Claude Code and oh-my-pi write one log per session.

oh-my-pi sessions are gathered from its own folder, from each omp profile's (`~/.omp/profiles/<name>/`), and from each cockpit tab's folder; a session found in two of them shows once. A profile no launcher starts has its rows' ▶ greyed out (hover text "No launcher passes this session's profile").

A session that started subagents, Claude Code's or oh-my-pi's, has a caret before its row, **▸ 3** when folded and **▾ 3** when open; hovering it says "3 subagents — show" or "hide". Opened, the subagents sit under their session as indented rows with a teal line on the left, each with a chip for its kind in place of the agent's name. Clicking one reads it like any other session.

Each row ends with three buttons: ▶, ☆ and the bin. The ☆ saves the session for later (hover text "Save for later"); a saved session shows a filled ★ instead (hover text "Saved; click to unsave"), and clicking it unsaves the session. It is the same saved list as the terminal tab's **save** button.

The bin at the right of a session deletes it. Its hover text is "Move this session to the Trash", and the bin turns red under the pointer. The first click arms it and the button reads "delete?"; a second click within three seconds moves the session's log, and the logs of any subagents it started, to the desktop Trash. Nothing is erased: the file manager's Trash can restore it. A session open in a cockpit tab keeps writing to its log, so its bin is greyed out until that tab is closed (hover text "Open in a terminal tab; close it there to delete").

The **▶**, first of the three, turns teal under the pointer and (hover text "Resume this session in a terminal") opens a new terminal tab in the session's own directory and resumes that conversation (Claude Code by its id, oh-my-pi by its file). A session from a directory outside your home starts in your home instead, and Claude Code will not find it there. When the session is already open in a tab, the button reads **↗** instead (hover text "Go to the tab this session is open in") and takes you to that tab rather than resuming the conversation a second time. Claude Code and oh-my-pi tabs both report which conversation they hold, so the **↗** and the greyed bin work for either.

## When it looks wrong

- **A tab says "… is not installed on this computer".** The launcher's program is not on this computer, or not where the cockpit looks: `~/.bun/bin`, `~/.local/bin`, mise's shims folder, `~/.npm-global/bin` and the system directories. For omp, omp-hai and omp-cloud the tab shows an **Install omp** button: it ticks oh-my-pi among the companion apps on the setup card, keeping the ones already ticked, and opens the companions tab, which downloads omp into `~/.local/bin`. Then open the launcher again. For your own launcher, check its command.
- **A tab opens blank and ends at once.** The program started and exited without printing anything. Run the launcher's command in a terminal to see why.
- **omp-hai or omp-cloud blocks every tool call.** The engine is down, so the permission gate cannot answer. Start it, or use `omp`.
- **omp-cloud says no model is selected.** Its ChatGPT login has not been done on this computer: run `omp --profile cloud login openai-codex` once.
- **Tabs did not come back after a reboot.** Restore happens only when the page first opens on an empty tmux server; if something was started before the page was opened, nothing is restored. A tab whose directory exists only on the other box is skipped and tried again next time.
