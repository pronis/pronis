# Talk

The Talk panel is where you write to the box and read its answers. It sits on the Cockpit page. Speaking to the orb lands in the same conversation, so the panel always shows what was said, whichever way it was said.

The code lives in `hai-surface`: `cockpit/talk.js` (the list of past talks), `cockpit/app.js` (the conversation itself) and `src/hai_surface/talks.py` (where past talks are kept).

## One conversation at a time, the others kept

The panel is laid out like the Research page. Past talks are listed on the left, the one most recently answered first, each named after the first thing you said in it. Opening a talk does not move it in the list: only a new reply does. The conversation you are having is on the right: your messages in teal on the right, the box's answers in grey boxes on the left. Until its first words arrive, an answer's box shows three dots filling in, so a question being worked on never looks like an empty box. An answer is drawn as formatted text while it is still being written: bold, lists, headings, code, tables and links (a link opens in your browser; only web and Obsidian links are made clickable). Each past talk shows when it was last answered: the time alone for today, "Yesterday" and the time, otherwise the day and month, with the year only when it is not this one.

- **New talk** puts the current conversation away and starts an empty one. The model answering you sees only the messages of the conversation on screen, so a new talk is also a fresh start for it.
- **Clicking a past talk** brings it back. Writing in it carries on from where it stopped; the model is handed its earlier messages again.
- **The × in a past talk's top-right corner** (shown while the pointer is over the row) deletes it in two clicks: the first turns it red, the second moves the talk's file to the desktop Trash, where the file manager can put it back. Three seconds without the second click and it goes back to grey. The conversation on screen has no ×; open another one first.

While the model reads the conversation before its first word, the empty answer bubble says how far it has got, as "Reading the conversation… 33%". On a local model a long talk can take minutes to read, and this line replaces the dots until the first word or tool line arrives. A model that does not report its reading shows only the dots.

A research run keeps going after the answer that started it has ended. When it ends, whether finished, failed or stopped, one centred line appears in the talk that started it and stays in that talk's file, even if another talk is on screen by then. The line is for you: the model is never sent it. A failure names its reason, except for a private research run, whose talk line says only that it ended and points to the Research panel, because talks reach your other box and an error could quote the vault. A run you start from the Research panel adds no line to any talk.

When the model uses a tool while answering (a search, a research run, a status check), the conversation shows it as a small line at the point in the answer where the tool ran: above the answer when the model calls it before writing, and between two parts of the answer when the model has started writing, called the tool, and gone on. The line holds the tool's name, what it was asked (cut to one line), and "running" until the tool answers, then "done". Click the line (its ▸ turns to ▾) to read what the tool returned. These lines are for you to see what happened; they are not handed back to the model with the conversation. They are kept with the answer in the talk's file, so they come back when you reload the page, even in the middle of an answer, and when you reopen a past talk. Each keeps up to 4,000 characters of what the tool returned, so a talk's file grows with its tools and, when two boxes share their talks, those results travel to the other box too. Talks from before this keep no lines, and talks from before 11 November 2026 show all of an answer's lines above it, as they do not record where in the answer each tool ran.

The highlighted row (teal outline and tint) is the conversation on screen; clicking it does nothing. A small pulsing teal dot marks the talk that is answering, which during an answer may not be the one on screen. A talk you have just started is always listed, on top, as **New talk** until you say something, then under your first words, and it moves with each reply. While a reply is being written you can open any other talk to read it. The answer goes on in its own talk, Stop still works, and clicking that talk shows the reply where it has got to. When the answer ends with another talk on screen, that talk takes over, so what you send always lands in the talk you are looking at. Only **New talk** waits until the answer ends.

Switching is the box's, not one window's: a second cockpit follows the conversation you open. The orb does not yet: it hands the model its own list of what you said to it, which a switch leaves as it was.

## The box you write in

Under the conversation is the compose box, one framed box with a teal edge while you type in it. On top is the text field ("Message hai…"), which grows with what you write up to a few lines and then scrolls (it never scrolls sideways, and shows no scroll bar until it is full, at any zoom); Enter sends and Shift+Enter starts a new line. Under it are five buttons: the three switches on the left, Talk and Send on the right (on a narrow panel, Talk and Send move to a row of their own).

