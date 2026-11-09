# The Morning page

The Morning page is the first page of the cockpit. It has two halves. Before the evening it is a start to the day: the time, a greeting, the night's mail, today's calendar, a few lines of direction and a box for your objective. From 17:00 until 04:00 it turns into an end to the day: what the day held, a short reflection, a journal entry for your vault, and a review of what the machine learned about you.

Almost everything on it is read from files already on this computer, and nothing it reads leaves the machine: the only model it asks is the local one. The one exception is mail you connect to the engine (below), which the engine fetches from your mail server with the app password you gave it.

The code lives in `hai-surface`: `src/hai_surface/morning.py` (mail, with `sources.engine_mail` and `sources.connect_mail` for the engine's accounts), `agenda.py` (calendar and tasks), `brief.py` (the model's texts), `day.py` (the day and the journal), `facts.py` (the memory review), and `cockpit/morning.js` for the page. The decision behind it is D.70 in `DECISIONS.md`.

## The idea in one paragraph

A morning that starts in a mail client or a browser starts on someone else's agenda. This page shows one screen of what matters, in order, then gets out of the way. The evening half closes the loop: the machine already recorded what you did, so you only add what it cannot know, in a few lines, and it keeps them in your journal.

## In the morning

| Panel | What it shows | Where it comes from |
| --- | --- | --- |
| **Today** | the clock inside a ring that moves with the music, a greeting, one line about the night's mail, and three to six sentences of direction for the day with a quote | the greeting's name is `HAI_OWNER_NAME` in `~/.config/hai/surface.env`; the direction is written by the local model from your own notes (`HAI_BRIEF_FILES`), yesterday's work, what you wrote in yesterday's journal and the tasks due; it is told the day, and on a weekend day (Saturday and Sunday, or the ISO weekday numbers in `HAI_WEEKEND_DAYS`) it leads with rest and names work only if you set it for that day |
| **Mail** | above the mail, **Waiting on you**: up to eight conversations in the [Inbox](inbox.md) you have not answered, oldest first, a click opening that card; then the newest messages of each inbox since last night: the ones the model thinks matter first, then the more personal and urgent before the rest (see below) | the mail accounts connected to the engine, read live; then Thunderbird's offline copy for every other account, read only (see below) |
| **Agenda** | today's calendar events and the tasks dated today or earlier; under them, events found for you to accept or refuse, and the accepted ones still to come | Thunderbird's calendar cache and the iCal calendars added under the panel's **Calendars** line (the **+** takes a name and an address; **×** removes one in two clicks; it also lists each connected mailbox at a provider with a calendar (GMX, web.de, iCloud, Fastmail) not added yet, and **Add its calendar** shows that mailbox's calendars with the mailbox's own login, so no password is asked; [how](prospects.md#calendars-kept-in-hai-os-itself)), and the open `- [ ]` lines dated `@YYYY-MM-DD` in the file named by `HAI_TASKS_FILE`; the suggestions come from the `prospect-event` job ([prospecting](prospects.md)) |

A section that could not be read (the calendar, the mail) shows why in its place, as a short dim line, instead of staying blank; the other sections still draw.

Click an event in the Agenda, or focus it and press Enter, to open its details: the time and calendar, the place or meeting link, who organizes it, your answer ("Not answered yet", "Accepted", "Tentative" or "Declined") and the description as plain text. A (?) after a title means you have not answered that invitation yet. Events read from Thunderbird show the place, link and description but not the organizer or your answer.

### The Today tile in the snapshot

A second tile also titled **Today** sits in the cockpit's status grid, apart from the greeting above. It shows how much of the last day the machine saw you at work: a line such as "7 of the last 24 hours tracked", then the apps you spent the most minutes in, and a line when both of your machines contributed. The hours come from ActivityWatch, which the senses lane reads. When ActivityWatch has recorded nothing, the tile says so and names the unit that feeds it, `hai-senses-activitywatch.service`, to start. Movement in your vault is a separate tile, described under [Memory](memory.md).

