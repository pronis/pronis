# The Morning page

The Morning page is the first page of the cockpit. Before the evening it is a start to the day: the time, a greeting, the night's mail, today's calendar, a few lines of direction and a box for your objective. From 17:00 until 04:00 it is an end to the day: what the day held, a short reflection, a journal entry for your vault, and a review of what the machine learned about you.

Almost everything on it is read from files already on this computer, and nothing it reads leaves the machine: the only model it asks is the local one. The exception is mail you connect to the engine ([Mail](mail.md)), which the engine fetches from your mail server with the app password you gave it.

## The idea in one paragraph

A morning that starts in a mail client or a browser starts on someone else's agenda. This page shows one screen of what matters, in order, then gets out of the way. The evening half closes the loop: the machine already recorded what you did, so you only add what it cannot know, in a few lines, and it keeps them in your journal.

## In the morning

| Panel | What it shows | Where it comes from |
| --- | --- | --- |
| **Today** | the time and the date over a line of the day, a greeting, one line about the night's mail, and three to six sentences of direction for the day with a quote | the greeting's name is `PRONIS_OWNER_NAME` in `~/.config/pronis/surface.env`; the direction is written by the local model from your own notes (`PRONIS_BRIEF_FILES`), yesterday's work, what you wrote in yesterday's journal and the tasks due; it is told the day, and on a weekend day (Saturday and Sunday, or the ISO weekday numbers in `PRONIS_WEEKEND_DAYS`) it leads with rest and names work only if you set it for that day |
| **Mail** | above the mail, **Waiting on you**: up to eight conversations in the [Inbox](inbox.md) you have not answered, oldest first, a click opening that card (shown only while a page holds the Inbox panel, which the shipped layout leaves out); then the newest messages of each inbox since last night: the ones the model thinks matter first, then the more personal and urgent before the rest ([how](mail.md#how-the-mail-is-ordered)) | the mail accounts connected to the engine, read live; then Thunderbird's offline copy for every other account, read only ([where](mail.md#where-the-mail-comes-from)) |
| **Agenda** | today's calendar events and the tasks dated today or earlier; under them, events found for you to accept or refuse, and the accepted ones still to come | Thunderbird's calendar cache and the iCal calendars added under the panel's **Calendars** line, and the open `- [ ]` lines dated `@YYYY-MM-DD` in the file named by `PRONIS_TASKS_FILE`; the suggestions come from the `prospect-event` job (the prospects addon, prospects). On the **Calendars** line, the **+** takes a name and an address and **×** removes one in two clicks. A calendar added by its address has a **Copy into** choice that copies it into a calendar of a mail account added there ([how](calendars.md#copying-a-calendar-into-another)). The line also lists each connected mailbox at a provider with a calendar (GMX, web.de, iCloud, Fastmail) not added yet; **Add its calendar** shows that mailbox's calendars with the mailbox's own login, so no password is asked ([how](calendars.md#calendars-kept-in-pronis-itself)) |

A section that could not be read (the calendar, the mail) shows why in its place, as a short dim line, instead of staying blank; the other sections still draw.

Click an event in the Agenda, or focus it and press Enter, to open its details: the time and calendar, the place or meeting link, who organizes it, your answer ("Not answered yet", "Accepted", "Tentative" or "Declined") and the description as plain text. A (?) after a title means you have not answered that invitation yet. Events read from Thunderbird show the place, link and description but not the organizer or your answer.

Under the greeting sits one row: the day in numbers on the left (time at the desk, commits and repositories), and on the right a row of links:

- your Prospects clippings in Obsidian;
- **Instructions**, the notes that steer prospecting, opened in the cockpit's library, where they can be edited;
- **Sources**, which opens the Prospects panel on top of the page, on its list of sites and feeds (Close or a click outside it puts it away);
- your `WHY.md`, opened in the library too, under Instructions, where you can edit it (shown only when the file exists);
- **Tasks**, your task file (`PRONIS_TASKS_FILE`) opened in Obsidian (shown only when it is a note in your vault);
- any you add in `PRONIS_MORNING_LINKS`.

The links are explained in [calendars](calendars.md). The Prospects, Instructions and Sources links and the suggested events belong to the prospects addon (prospects).

The page also keeps a copy of what it last showed that day: the mail, the agenda, the weather, the direction and, in the evening, the day and the reflection. A reload paints that copy at once, then replaces it as the fresh answers arrive, so the page is never empty while surface gathers them. The copy lives in the window's browser storage on disk, mail subjects included, and is ignored from the next day on.

### The Time spent tile in the snapshot

The **Time spent** tile sits in the cockpit's status grid, apart from the greeting above. It shows how much of the last day the machine saw you at work: a line such as "7 of the last 24 hours tracked", then the apps you spent the most minutes in, and a line when both of your machines contributed. The hours come from ActivityWatch, which the senses lane reads. When ActivityWatch has recorded nothing, the tile says so and names the unit that feeds it, `pronis-senses-activitywatch.service`, to start. Movement in your vault is a separate tile, described under [Memory](memory.md).

### The mail

Where the Mail panel reads your mail from, how to add an account, and how the messages are ordered (Important, Since last night, Earlier) is explained on its own page: [Mail](mail.md).

The rating of the unread mail, the **Important** group it fills and the note **What mail matters** that steers it come from the "Morning brief, mail" addon. It is on in a fresh install and on for every box that ran the brief before it became an addon. Switch it off in the Marketplace and the Mail panel shows its other groups as before, with no Important group and no error. The dawn text is then written when you open the page rather than at six in the morning, and it names no mail. Calendar and tasks are not part of the addon.

The line under the time is the day from 06:00 to midnight, starting earlier when an event does.

- Each timed event on your calendar is a teal block at its hours, dimmer once it has ended. An all-day event has no place on it and stays in the agenda list.
- The part of the day already gone is a bright teal line, the rest a quiet grey one, and a tick in the text's colour marks the time now.
- A small half sun marks sunset when the weather is set (amber in the morning, violet in the evening).
- While music plays, its spectrum rises from the line in faint teal bars.
- On an earlier day the whole line is gone and there is no tick.
- Point at an event block and it stands taller and glows, with a small card over it: the event's title, its hours and length, where it is (or Online), and how far it is from now ("in 2 h 10 min", "now, 20 min left", "ended 1 h ago"; an earlier day leaves that line out). Clicking the block opens that card in place, wider, with the rest of what the calendar knows under a thin line: which calendar it is on, where, the meeting link (which you can follow), the organizer, your answer (amber while you have not answered), and the description, which scrolls inside the card when it is long. The card opens below the line when there is more room there. It stays open while you point elsewhere; clicking the same block folds it back, and clicking anywhere else closes it. The Agenda row of the same event still opens it in the reader.
- Pointing at the half sun names sunset's time the same way.

At rest the line changes once a minute, so it is drawn once a minute. While music plays it is drawn with every frame. It holds still while a text box has the focus, while you edit the layout, and for a quarter of a second after any scroll on the page. Each moving frame costs the cockpit window as much as redrawing the page, so it would otherwise slow your typing and make the page scroll unevenly. When the panel changes size during one of those moments, the line is drawn once at its new size and then holds still again.

The music plays from the cockpit's header: the play button sits in the row of buttons at the top right, with the track name and a volume slider under it. The page asks you to press it the first time you open it before noon, because a browser will not play sound before you have clicked something. With the window shrunk to the orb, the button above the microphone plays and pauses it. The music pauses on its own while the assistant speaks, and while it speaks, that same button becomes a square that stops the speech.

Each page has a playlist of its own mood: lofi in the morning, synth arpeggios on Coding, space ambient on Research, on Cockpit and in the evening. Each opens with the nexus prototype's track, and the end of a track plays the next. The play button starts that line. The small menu between it and the track name picks the music yourself: Lofi, Synth or Space plays on every page until you set it back to Music, which lets the music follow the page again; the cockpit remembers the pick. The added tracks are Kevin MacLeod's (incompetech.com, licensed CC BY 4.0), which is why the deck names him under each of them.

### Your objective for the day

Under the direction sits a box asking for today's objective: what you mean the day to be for, in your own words. The box sits at the foot of the panel, about six lines tall, and the greeting and the direction sit midway between the day line and the box, so a tall panel spreads its room round them rather than into the box. It saves itself like the evening's journal (a moment after you stop typing, and whenever you leave it), into the same day's note in the Daily Journal, as a section of its own, `## Objective`, which opens the note above `## Journal`. Every later write to the note, the machine's and your evening journal's, keeps it there. An objective typed into the note in Obsidian under that heading is the one the box shows. From 17:00 the same box turns into the journal; the objective stays in the note.

A direction or reflection longer than eight lines scrolls inside its own box, with the buttons under it, so a long text never squeezes the rest of the page. The direction is written once per day and kept, so reopening the page costs nothing. The `morning-brief` background job writes it from 06:00, so the page usually opens on it already written; if the job has not run yet, opening the page writes it. With the job switched off on this computer, opening the page writes nothing: it shows a direction your other computer already put in the day's note, or else says the job is off, and the ↻ button writes it then. The evening reflection works the same way with the `work-summary` job. The ↻ button next to it asks the model to write it again. Beside the text, a ✎ pencil turns it into a box in the same place and size. ✓ saves your words (into the day's note, as the machine's own text), ✗ or Escape puts the old text back, and Enter is only a line break. The pencil is there on the direction, the reflection and the week text, today and on any earlier day, and also when the text was written on your other computer, is missing, or its job is off. The ↻ button sits right of the model picker.

When the day's note in the Daily Journal already holds a direction or a reflection, written by your other computer or typed by you in Obsidian, the page shows that one and the model is not asked. This holds after the page has written its own too: each computer keeps its own copy of the day's texts, but the note is shared. Once the note holds a different direction or reflection (the other computer wrote the note after this one, or you edited it in Obsidian), the page shows the note's and keeps it as its own. One day therefore has one direction and one reflection on both computers.

The evening before is where you set the morning's aims. When yesterday's journal says something is left to finish or meant for today ("tomorrow I should look at the ExampleOrg emails"), the direction starts with it, in your words. It then gives an overview of what the day could hold: your priorities, the tasks overdue or due today, at most three tasks from the rest of your task file and mail that needs you. It never guesses from yesterday's commits what was left unfinished: a commit list cannot show that, and it once called a release published the day before untagged.

On a computer with nothing to draw on yet (no journal entry from last night, no commit of yours yesterday, no `WHY.md`, no task file, no due task and no mail), the model is not asked: the direction reads "Nothing to go on yet", says what would give it something, and is not kept, so the next read once a source exists writes the real one. Desk time alone does not count, because it says nothing about what you meant to do. A small model given nothing writes an invented office day instead ("a mail from John about the budget"). Yesterday's work counts only commits made under this computer's own git email (or `PRONIS_GIT_AUTHORS`); a computer with no git email set counts none.

- It ranks them by your `WHY.md`, your own statement of what your work is for and in what order (`~/.claude/WHY.md`, the file the batman plugin reads, or the file named by `PRONIS_BRIEF_WHY` in `~/.config/pronis/surface.env`; without one, by your task file's priority section).
- It says each task as a plain sentence in its own words, because a task list is shorthand that reads as nonsense copied into a sentence.
- It never calls one thing the most important or tells you where to start.
- It leaves the calendar to the agenda beside it: the model is not shown it, because a small model given the calendar repeats it.
- It names an email only by its sender and subject, as a mail ("a mail from X about Y"), and never tells you to check an inbox: an unread count says nothing about what needs you. The mail it may name is what the `morning-brief` job rated important that arrived in the last day; before that job has run, it is the last day's unread mail.

The task file is read whole, but never handed to the model whole: each section is cut to 4,000 characters. Its section under a heading naming priorities (`## Priority`) goes to the last call exactly as you wrote it. Every other section is read on its own, in one call each, next to your `WHY.md`, and the model names the tasks in it the day could carry, those serving what `WHY.md` ranks first before the rest. What comes first is said by your `WHY.md` (the link under the greeting, `PRONIS_BRIEF_WHY` in `~/.config/pronis/surface.env`, `~/.claude/WHY.md` when unset). A sentence under `## Priority` does not do this; hovering the WHY.md link or the `morning-brief` job's row says so too.

Three kinds of section or task are not read: a section with no list in it, a task dated after today (`@YYYY-MM-DD`, the format the task list uses), and a section whose heading is in `PRONIS_BRIEF_SKIP_SECTIONS` in `~/.config/pronis/surface.env` (comma-separated, `Backlog` when unset), for example `PRONIS_BRIEF_SKIP_SECTIONS=AI written,Backlog`. The note calls a task due only when its day has come.

### Small questions first, then the note

A small local model given everything at once (your inbox, your task list, last night's journal, the day's commits) loses most of it. Given one source and one narrow question, it answers well. So each text is written in steps: the model first answers one short question per source, and a last call writes the text from those answers alone.

| Text | Steps, in order | Then |
| --- | --- | --- |
| the morning's direction | **journal**: what you wrote in last night's journal for today, the only note the text may open with "Last night you wrote that…"; **why**: your `WHY.md`, as written; **priorities**: your task file's priority section, as written; **due**: the tasks overdue or due today, as they are; **tasks**: each other section of the task file on its own, one call each, which of its tasks the day could carry; **mail**: the last day's mail the `morning-brief` job rated important, by sender and subject, as it is (the job already judged it against your own note); before the job has run, **recent**: which of the last day's unread mail needs you, or nothing when none does | three to six sentences of direction |
| the evening reflection | **work**: the repositories by name and the day's overall summary (below), as they are; **time**: where the hours went; **plan**: your objective for the day, the calendar, the tasks due and the morning's direction marked as options, as they are | the reflection |

A step whose source is empty is skipped, and a step that is already short (the evening's plan) goes to the last call untouched. Each step's answer is kept for the day, so ↻ asks again only for the steps whose source changed, and the last call. The first morning direction of a day takes the model a minute or two; a rewrite takes about twenty seconds.

### Your chats: Needs you and How you chatted

Two buttons sit after the direction in the morning and after the reflection in the evening, beside **Week**: **Needs you** and **How you chatted**. Each one shows its text in place of the direction or the reflection; pressing it again (it now reads **Today**) brings that text back. Nothing is read until you press one.

- **Needs you** reads yesterday's and today's chats on WhatsApp, Signal and the other bridged apps and says what in them needs you, one line per thing to answer or do. It adds any `@jarvis` message of yours that went unanswered (over the hourly limit, or sent while the computer was off). A chat where nothing needs you gets no line, and each chat is told who wrote last, so a question you asked is not read as one waiting on you.
- **How you chatted** is about one day's chats: before 17:00 it shows yesterday's review, from 17:00 today's. It describes the patterns in how you wrote to people, each backed by its evidence (the times, the counts, your own words): how quickly and how fully you answer, your tone, who you hardly wrote back to, and promises you made ("I'll send it tonight"). What works is said as plainly as what does not, and a single slip with no pattern behind it is left out. Code counts, rather than the model guessing, who wrote how many messages, how quickly you answered in each chat (typical and longest), and whose last message has no answer from you. The `chat-review` job (Setup page, Background panel) writes it in the evening from 21:00 so it is waiting when you open the page; when that job did not run (the computer was off), the morning job writes yesterday's before you open the page.

Under either button's text sit a tick box, **Read my chats for this**, and a number, **the newest N chats** (12 unless you change it, at most 50; one number for both). Each part is off until you tick it: unticked, no chat is read for it, the job does nothing, and the page says it is off. A changed number reads again at once when ticked.

Each chat is one call to the model on your own computers, a couple of minutes each on the inference box, so 12 chats take about half an hour. The last 60 messages of a chat are read at most, and a chat where only you spoke is not read. Pressed while a job is already writing the same text, the page shows it reading and waits for that job's text instead of reading the chats a second time. Once a text is being written, nothing stops it half way: an update to Pronis waits to restart the page's service until the text is kept, and leaving the page or pressing **Today** does not cancel it.

The chats are read only when the Morning picker names a model on your own computers. With a cloud model picked, the text says so and no chat is read, and a pick changed to a cloud model while it is reading stops it before anything leaves.

Neither text is written to the journal note or kept in the page's browser storage. Only the final text is kept, in this computer's day cache (`~/.local/state/pronis/brief/`, readable only by you), and it is deleted after seven days. The model's reading of each chat exists only while it runs and is never written, so asking again (↻) reads the chats again. (The Messages addon's page "@jarvis in your chats" says more.)

With the `chat-review` job switched off on this computer, **How you chatted** reads no chats on its own: it shows the text already kept here for that day, or else says the job is off, and the ↻ button reads the chats then (the tick box still has to be on). **Needs you** has no job: it is read only when pressed.

### Talk about it

A **Talk about it** button sits beside the text of each box: the evening reflection's, and the morning direction's (where **Needs you** shows in the morning). Press it, or focus it and press Enter, and the cockpit opens a new Talk that begins with the text on screen, headed with its name and day, as a message from the box. That is the direction or the reflection, or the **Week**, **Needs you** or **How you chatted** text when one of those is showing in its place. The Talk's input has the keyboard focus, so you type your question straight away. Nothing is sent to a model until you do: the text only sits in the Talk as the first message, and the model reads it, as the box's first message, along with your question.

The page only tells the box which text and which day; the box reads the words again from what it kept, including your own edits, so no page can put words in its mouth. Because those texts rest on your chats, mail, commits and notes, the Talk stays on this computer: if a cloud or shared model is picked for it, the answer comes from the local model instead, and the Talk says so.

The button stays reachable with the keyboard but is marked unavailable, with the reason beside it, while the text is still being written, could not be written, or its job is off; it is also held while the new Talk is being opened, so a second press does nothing. It works on an earlier day too, where it carries that day's kept text; a day with nothing kept says so, since nothing is being written for it. If nothing was kept, or a reply is still coming in the Talk you were in, the new Talk is refused and the reason shows beside the button and on the Talk page; the Talk you were in is kept either way.

### The week, looking back

A **Week** button sits after the direction in the morning and after the reflection in the evening. Pressing it shows, in that text's place, a look back at the last work week; pressing it again (it now reads **Today**) brings the text back. The week is the one that is over: on a weekend day, the week that just ended; on a workday, the one before. The workdays are every day not listed as a weekend day (`PRONIS_WEEKEND_DAYS`, Saturday and Sunday by default).

It is written from that week's notes in the Daily Journal, read without the model's own sections: what you typed in each note and the day's facts, never the morning direction or the evening reflection, whose suggestions would come back as threads you left stalled. The model first sums up each day in a few sentences, one call per note. It then writes five to eight sentences about the week from those summaries and your `WHY.md` as written (the same file the direction ranks by): what the week was about, what moved, one pattern across the days read with what your `WHY.md` says the work is for, and at most one thing the next week could hold. It is told that the notes are a partial record (calls, meetings, mail and work in other people's code leave no trace, nor do tags, releases and deploys), so it never calls work stalled or a priority neglected because the notes do not show it. The evening reflection is told the same.

It tells the week as its threads, never day by day: no sentence is about one day, no weekday is named and a number is a week's total. An answer that still names two weekdays or more is asked for once more. It is told which workdays have no note, so it never invents one. The model is the one the Morning picker names, the same one that writes the direction from those notes.

The `week-review` background job writes it from 06:00 (Background panel), so the button usually opens on it already written; if the job has not run yet, pressing the button writes it. It is written once per week and kept in this computer's brief cache (`~/.local/state/pronis/brief/week-<the week's Monday>.json`), so later runs and later presses ask the model nothing. The ↻ button next to it writes it again, for example after you filled in a missing day's note. It is also written into the Daily Journal as the week's own note beside the day notes, named after its ISO week (`2026-W48.md`): the text under "The week", then links to the days that have a note. A note already there is left as it is, so your edits in Obsidian stay; ↻ writes it again, and the ✎ pencil edits that week's text in place (✓ rewrites the note's "The week" section and keeps everything else in it; a week with no note gets one). The note is read back too: a week the other computer already wrote, carried here by the vault's sync (Obsidian Sync, Syncthing), shows as that note holds it, and this computer's model is not asked. With the `week-review` job switched off on this computer, pressing **Week** writes nothing: it shows a week the other computer already wrote (its note in the Daily Journal), or else says the job is off, and the ↻ button writes it then. A week with no note at all says so instead of a text.

## In the evening

The small moon right of the clock's digits turns the page to the evening at any hour, for a review before 17:00; in the evening it is a sun that turns the page back to the morning. Either choice holds until the clock reaches that half of the day itself, at 17:00 or at 04:00, so an evening opened in the afternoon is not still there the next morning. The clock's own click stays the morning sequence.

| Panel | What it shows | Where it comes from |
| --- | --- | --- |
| **Today** | a short reflection on the day and the journal form | the local model, given the day below |
| **Mail** becomes **the day** | a few sentences on the day's work, one closed line per repository with its own summary (click it for the commits), then the time you spent at the desk and in which applications, the tabs you spent time on in Brave, and the coding and research runs the agents made | git in every repository under your code folder, ActivityWatch (desk time, and Brave's window title, which is the tab you were looking at), Brave's own history (which sites), and the run records |
| **Agenda** becomes **the memory review** | what the machine learned about you today, plus older facts you have not reviewed yet, each with a suggestion to keep or archive | the engine's fact store; see [Memory](memory.md) |
| **Changes the machine made or proposes**, under the memory review | one card per skill, memory page, repository or coding branch the machine added or proposes, with its diff and the buttons to keep, cancel, approve or reject it | the proposals store |

A source that is missing is left out rather than breaking the page: without ActivityWatch there is no desk time, without Brave there is no browsing line.

Between midnight and 04:00 the page still shows the evening, and it shows the reflection of the day that just ended: the one kept from that evening, or, if none was written, one written once for that day. A day with no commit and not a minute at the desk gets no reflection from the model, only the line "Nothing was recorded for this day."

### The work, one repository at a time

A small local model reads a long list of commits badly, so the work is summarised in pieces. Each repository you committed to gets its own short summary from the model, written from that repository's commit subjects and notes alone; a repository with a single commit uses that commit as its summary. A last call sums the whole day up from those summaries. Each summary is kept for the day and written again only when its repository gains commits. Until a summary arrives, the line shows the newest commit, dimmed.

The page never asks the model: the `work-summary` background job writes the summaries, from 17:00 and at most once an hour by default. Both the start time and the frequency are set on that job's row in the Background panel. The job waits until you have been away from the computer (the `afk` gate, 10 minutes by default) and for a computer that is not on battery, because the local model takes most of the processor while it works. A summary can therefore arrive late, and you never share the machine with it. While it runs, its row in the Background panel says "running since" and the time, with a Stop button. After the summaries, its first run of the evening also writes the reflection, so it is there, and in the journal note, before you open the page.

With two computers, each keeps its summaries in a file of its own in the shared `.hai-shared/work` folder, which Syncthing carries to the other. The page shows the repositories both computers summarised, and a computer that sees the same commits the other already summarised takes that summary instead of asking its model again. The day's overview, the few sentences above the list, covers the whole day: a computer writes it from its own summaries and those the other shared, so it is written even when this computer committed to a single repository and the other to another. It also goes into the journal note's "The day" line, so a computer whose shared folder holds no overview (Syncthing not set up, or the folder not yet arrived) takes the one the note carries.

After the size of the change, a repository's line shows what the coding agents cost that day while working in it, each kind of cost drawn differently, and only the kinds that happened.

- **paid**, in bold, is money that left an account: an omp session on a metered API.
- **API equiv.**, in italics, is Claude Code on the subscription priced at the API's list rate: the plan is flat, so this is the size of the work, never a bill.
- **local tokens** is what ran on the local model, which costs no money.

A Claude Code turn counts for the repositories its tool calls worked in: the files it read or edited, and the folders its commands entered with `cd` or `git -C`, split evenly when there are several. A turn that only thinks or answers counts where its session last worked, so a session started in fabrile that moves to ingram-cloud-sdks charges the second until it comes back; before any tool call it counts for the folder the session started in. Each path goes to the deepest repository holding it, so work inside a sidecar counts for the sidecar, not for pronis around it. A command that changes folder some other way (`make -C`, a path in a variable) is not followed, and an omp turn always counts for the folder its session started in. Money an omp session spent through context reaches no repository yet: the ledger records each call without the folder it came from, so it stays in the trust panel's total.

The cost per repository comes from every Claude Code transcript on the computer (5 GB on the owner's, 10 to 20 seconds to read whole).

The summaries feed the evening reflection and the journal note's "The day" section. The reflection says in one sentence what the day's work was for, never repository by repository, since the Work list beside it already shows each one. It says what did not move only against your objective for the day, the calendar and the tasks due: the morning's direction offers options, so the tasks it offered and you left aside are never listed as missed. In the computer's record of your time, the cockpit's own window ("Pronis avatar") counts as the work in its terminals and agents. It may end with one thing tomorrow could hold, offered as an option ("you could…"), never as an order; what you decide for tomorrow is yours to write in the journal, and the next morning reads it. The morning's direction is worded the same way.

Desk time, applications and Brave tabs cover every box, not only the one showing the page: `aw-sync` brings the other box's ActivityWatch buckets here. Desk time is the time ActivityWatch saw you at the keyboard or mouse; a minute two boxes both saw you (streaming one from the other, say) counts once. An application's time counts only while its own box saw you there, so Pronis or a browser left in front overnight adds nothing, and the bare desktop (Plasma's, Omarchy's screensaver) never counts. Brave's tabs still count every minute the tab was in front.

### The journal

Write a few lines; there is no save button. The box saves itself a moment after you stop typing, and again whenever you leave it, switch to another window or close the cockpit. The entry goes into the folder named by `PRONIS_JOURNAL_DIR` (on the owner's machine, the vault's "Daily Journal"), one note per day named `YYYY-MM-DD.md`.

The note holds these parts, in order:

- the morning's objective under `## Objective`, when you wrote one;
- your text under `## Journal`;
- what the machine wrote after it: the morning's direction (`## Morning`), then the day's summary (`## The day`) and the evening reflection.

The machine writes `## Morning` into the note as soon as the model writes it, which starts the note in the morning with an empty `## Journal` above it. It writes the summary and the reflection into the note as soon as the reflection is written, whether or not you saved anything from the page, so a journal typed only in Obsidian gets them too: the work-summary job writes the reflection once it runs in the evening, or the page does when you open the evening first. The next morning rewrites the day before's summary with the whole day's facts, keeping its reflection. It also adds the summary to any note of the past week that has none, so a morning you never opened leaves no day unfinished. When both computers wrote the note before Obsidian Sync carried either, the sync can leave a section twice: under two headings, or as two texts under one heading with two blank lines between them. The next read keeps one copy and drops the other: under two headings the one with the later time, under one heading the first text, and the next write puts only that copy back; a section you tagged `#llmwritten` yourself is never cut. Asking for the direction again, or rewriting it on the page, replaces the `## Morning` section.

Anything you type into the note in Obsidian outside the machine's sections counts as your journal, heading or not, and the next write moves it under `## Journal`. A note from before this order, with the journal last, is rewritten journal first the same way.

Each heading carries the time its section was written, as in `## Journal · 22:19` or `## The day · 17:02`, with the date added when it was written on a later day (`## The day · 17 Oct 08:05`, the morning's rewrite of the day before). The time changes only when the section's text does, so a rewrite that finds the same facts keeps the first time. A save from the page stamps the journal with the time of that save. A journal typed in Obsidian gets the time the note last changed, taken at the machine's next write, and only when that change was on the note's own day; an edit in Obsidian to a journal that already has a time does not move it.

The box keeps your text after a save, so you can go on writing. Each save replaces the `## Journal` section with what is in the box and leaves the machine's part below it as it is. Reopening the page fills the box from the note, and so does the Morning page coming back on screen (from another page, another window or a hidden cockpit): a line you typed into the note in Obsidian shows there, unless the box holds text it has not saved yet. That read takes the note alone, so it is instant, and it is also the page's first request whenever it connects, before the mail and the day. Text a save has not carried yet is also kept in the page, so a closed window brings it back.

If you changed the journal section in Obsidian after the page read it, the save refuses and says so, and nothing more is saved until you type in the box again; that next save replaces your Obsidian edit with the box. Emptying the box does not empty the note. If `PRONIS_JOURNAL_DIR` is not set, the page says the journal is off; once it is set and surface restarted, the page drops that line on its next read, without a reload.

With two computers writing into one vault, its sync (Obsidian Sync, Syncthing) can carry one computer's copy of the day's note over the other's whole, and a computer that started the note before the other's arrived would drop what you typed on the other one. So each computer keeps its own copy of the last objective and journal it saw in each note (`~/.local/state/pronis/journal/`, readable only by you, never in the vault), and when either section comes back empty it is put back, with its time, at the next read or write of the note. A different text in the note is taken as your edit made elsewhere: it wins and becomes the kept copy. Because of this, emptying the whole section in Obsidian does not stick: write something else there instead.

### The memory review

Every prompt the machine builds carries all the facts it remembers about you, so a wrong or stale one misleads every conversation. The review lists today's facts and the older ones nobody has looked at yet, and pre-ticks the ones it suggests archiving: near-duplicates, very long ones, ones that read as temporary. The local model also reads each fact once, in the evening's `work-summary` job, and a fact it judges junk (about the assistant or a plugin rather than about you, a test message, a fragment) is pre-ticked with "likely junk:" and its reason. It only suggests: nothing leaves without your press.

Untick what you want to keep and press **Archive ticked, keep the rest**; the button shows only while a fact is listed. The ticked facts move to an archive the engine never reads; every fact that was listed counts as reviewed and stops coming back, on your other computer too once its idle-time `stores-import` job has run (see [Memory](memory.md)). Up to 50 older facts are listed at a time, so a long backlog takes a few evenings. The **⛶** at the right of the panel's heading spreads it over the whole cockpit, so long facts can be read in full; press it again to put the panel back.

A row of buttons above the list opens the files that shape what the machine remembers and how it behaves: **SOUL.md** (its constitution), **USER.md** (who it works for), **CLAUDE.md** (the rules every coding agent here follows), **All facts** (the whole store, not only today's) and **How memory works**. Each opens in the same reader and editor as the avatar's file list, with the same limits on what a save may contain.

### Changes the machine made or proposes

Under the facts, in the same panel, the evening lists every change the machine made on its own or wants to make, so nothing it changes about itself goes unseen. One card per open change, oldest first. A card shows what kind of change it is, its title, why the machine made it, when and on which computer, and the change itself as a diff: the lines it adds in green, the lines it removes in red, each block's position in grey, the file names in bold. A long diff shows its first 40 lines until you press **Show all**. The text on a card comes from files and models, so it is drawn as plain text and never run.

Under the reason, the local model's own reading of the change, written by the same `work-summary` job: one sentence on what the change does and whether it is worth keeping, tagged **local model**, or **likely junk** in amber when it judged the change empty, repetitive or of no clear use. A change is read once; it is read again only if its content changes. The reading is a hint from a small model, not a decision: the buttons are still yours.

The kind says what the change is: **skill** (a skill the machine drafted for its agents), **page** (a page for the memory field, the shared notes every box reads), **repo** (a repository it found and tested, or a branch the coding lane produced) and **code** (a change to code). A card is in one of two states, and the state decides the buttons:

- **applied** means the change is already live. Learned memory pages are applied the moment they are made, because the agents are better for having them straight away. **Keep** closes the card and leaves the change as it is; **Cancel** puts back what was there before: the skill folder disappears, the page is deleted for every box. When two or more changes are applied, **Keep all N live changes** under the list keeps every one of them at once, so a list you have read does not pile up.
- **pending** means nothing has changed yet. Drafted skills, repositories, code and the coding lane's branches wait for you, because they steer agents or run and alter software. **Approve** brings the change in (a page is written, a branch is merged into its repository, only when that is a plain fast-forward). **Reject** drops it and deletes nothing: a rejected branch stays where it is. A pending skill also offers **Approve and share**: it installs the skill here like Approve, and publishes it in the `learned` package of the `kit` marketplace (in the memoryfield), so people using Pronis or Claude Code elsewhere can take it too. It refuses a skill whose text names this computer, its user or its home folder, and a computer that may not publish to the memoryfield. A skill another box shared that way arrives here as a pending skill whose reason reads "shared through kit", with **Approve** and **Reject** only ([Learning](learning.md) says how it travels).

**Cancel**, **Reject**, **Approve and share** and **Keep all** ask twice: the first press turns the button red and says "Click again", the second does it. A change that was a file or a branch made on another computer shows that computer's name and only **Keep**, which writes nothing; to undo it or bring it in, act from that box, because its paths exist only there. If an action fails, the reason appears on the card. When nothing is open the section says so in one line. A decided change stays on disk with its final state, but leaves this list.

## Earlier days

In the top-right corner of the panel, level with the time, sit two arrows and, between them, the date the page is on in short (`Sat 12 Dec 2026`, the full date on hover). **‹** goes back one day, **›** forward one; **›** is greyed out on today, so the page cannot go past it. Press **‹** as many times as you like: each press shows the day before the one on screen. On an earlier day a **Today** button sits left of the arrows and brings the page straight back to today; the arrows never move.

An earlier day is laid out like the evening, because the day is over, and it shows only what the box stored for that date:

- **The brief**: the direction and the reflection as that day's note holds them, or, for a day whose note has none, as this computer kept them that day. If none was kept, the page says "No brief was kept for that day". The direction and the reflection are never generated for an earlier day, so a day you did not open at the time stays without them. The two sit side by side under the greeting, each named over its text: **Morning** on the left, **Evening** on the right. A side with nothing kept says so in grey.
- **Week**: the one button beside the evening text. It shows, in the evening's place, the look back at that day's own work week, once that week is over; a day of the week still running shows the last week that is over. A week this computer already wrote shows at once; one never written is written then, from that week's notes, which asks the model. Pressing it again (it now reads **That day**) brings the evening back.
- **Needs you** and **How you chatted**: the chat buttons, each on its own side. **Needs you**, beside the morning text, says what in the chats needed you that morning: the day before and the night, as the morning page would have read them then. **How you chatted**, beside the evening text, is about that day's own chats, from its first to its last minute. Each is read as today's are (only once its box is ticked, only by the model on your computers) and kept until a week after that day, as today's are, so a second look within that week asks the model nothing. Messages written after that day never reach it; for a day long past, the chats are read back page by page, and a very busy chat further back than about 2,000 events comes back short.
- **The day**: the repositories you committed to that day, the desk time and applications, the browsing and the agent runs, each cut at that day's own midnights, so a commit made the next morning never appears.
- **The journal**: that day's note in the Daily Journal, in the box. You can change it or add to it: it saves itself as today's does, into that day's note and only its `## Journal` section, whose heading then carries the date and time you wrote it (`## Journal · 26 Oct 09:05`). The rest of that note (the day's summary, the reflection, the objective) is left as it was. A day with no note says so, and what you type there starts one, with that day's summary under your words and no reflection. If you changed that journal in Obsidian after the page read it, the save refuses as today's does. The objective of an earlier day cannot be changed from the page. An edit to an earlier day is kept only in the box until it saves, never in the page's draft, and the arrows never move today's text: the draft you were typing is back when you return to today.
- **The calendar and the memory review**: the events (and the accepted suggestions) of that day, and the facts the engine learned that day, listed but not actionable: there is no archive button, and the machine's proposed changes are not listed, since those are live.

What an earlier day leaves out: **the mail**, because the page reads your inboxes as they are now and mail has no history; the weather and the suggestions for the same reason.

The page keeps a copy of what it last showed so a reload is not empty; that copy is for today only, and an earlier day is never written into it.

## What stays private

Mail, your notes, your browsing and your facts are yours and, for mail, other people's. Only the cockpit's own connection may ask for them: an agent working in a terminal holds a different key and is refused. The model that reads them is the local one, so nothing here can send them out or spend money.

## Technical details

**The page.** The code lives in `surface`: `src/surface/morning.py` (mail, with `sources.engine_mail` and `sources.connect_mail` for the engine's accounts), `agenda.py` (calendar and tasks), `brief.py` (the model's texts), `day.py` (the day and the journal), `facts.py` (the memory review), and `cockpit/morning.js` for the page. The decision behind it is D.70 in `DECISIONS.md`.

**Small questions first, then the note.** In the code this is `stages.py`, and `brief.PIPELINES` declares the two texts; another panel that needs the local model declares its own steps the same way ([why, and how](local-model.md)).

**In the evening.** The proposals store is `machine/proposals.py` (D.83). Bringing the other box's ActivityWatch buckets here with `aw-sync` is D.93.

**The work, one repository at a time.** surface reads only what was appended since its last pass, and keeps where it stopped in `~/.cache/pronis/agent-spend.marshal`, so a restart resumes there in a fraction of a second. That file is read again from scratch only after a change to how a turn is priced, or when it is missing or unreadable.

**Earlier days.** The gateway refuses a `date` that is not a real `YYYY-MM-DD` or lies in the future.

**What stays private.** The model that reads them is reached through `context` without the header that would allow a paid model.