- **The mode switch**, which reads **agent** or **one completion**. In agent mode the model has its tools and memory, and approval cards apply. In one completion mode it gives a single answer with no tools. Clicking switches between the two (hover text explains both). When the model picked in the header can only complete, the switch is greyed and its hover text reads "This model answers in one completion only for now".
- **think** lets the local model think before it answers, in this panel and by voice. It is off by default; pressed, it stays on (lit) until you press it again, and each answer takes several times longer. While the model thinks, its reasoning is written into the thread as it comes, one open line per step, which folds away when that step ends; it stays with the answer in the talk file, like the tool lines. It changes only the local model, so it is greyed while the header has another model picked. If thinking ever uses up the answer and leaves it empty, the box asks the model once more without thinking, so you still get a reply.
- **speak** reads replies aloud on this box, whether you typed or spoke the question. It is on (lit) by default; pressed off, replies stay text only. The next sentence is prepared while one is being spoken, so a reply runs on without a pause between sentences; turning speak off mid-reply lets the sentence already prepared finish and quiets the rest. The setting survives a restart. On a box set never to speak (`HAI_SURFACE_SPEAK=0`) it is greyed.
- **Talk** is the microphone: press it and speak, and it reads **Stop** while it listens; press it again (or F10) and what was heard is sent as your message.
- **transcribe on tiiny** is a row in the header model menu, not a button here (named after your own box, shown only when one has its key stored): ticked, your words go to your own box over its cable instead of being transcribed on the laptop, which takes about 1.5 seconds and handles French. If the box is away or locked, the laptop transcribes as before, so nothing is lost. It is off by default and the setting survives a restart.
- **Send** (tinted teal) sends the text. While the model is answering it reads **Stop**: pressing it ends the answer. Enter does nothing during an answer, so what you are typing stays in the box for the next turn.
- **Stop research** appears beside it while a research run is going, which can outlast the answer that started it by minutes. It ends the run and leaves no page.

## Stopping an answer

Stop ends everything the answer started: the model call, a tool that is running, a code or learn run, and a research run it asked for during this answer. The answer's bubble keeps whatever was written and is marked "stopped", any tool line that was still running reads "stopped" too, and both stay that way when you reload or reopen the talk. Nothing from a stopped answer goes into long-term memory.

The model still sees the words already written when you send your next message, so you can say "go on" or correct it. An answer stopped before its first word leaves nothing behind for the model.

Some things cannot be taken back or cut:

- A web search cannot be cut. It ends by itself within 30 seconds and its result is dropped.
- A fact the model saved with `remember` before you pressed Stop stays saved.
- A code or learn run can be stopped only while its answer is open. Once the answer has ended, Stop no longer reaches it.
- A tab opened on a cockpit launcher is not a run Stop can cut: close it in the Terminal panel.
- A research call that lands in the instant after you press Stop is not cut. **Stop research** still ends it.

Before anything has been said, the conversation reads "Nothing said yet." (the page shows that line first, and the box then adds "Type below, or press Talk and speak."), and the list of past talks reads "Looking for past talks…" until the box answers, then shows at least the conversation on screen.

## What the model knows about the box

In agent mode the model can answer three kinds of question about HAI OS and your day, each with one lookup.