### Where the mail comes from

The panel reads two places, and shows every account it finds in either:

1. **The accounts connected to the engine.** These are the inboxes you added in OpenJarvis's own Data Sources page ("Email (IMAP)" or "Gmail (IMAP)"), or with the **+** in this panel's heading. The engine logs in to each one over IMAP with the address and app password you gave it, and hands the page the headers of the newest twelve messages, never their bodies. The page asks again at most every four minutes. An account whose login is refused, because the app password was revoked for example, is named under the list; add it again with a new password and it replaces the old one.
2. **Thunderbird's offline copy**, for every account the engine does not already hold. Thunderbird must keep the account's messages on this computer ("Keep messages for this account on this computer" under the account's Synchronization & Storage), and the mail is as fresh as Thunderbird's last fetch.

The **+** in the heading stays there in the evening too, as does the agenda's calendar **+**: an account can be added at any hour. It opens a form that takes an address, an app password and, if your provider is not a well-known one, its IMAP server. For an address at GMX, web.de, iCloud or Fastmail it also offers **Also show this account's calendar** (ticked by default): once the mailbox is connected, its calendar joins the Agenda too. Gmail, Outlook, iCloud, Yahoo, Fastmail, GMX and a few others are recognised from the address; otherwise the server is guessed as `imap.` followed by the address's domain. Most providers ask for an app password rather than your normal one (for Gmail: Google Account, Security, App passwords). The engine checks the login before it stores anything, keeps the password in its own credentials file under `~/.openjarvis/connectors/`, readable by you alone, and then copies the whole inbox into its knowledge store, the same as when you connect an account from its Data Sources page. From then on your agents can search that mail; anything they read from it counts as external content, which the approval rules treat with more care.

Only the cockpit may read this mail or add an account: a coding agent running in a terminal holds its own key to the same services and is refused both.

### How the mail is ordered

The mail panel lists the messages in up to three groups. **Important** comes first: the local model reads the sender and subject of the newest fourteen messages and picks at most four that a person would want to see first. It runs again only when new mail arrives, and until it has answered the group is absent. **Since last night** and **Earlier** follow. Inside each, mail you have not opened yet comes first, then the more personal and urgent. A message you have read is dimmed, and the line under the greeting says how many of the night's messages are still unread. How personal a message is:

1. a person writing to you, alone or with up to three people;
2. a thread sent to more people than that;
3. mailing lists, newsletters, promotions and automatic mail, recognised by the headers they carry (an unsubscribe link, a list name, a "no-reply" sender).

A message is urgent when its sender marked it high priority, or when its subject asks for haste: "urgent", "deadline", "overdue", "action required", "security alert", "due today", or in French "rappel", "échéance", "dernier avis". An urgent message moves up one step, so an urgent mail from a person comes first, and an urgent thread sits with the mail written to you.

Whether you read a message comes from Thunderbird's own index of the folder (the `INBOX.msf` file beside the mail), which Thunderbird updates when you open a message. Nothing needs setting up. A message read on your phone shows as read once Thunderbird has synced the account again. For an account connected to the engine, the mail server itself says which messages were read, so a message read on any device shows as read the next time the page asks (every four minutes at most). Reading it this way never marks anything read.

Both ratings are read off the message's headers and subject alone, with no model and without opening the message, so they work even when the model is off. The model is also shown them, and told to put urgent mail written to you directly first. A sender can lie in its headers and subjects, so the ratings only change the order: no message is ever hidden because of them.

The music plays from the cockpit's header: the play button sits in the row of buttons at the top right, with the track name and a volume slider under it. The page asks you to press it the first time you open it before noon, because a browser will not play sound before you have clicked something. With the window shrunk to the orb, the button above the microphone plays and pauses it. The music pauses on its own while the assistant speaks; while it speaks, that same button becomes a square that stops the speech.

Each page has a playlist of its own mood: lofi in the morning, synth arpeggios on Coding, space ambient on Research and in the evening. Each opens with the nexus prototype's track, and the end of a track plays the next. The added tracks are Kevin MacLeod's (incompetech.com, licensed CC BY 4.0), which is why the deck names him under each of them.

### Your objective for the day

Under the direction sits a box asking for today's objective: what you mean the day to be for, in your own words. It saves itself like the evening's journal (a moment after you stop typing, and whenever you leave it), into the same day's note in the Daily Journal, as a section of its own, `## Objective`, which opens the note above `## Journal`. Every later write to the note, the machine's and your evening journal's, keeps it there. An objective typed into the note in Obsidian under that heading is the one the box shows. From 17:00 the same box turns into the journal; the objective stays in the note.

The direction is written once per day and kept, so reopening the page costs nothing. When the day's note in the Daily Journal already holds a direction or a reflection, written by your other computer or typed by you in Obsidian, the page shows that one and the model is not asked. The ↻ button next to it asks the model to write it again.

The evening before is where you set the morning's aims. When yesterday's journal says something is left to finish or meant for today ("tomorrow I should look at the ExampleOrg emails"), the direction starts with it, in your words, and then gives an overview of what the day could hold: your priorities, the tasks overdue or due today, the tasks from the rest of your task file, mail that needs you and work left open. It never calls one thing the most important or tells you where to start, and it leaves the calendar to the agenda beside it: the model is not shown it, because a small model given the calendar repeats it. It names an email only by its sender and subject, and never tells you to check an inbox: an unread count says nothing about what needs you.

The task file is never handed to the model whole. Its section under a heading naming priorities (`## Priority`) goes to the last call exactly as you wrote it, so it is your ranking, not the model's. A plain sentence in that section, not a task ("What comes first right now: making money."), is how you tell the model what to rank by: every other section is read on its own, in one call each, next to those sentences, and the model names the tasks in it the day could carry, those serving what comes first before the rest. A section with no list in it is not read, nor is a task dated after today (`@YYYY-MM-DD`, the format the task list uses), and the note calls a task due only when its day has come. Nor is a section whose heading is in `HAI_BRIEF_SKIP_SECTIONS` in `~/.config/hai/surface.env` (comma-separated, `Backlog` when unset), for example `HAI_BRIEF_SKIP_SECTIONS=AI written,Backlog`.

### Small questions first, then the note

A small local model given everything at once (your inbox, your task list, last night's journal, the day's commits) loses most of it. Given one source and one narrow question, it answers well. So each text is written in steps: the model first answers one short question per source, and a last call writes the text from those answers alone.

| Text | Steps, in order | Then |
| --- | --- | --- |
| the morning's direction | **yesterday**: what last night's journal and yesterday's work say you meant to do today; **priorities**: your task file's priority section, as written; **due**: the tasks overdue or due today, as they are; **tasks**: each other section of the task file on its own, one call each, which of its tasks the day could carry; **mail**: which unread mail of the last day needs you, by sender and subject, or nothing when none does | three to six sentences of direction |
| the evening reflection | **work**: each repository's summary (below), as it is; **time**: where the hours went; **plan**: the morning's direction, the calendar and the tasks due, as they are | the reflection |

A step whose source is empty is skipped, and a step that is already short (the evening's plan) goes to the last call untouched. Each step's answer is kept for the day, so ↻ asks again only for the steps whose source changed, and the last call. The first morning direction of a day takes the model a minute or two; a rewrite takes about twenty seconds. In the code this is `stages.py`, and `brief.PIPELINES` declares the two texts; another panel that needs the local model declares its own steps the same way ([why, and how](local-model.md)).

The page also keeps a copy of what it last showed that day: the mail, the agenda, the weather, the direction and, in the evening, the day and the reflection. A reload paints that copy at once, then replaces it as the fresh answers arrive, so the page is never empty while hai-surface gathers them. The copy lives in the window's browser storage on disk, mail subjects included, and is ignored from the next day on.

Under the greeting sits a row of links: your Prospects clippings in Obsidian, the Sources that steer prospecting (opened in the cockpit's library, where they can be edited), your task file, and any you add in `HAI_MORNING_LINKS`. Both the links and the suggested events are explained in [prospecting](prospects.md).

## In the evening

| Panel | What it shows | Where it comes from |
| --- | --- | --- |
| **Today** | a short reflection on the day and the journal form | the local model, given the day below |
| **Mail** becomes **the day** | a few sentences on the day's work, one closed line per repository with its own summary (click it for the commits), then the time you spent at the desk and in which applications, the tabs you spent time on in Brave, and the coding and research runs the agents made | git in every repository under your code folder, ActivityWatch (desk time, and Brave's window title, which is the tab you were looking at), Brave's own history (which sites), and the run records |
| **Agenda** becomes **the memory review** | what the machine learned about you today, plus older facts you have not reviewed yet, each with a suggestion to keep or archive | the engine's fact store; see [Memory](memory.md) |
| **Changes the machine made or proposes**, under the memory review | one card per skill, memory page, repository or coding branch the machine added or proposes, with its diff and the buttons to cancel, approve or reject it | the proposals store (`machine/proposals.py`, D.83) |

### The work, one repository at a time

A small local model reads a long list of commits badly, so the work is summarised in pieces. Each repository you committed to gets its own short summary from the model, written from that repository's commit subjects and notes alone; a repository with a single commit uses that commit as its summary. A last call sums the whole day up from those summaries. Each summary is kept for the day and written again only when its repository gains commits. The page never asks the model: the `work-summary` background job writes them, from 17:00 and at most once an hour by default, and both the start time and the frequency are set on that job's row in the Background panel. It also waits until you have been away from the computer (the `afk` gate, 10 minutes by default) and for a computer that is not on battery, because the local model takes most of the processor while it works; a summary can therefore arrive late, and you never share the machine with it. While it runs, its row in the Background panel says "running since" and the time, with a Stop button. After the summaries, its first run of the evening also writes the reflection, so it is there, and in the journal note, before you open the page. Until a summary arrives, the line shows the newest commit, dimmed.

After the size of the change, a repository's line shows what the coding agents cost that day while working in it, each kind of cost drawn differently, and only the kinds that happened. **paid**, in bold, is money that left an account: an omp session on a metered API. **API equiv.**, in italics, is Claude Code on the subscription priced at the API's list rate: the plan is flat, so this is the size of the work, never a bill. **local tokens** is what ran on the local model, which costs no money. A Claude Code turn counts for the repositories its tool calls worked in: the files it read or edited, and the folders its commands entered with `cd` or `git -C`, split evenly when there are several. A turn that only thinks or answers counts where its session last worked, so a session started in fabrile that moves to ingram-cloud-sdks charges the second until it comes back; before any tool call it counts for the folder the session started in. Each path goes to the deepest repository holding it, so work inside a sidecar counts for the sidecar, not for hai-os around it. A command that changes folder some other way (`make -C`, a path in a variable) is not followed, and an omp turn always counts for the folder its session started in. Money an omp session spent through hai-context reaches no repository yet: the ledger records each call without the folder it came from, so it stays in the trust panel's total.

The summaries feed the evening reflection and the journal note's "The day" section. The reflection says what moved and what did not, measured against the morning's direction, the calendar and the tasks due. It may end with one thing tomorrow could hold, offered as an option ("you could…"), never as an order; what you decide for tomorrow is yours to write in the journal, and the next morning reads it. The morning's direction is worded the same way.

Between midnight and 04:00 the page still shows the evening, and it shows the reflection of the day that just ended: the one kept from that evening, or, if none was written, one written once for that day. A day with no commit and not a minute at the desk gets no reflection from the model, only the line "Nothing was recorded for this day."

A source that is missing is left out rather than breaking the page: without ActivityWatch there is no desk time, without Brave there is no browsing line.

Desk time, applications and Brave tabs cover every box, not only the one showing the page: `aw-sync` brings the other box's ActivityWatch buckets here (D.93).

### The journal

Write a few lines; there is no save button. The box saves itself a moment after you stop typing, and again whenever you leave it, switch to another window or close the cockpit. The entry goes into the folder named by `HAI_JOURNAL_DIR` (on the owner's machine, the vault's "Daily Journal"), one note per day named `YYYY-MM-DD.md`. The note opens with the morning's objective under `## Objective`, when you wrote one, then your text under `## Journal`, and what the machine wrote follows it: the morning's direction (`## Morning`, written into the note as soon as the model writes it, which starts the note in the morning with an empty `## Journal` above it), then the day's summary (`## The day`) and the evening reflection. Those two are written into the note as soon as the reflection is, whether or not you saved anything from the page, so a journal typed only in Obsidian gets them too: the work-summary job writes the reflection once it runs in the evening, or the page does when you open the evening first. The next morning rewrites the day before's summary with the whole day's facts, keeping its reflection. Asking for the direction again, or rewriting it on the page, replaces the `## Morning` section. Anything you type into the note in Obsidian outside the machine's sections counts as your journal, heading or not, and the next write moves it under `## Journal`; a note from before this order, with the journal last, is rewritten journal first the same way.

Each heading carries the time its section was written, as in `## Journal · 22:19` or `## The day · 17:02`, with the date added when it was written on a later day (`## The day · 17 Oct 08:05`, the morning's rewrite of the day before). The time changes only when the section's text does, so a rewrite that finds the same facts keeps the first time. A save from the page stamps the journal with the time of that save. A journal typed in Obsidian gets the time the note last changed, taken at the machine's next write, and only when that change was on the note's own day; an edit in Obsidian to a journal that already has a time does not move it.

The box keeps your text after a save, so you can go on writing; each save replaces the `## Journal` section with what is in the box, and leaves the machine's part below it as it is. Reopening the page fills the box from the note. Text a save has not carried yet is also kept in the page, so a closed window brings it back. If you changed the journal section in Obsidian after the page read it, the save refuses and says so, and nothing more is saved until you type in the box again; that next save replaces your Obsidian edit with the box. Emptying the box does not empty the note. If `HAI_JOURNAL_DIR` is not set, the page says the journal is off; once it is set and hai-surface restarted, the page drops that line on its next read, without a reload.

### The memory review

Every prompt the machine builds carries all the facts it remembers about you, so a wrong or stale one misleads every conversation. The review lists today's facts and the older ones nobody has looked at yet, and pre-ticks the ones it suggests archiving: near-duplicates, very long ones, ones that read as temporary. The local model also reads each fact once, in the evening's `work-summary` job, and a fact it judges junk (about the assistant or a plugin rather than about you, a test message, a fragment) is pre-ticked with "likely junk:" and its reason. It only ever suggests: nothing leaves without your press. Untick what you want to keep and press **Archive ticked, keep the rest**. The ticked facts move to an archive the engine never reads; every fact that was listed counts as reviewed and stops coming back, on your other computer too once its idle-time `stores-import` job has run (see [Memory](memory.md)). Up to 50 older facts are listed at a time, so a long backlog takes a few evenings. The **⛶** at the right of the panel's heading spreads it over the whole cockpit, so long facts can be read in full; press it again to put the panel back.

A row of buttons above the list opens the files that shape what the machine remembers and how it behaves: **SOUL.md** (its constitution), **USER.md** (who it works for), **CLAUDE.md** (the rules every coding agent here follows), **All facts** (the whole store, not only today's) and **How memory works**. Each opens in the same reader and editor as the avatar's file list, with the same limits on what a save may contain.

### Changes the machine made or proposes

Under the facts, in the same panel, the evening lists every change the machine made on its own or wants to make, so nothing it changes about itself goes unseen. One card per open change, oldest first. A card shows what kind of change it is, its title, why the machine made it, when and on which computer, and the change itself as a diff: the lines it adds in green, the lines it removes in red, each block's position in grey, the file names in bold. A long diff shows its first 40 lines until you press **Show all**. The text on a card comes from files and models, so it is drawn as plain text and never run.

Under the reason, the local model's own reading of the change, written by the same `work-summary` job: one sentence on what the change does and whether it is worth keeping, tagged **local model**, or **likely junk** in amber when it judged the change empty, repetitive or of no clear use. A change is read once; it is read again only if its content changes. The reading is a hint from a small model, not a decision: the buttons are still yours.

The kind says what the change is: **skill** (a skill the machine drafted for its agents), **page** (a page for the memory field, the shared notes every box reads), **repo** (a repository it found and tested, or a branch the coding lane produced) and **code** (a change to code). A card is in one of two states, and the state decides the buttons:

- **applied** means the change is already live. Skills and learned memory pages are applied the moment they are made, because the agents are better for having them straight away. **Cancel** puts back what was there before: the skill folder disappears, the page is deleted for every box.
- **pending** means nothing has changed yet. Repositories, code and the coding lane's branches wait for you, because they run or alter software. **Approve** brings the change in (a page is written, a branch is merged into its repository, only when that is a plain fast-forward). **Reject** drops it and deletes nothing: a rejected branch stays where it is.

**Cancel** and **Reject** ask twice: the first press turns the button red and says "Click again", the second does it. A change that was a file or a branch made on another computer shows that computer's name and no buttons, because its paths exist only there; act on it from that box. If an action fails, the reason appears on the card. When nothing is open the section says so in one line. A decided change stays on disk with its final state, but leaves this list.

## Earlier days

Under the clock sit two arrows and the date the page is on. **‹** goes back one day, **›** forward one; **›** is greyed out on today, so the page cannot go past it. Press **‹** as many times as you like: each press shows the day before the one on screen.

An earlier day is laid out like the evening, because the day is over, and it shows only what the box stored for that date:

- **The brief**: the direction and the reflection exactly as they were kept that day. If none was kept, the page says "No brief was kept for that day". Nothing is ever generated for an earlier day, so no model is asked and a day you did not open at the time stays without one.
- **The day**: the repositories you committed to that day, the desk time and applications, the browsing and the agent runs, each cut at that day's own midnights, so a commit made the next morning never appears.
- **The journal**: that day's note in the Daily Journal, in the box. You can change it or add to it: it saves itself as today's does, into that day's note and only its `## Journal` section, whose heading then carries the date and time you wrote it (`## Journal · 26 Oct 09:05`). The rest of that note (the day's summary, the reflection, the objective) is left as it was. A day with no note says so, and what you type there starts one, with that day's summary under your words and no reflection. If you changed that journal in Obsidian after the page read it, the save refuses as today's does. The objective of an earlier day cannot be changed from the page. An edit to an earlier day is kept only in the box until it saves, never in the page's draft, and the arrows never move today's text: the draft you were typing is back when you return to today.
- **The calendar and the memory review**: the events (and the accepted suggestions) of that day, and the facts the engine learned that day, listed but not actionable: there is no archive button, and the machine's proposed changes are not listed, since those are live.

What an earlier day leaves out: **the mail**, because the page reads your inboxes as they are now and mail has no history; the weather and the suggestions for the same reason.

The page keeps a copy of what it last showed so a reload is not empty; that copy is for today only, and an earlier day is never written into it. The gateway refuses a `date` that is not a real `YYYY-MM-DD` or lies in the future.

## What stays private

Mail, your notes, your browsing and your facts are yours and, for mail, other people's. Only the cockpit's own connection may ask for them: an agent working in a terminal holds a different key and is refused. The model that reads them is the local one, reached through `hai-context` without the header that would allow a paid model, so nothing here can send them out or spend money.