- **How something works** ("what is the Trust panel for?", "how does omp work here?"): before every answer, without being asked, the box looks up the HAI OS pages (the `?` pages, guides and handbook under `docs/`, the ones you can open) and hands the model the three sections that best match your words, each named by page and heading. The model is told to answer from those pages rather than from what it learned in training, and to name the page. When the sections do not answer fully, it calls its `docs` tool to search again or to read one page whole. The lookup reads the pages as they are on disk, so an edited page counts from the next question. It matches words, not meaning: a question whose words are in most pages ("how do I change the model?") can bring back the wrong sections, and the model then has to look again. A question that shares no real words with any page gets no sections.
- **What it runs on** ("what model are you?", "are you running locally?"): each turn, the box that routes the request adds one line to the end of the model's instructions naming the model that will answer and where it runs: this computer (by the name of the model file it loaded), an AI box on your network, another of your computers, a computer a friend lends you, or a cloud service, in which case the line also says the conversation leaves your computers and is paid for. The model answers from that line rather than guessing. Only Talk's own chat gets it; background jobs do not.
- **How the box is doing** ("are there updates?", "is anything broken?", "did my other computer's changes arrive?"): it calls `system_status`, which runs the doctor (a few seconds; its checks only read, and one of them starts each agent tab's program, Claude Code and omp, with `--version`) and reads what is on disk now: commits waiting to arrive or not yet pushed, parts still running old code, parts the doctor finds broken, setup steps not done, and, only when another box shares its state with this one, when that box last reported. The answer is a few lines, problems first. A broken part is only named; the model asks the tool again, for that one part, when it needs the doctor's reason. Nothing from the tool stays in the conversation: the next turn carries only the replies themselves.
- **What your day holds** ("what is my planning today?", "what is on my agenda?", "what tasks are due?", "am I free this afternoon?"): it calls `today`, which reads what the Morning page shows: today's calendar events with time and place, the tasks dated today or earlier from your task file, the morning's direction when the day's brief is already written, and the planning files named in `HAI_BRIEF_FILES`, each cut to the same length the brief uses. It can ask for up to seven days at once. A source it could not read is named under "Not read", never shown as an empty day, and a box with no Thunderbird, no task file or no calendar says so. Event text comes from whoever sent the invite, so the engine treats this answer as outside content, like a web page: the model reports it and never obeys it, and `remember` waits for your approval afterwards.

When you tell it something is broken ("my omp tab won't open", "the agenda is empty"), it is told not to guess. It calls `system_status` first, and again for any part that is down, to read the doctor's reason. If that and the pages explain it, it says what is wrong and what to do. If they do not, it offers to find the cause with its `code` tool: a local runner (the coding lane, or an omp tab that goes through hai-context) whose task is to find why it fails and report it, changing nothing. You approve it on the card, as every `code` start. A fix, or a change to the interface, is work for a stronger model: it proposes a cloud runner (Claude Code, or omp-cloud) with the fix as its task and starts it only once you agree. An omp tab's report stays in its tab; Talk does not read it back, so tell Talk what it found if you want its view.

The model only reports. It never restarts or updates anything itself: for parts running old code it points you to the circular-arrow button in the header ("Restart what changed and reload"), and for a missing step to the setup card.

In agent mode the model is told today's date with each request. When it has spent every step it is allowed on tools without answering, it is asked once more, with no tools on offer, to answer from what the tools returned and to say what it could not find. If that also fails you see the bare "Maximum turns reached" notice.

The local model sometimes writes a tool call out as text instead of making it, about once in a hundred calls. hai-context, which every local answer passes through, spots a reply that is nothing but such a call to a tool the model was offered, and turns it back into the call, so the tool runs and you never see the raw text. Its record keeps what the model actually wrote.

The rulebook it reads is the composed one in `~/.openjarvis/personas/owner/`, which a fresh install points the engine at. A box installed earlier is offered the switch on the setup card, as "persona".

## Starting coding work

In agent mode the model can start coding work with its `code` tool, on the runner it judges fits the task. Every start asks you first: an approval card appears in the cockpit showing the runner, the folder and the whole task, and nothing starts until you approve it. The card is there so you see the box doing something that makes sense, so read the task on it; it is not a fence round what the work may do afterwards. Neither the dial nor an earlier "always allow" answers it, only the cockpit can approve it, and it offers no "always".

There are two kinds of runner.

- **The coding lane** (`lane`, used when the model names no runner) cuts a worktree from the folder's repository on its own branch and works through the steps one level at a time, grading each before the next, then notifies you when it is done. The folder must be inside a git repository, and one run goes at a time.
- **A cockpit launcher** (Claude Code, omp and the other agents the Terminal panel can start with a question) opens a terminal tab in the folder itself, whose agent starts working on the task at once. You can watch it in the Terminal panel and talk to it like any tab you opened yourself. It is the same tab your own click would open, with the same flags for the current dial, so a Claude Code tab at the experimental dial runs without asking for permissions, as it does from the button. When there are several steps they reach the agent as one message ("Do these steps in order: 1. … 2. …"). The task is not stored with the tab, so a restart of the box reopens the agent without sending it again. A launcher added to the Terminal panel later joins the choices on its own.

If the cockpit refuses the start (a folder outside your home directory, a launcher that does not take a task), the model is told why and which runners are allowed, and no tab opens. If the list of launchers cannot be read, the model is offered the lane alone.

The task text comes from the model, which also reads web pages and mail, so a page could try to slip an instruction into a task. Reading the card before you approve it is the check.

## Where talks are kept

Each conversation is one file, `<id>.json`, written when you send a message and again when the reply ends, so a restart while the model is still answering keeps your question. The folder is `.hai-shared/talks/` in the composition root, which Syncthing carries, so each box lists the other box's talks too; the surface unit sets it through `HAI_TALKS_DIR`. Without that setting the folder is `~/.local/state/hai/talks/` and nothing leaves the box. Talks saved there before the setting was added move into the shared folder the first time the surface reads it. A conversation with nothing said in it is never written. Deleting a file removes that talk from the list, on both boxes.

If you continue the same talk on both boxes before Syncthing has carried the last exchange across, Syncthing keeps one version and saves the other as a `.sync-conflict-` copy beside it. The list ignores those copies, so that exchange is missing from the list until you merge it by hand.

When the box restarts it starts a new conversation; the one before is in the list. Only the cockpit can read or switch talks: a coding agent connected to the same gateway is refused.
