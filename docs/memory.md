# Memory

Pronis remembers things in several places, each with a different job: what happened in past conversations, pages the agents wrote for themselves, text other people wrote, and your own notes. This page says what each one holds, which of them reaches a prompt, how to look at them, and how to correct one that is wrong. The play button left of the Memory panel's **?** plays a short narrated tour of it ([The tour](surface.md#the-tour)).

## The idea in one paragraph

In a single memory that holds everything, a web page, a stranger's message and your own decision all look alike, and whatever lands in it can steer the machine later. So memory here is split by who wrote it. What you decided can become an instruction. What an agent learned becomes a page it can look up, never an instruction. What someone else wrote is kept with its source and only quoted, never loaded whole. Almost nothing is loaded into every prompt: the machine looks things up when it needs them.

## What it remembers, and where

| Kind | What it holds | Where it lives | Reaches a prompt |
| --- | --- | --- | --- |
| **Facts** | short facts about you and your work, one sentence each, saved when you ask the agent to remember something, or picked out of a conversation automatically where that is switched on | the engine's `~/.openjarvis/memory_facts.jsonl` | every prompt |
| **What a room or chat taught it** | short lessons from a team room or a chat, each one agreed to by you or by someone you let decide | `~/.openjarvis/bots/<name>/` and `~/.openjarvis/chats/<id>/`, one `memory_facts.jsonl` each | that bot's or that chat's prompt only |
| **Continuity** (anneal) | episodes from past sessions, and the continuity note an hourly job compresses them into; part of the Dreaming addon, off by default | `~/.local/state/pronis/anneal/` | episodes when a search recalls them; the note reaches none |
| **Memoryfield** | pages agents write for themselves: facts learned, what each skill and tool is, measured numbers | shared pages in `memoryfield/pages`, per-machine pages in `.hai-shared/memoryfield/pages` | only when searched |
| **Knowledge store** | text someone else wrote (documentation, imported messages, indexed notes), each piece tagged with its source | the engine's database | only matching excerpts, when searched |
| **Pronis pages** | the `?` pages, guides and handbook that explain this system | `docs/` in the checkout, read as they are on disk | the three best-matching sections, before every answer in Talk (see [Talk](talk.md)) |
| **Your vault** | your own notes | your Obsidian vault | when an agent reads a note |
| **Conversation scroll** | every turn of every conversation, word for word | `context`'s database | the recent turns of the current conversation |

Two more hold proposals waiting for you, not memory: dreaming's review directory (see [Dreaming](dreaming.md)) and the research wiki (the Research addon's page explains it).

The **Memory** panel in the cockpit lists these kinds, says which are connected, counts what each holds, and says how many writes wait for your approval. Click a kind's name to open where it lives. The memoryfield opens in Obsidian (the `memoryfield` vault that setup creates). The others are database or line-per-fact files Obsidian cannot show, so they open their folder in the file manager. A kind with nothing on disk yet is not clickable. The **Knowledge** panel counts what has been read into the knowledge store by source and shows the newest pieces. The **Vault** panel lists your notes; click one to read it in the cockpit. Like Obsidian, it skips hidden folders, so old copies kept by Syncthing's file versioning (`.stversions`) and Obsidian's `.trash` never show as recently changed notes.

### Facts

These are the short facts the agent keeps about you: "the design review is on Thursday", "prefers short replies". There are two ways in. When you ask the agent to remember something, it saves it. Where automatic saving is on, the engine also picks facts out of what you said after each exchange and saves them on its own; `extract = false` under `[memory]` in `~/.openjarvis/config.toml` switches that off, and then only what you ask it to remember is saved. Every prompt carries all of them, so a wrong fact misleads every conversation until it is removed.

To read them, click the avatar and open **Remembered facts** in the library, next to `SOUL.md`. It opens straight into the editor, with no Edit button, like `SOUL.md` and `USER.md`. Each line is one fact. Delete a line to make the agent forget it, or type a new line to teach it something; a line you write yourself is stored as yours. Facts the agent saves while the editor is open are kept when you save. To forget every fact, empty the box and click Save twice: the first click only arms it.

A line starting with `QUARANTINED` was flagged as a possible instruction injection, so it is kept but never shown to the model. Delete the word if you know the fact is harmless.

Each evening the [Morning page](morning.md) also reviews them: today's new facts and the older ones no review has shown yet, each with a suggestion to keep or archive. Archived facts move to `memory_facts.archive.jsonl` beside the store, which the engine never reads.

Each computer keeps its own store, and background jobs carry facts between them. Your review crosses with them: a fact you reviewed, archived or put back on one computer is reviewed, archived or put back on the other the next time the other computer's import runs, which happens when that computer is idle. If you archived a fact on one computer and put it back on the other, the later of the two wins on both. The other computer's copy never brings back an archived fact.

### Lessons from talks

When you tell the assistant that an answer was wrong, what you say about it helps only that conversation: the next one starts without it. So Pronis reads each message you write beside the answer before it, looking for something that would still help weeks later: a correction, a lasting fact about a person or their work, or something you asked it to remember.

- **You asked it to remember something.** It is saved at once, and a line under the answer says so, with **Undo**.
- **You corrected it, or mentioned something lasting.** Pronis asks there and then: "Remember this for next time?" **Remember** saves it and **No** drops it. In Talk you can also answer with a plain yes or no as your next message. In a chat room you answer with a 👍 or 👎 on the question, or a yes or no.
- **You did not answer.** The lesson waits and no answer uses it. It is listed in the [evening review](morning.md#the-memory-review) with your own words under it, to keep or drop.

What you said yes to, or asked for, is not shown in the review: you decided already.

Each place has its own memory, because what is remembered shows up in later answers:

| Where you said it | Where it is kept | Where it is used |
| --- | --- | --- |
| Talk in the cockpit, your own phone app, an `@jarvis` call in a chat with only yourself | your facts | those same places |
| An `@jarvis` call in a chat with other people | that chat's own file | `@jarvis` in that chat only |
| A room bot's room, on Matrix or Belfry | that bot's own file | that bot only |
| A friend's desktop app | the friend's own computer | their app only |

Your own facts never reach an answer in a chat with other people. In a bot's room you choose who may say yes, and a lesson about a person, or about who is responsible for what, needs your yes or that person's own; the Messages addon's page on [room bots](../texting/docs/pages/jarvis-mentions.md) says how to set it up. `@jarvis` and room bots learn only once you turn it on for them.

To read, correct or delete what was kept, click the avatar and open **Remembered facts** in the library. Each bot and each chat that learned something has its own entry beside it. In the apps it is under Settings → Memory.

The reading is one short extra call to the model after each message. A small model does it and misses things, most often a rule mentioned in passing, so asking outright ("remember that …") is the surest way. To switch it off, set `lessons = false` under `[memory]` in `~/.openjarvis/config.toml` and restart the engine; asking it to remember still works.

### Continuity

This is meant to be the machine's sense of what has been going on: episodes (something decided, something learned, something that went wrong), compressed once an hour into a single continuity note. It is part of the **Dreaming** addon and off by default, because today it does little: nothing in the engine records an episode on its own, and no conversation is handed the note. With the addon on, the engine opens the store when it next restarts and a memory search reads it; the hourly job has its own switch (see [Dreaming](dreaming.md)). You can read the note, once one has been written, at `~/.local/state/pronis/anneal/memory.continuity.md`.

This store belongs to the machine and is separate from the one your own Claude Code sessions use. Never open its database with another program while the machine is running: two programs on that file silently lose each other's writes.

### Memoryfield

These are pages the agents write for themselves, one fact or one thing per page, found by meaning rather than by exact words. What a person or an agent learned goes to the shared `memoryfield` repository, which every machine pulls. Pages generated from one machine's own setup (a page per installed skill or script) never go there: they stay with you, on your own machines (Syncthing carries them between two of yours), and each machine removes only the ones it wrote.

#### Shared memory can be switched off

Sending learned pages to other boxes and reading theirs is an addon, **Shared memory**, on in a fresh install. Switch it off on its card in the [Marketplace](marketplace.md) and what agents learn stays with you: a learned page is written beside this machine's own pages, which only your own machines share, and never sent to the repository, pages from the shared folder are neither searched nor read, and sharing a learned skill is refused. Facts, the pages about this machine, the knowledge store and your vault work as before. Nothing is deleted anywhere, and the shared pages are searched again as soon as it is back on. The addon's own page in the Marketplace gives the details.

To read the pages, open the **Memoryfield** vault in Obsidian (there is an app-menu entry of that name). It has three folders: `shared` (pages every machine gets), `this-box` (pages about this machine only) and `skills` (the skill packages agents can load).

#### Script pages are generated

The page for each of your scripts is written from the script itself, never by hand. `pronis-memory seed` reads the docstring of each Python script (or the opening comment block of a shell script) in `machine/scripts`, `machine/evals`, `background/` and every sidecar's `scripts/` folder, and the same for the scripts in `~/.claude/scripts` that the built-in list of known tools does not describe. It only reads the text: it never imports or runs a script. A script with no docstring, a syntax error or text that is not UTF-8 gets a page saying it is undocumented, and the seed goes on. So a script's description is kept true by editing its docstring, and a page is not edited after it is written. After a pull that changes a script, the daily sync starts the seed again on its own (in the background, once the embedder answers; its log is `journalctl --user -u pronis-script-pages-seed`), and `pronis-memory seed` run by hand does the same. Talk finds these pages as agent's notes (see "How something works" in the Talk page).

Your boxes share the page folder over Syncthing, so two boxes describing the same script write the same page once, and each box deletes only the pages it generated itself. Two things follow. A page both boxes write stays marked with the box that wrote it first (its `host`), and keeps that box's path to the script. And a box still on a context release from before this rule deletes every generated page it did not write itself, including the other box's, until both boxes have updated; the other box writes them again the next time it seeds (`pronis-memory seed` by hand, or after a pull that changes a script).

#### What belongs on a page

A shared page reaches every Pronis box, including the boxes of other people who run it, so it holds only what is true on any box: a measured number with the hardware it was measured on, a seam where the code behaves differently from its docs, an incident and its cause. Three kinds of knowledge go elsewhere.

- **Facts about one box or one person** go to private memory, never to a page. This covers hostnames, home paths, the people in your life, your bank, your schedule, your own hardware and your other machines. For a coding agent like Claude Code, private memory is its own memory folder; for Pronis itself, it is the Facts store or your vault.
- **How a part of the system works today** goes in that part's documentation (`docs/`, or the sidecar's own docs), because documentation is kept true as the code changes and a page is never edited after it is written. The page keeps only the measurement or the incident that taught it.
- **A rule for how agents must work** goes in the `CLAUDE.md` of the area it governs.

The write enforces the first point. A shared page that names this box's hostname or username, a home path, or a word from your own list is refused, and nothing is written. Your list is the file `~/.config/pronis/private-words.txt`: one word or name per line, `#` for a comment. Put in it the people, accounts and other machines that must never leave your box. The file is read on every write, so an edit applies at once; The same list makes the share refuse a learned skill ("Approve and share" in the evening review). A hostname that is a distribution's default name, such as `ubuntu`, is not checked, because pages about that distribution are fair. The check stops names, not stories: an evening timeline or a description of your desk still passes it, which is why every page also shows in the evening review.

Only an agent's own words may become a page. If an agent tries to save text it read somewhere else (a web page, a message), the write is refused and kept as a staged file instead, and the Memory panel counts it.

Every page an agent writes shows up in the evening review on the Morning page, with its text as a diff. The agent must say why it wrote the page, and that reason is the card's first line. An ordinary page is already written when you see it, and you can cancel it there, which deletes it on every machine. A page filed under `code/` is not written at all: it waits in the review until you approve it, and rejecting it drops it. When an agent corrects a page, the corrected page replaces the old one: the review shows one card, with a diff against the old page, and the old page's card leaves the review.

In the evening the local model reads each card beside the three pages already in the memoryfield nearest to it, and its one sentence says whether the change repeats one of them, adds to one, or is new. The card also names the nearest page and how similar it is. That line comes from the search itself, so it is there even when the model's sentence misses the overlap.

### Knowledge store

This is where text other people wrote goes, each piece tagged with where it came from: `hai-os-docs` for this system's own documentation, `texting:` for an imported message history, `vault:` for your notes once indexed, `research:` for research pages, `upload` for a file you dropped into a conversation. Excerpts are retrieved when they match a question; nothing is loaded wholesale. The avatar searches it by keyword, not by meaning: it finds a page that uses your words, not one that says the same thing differently. The avatar decides for itself when to search, and the local model does not always do so; asking it to "search your knowledge" makes it far more likely.

The documentation is read in again every hour while the machine is idle, on each machine from its own copy, so it follows every change without being copied between machines.

Your texting history and your vault notes are never sent to a cloud model, even as an excerpt: they are filtered out before any cloud request is built ([Trust, approvals and spending](trust.md)).

## What may become an instruction

Every write says where it came from: your decision, something a tool observed, something a model inferred, or something external. Only your decision may change how the machine behaves: a preference, a constraint, or a line in `SOUL.md` or `USER.md`. Anything else aimed at those becomes a proposal for you to accept or reject, never a rule on its own. Dreaming follows the same rule: what it concludes about itself comes back to you as a question.

## Correcting it

- **A wrong fact.** Delete its line in **Remembered facts** in the library and save. The automatic extraction also reads the agent's own replies, so a fact the agent made up can land there too.
- **A wrong memoryfield page.** If it is recent, cancel it in the evening review. Otherwise open a coding session in `pronis` and tell it which page is wrong and why. It rewrites the page through the memoryfield's own tool, which also pushes it to your other machine. Deleting the page's file removes it from search the next time anyone searches.
- **A document in the knowledge store you do not want.** Open a coding session in `pronis` and ask it to forget that document. It marks the document deleted rather than removing it, so the deletion reaches your other machine instead of coming back from it.
- **A row of the document store you do not want** (the short notes a tool stored, which the model is shown when a question shares at least two real words with them). Open a coding session in `pronis` and ask it to forget that row by its id. A plain delete comes back from your other machine's copy within minutes; this publishes the id so both machines drop it.
- **Something wrong in continuity.** There is no way to correct it from the interface yet (below). Do not edit the continuity file by hand: the next hourly wrap rewrites it. Every version of it is kept, and `anneal-memory revert-wrap` puts the previous one back; stop `pronis-gateway` first, since it holds the store.
- **Something you never want remembered.** The conversation scroll keeps every turn word for word and has no delete of its own. The log of every request sent to a model, beside it in the same file, can keep its text for a number of days only: switch on the `trim-model-log` job in the [Background panel](background.md), which is off until you do and keeps 7 days unless you type another number. After that each request keeps its time, who sent it, the model and its token counts. [Back up and restore](how-to/back-up-and-restore.md) covers what each store holds and how to export or delete it.
- **Instructions themselves.** `SOUL.md` and `USER.md` open from the library behind the avatar and save through a check that refuses a file too long for the prompt.

## Not covered yet

- No correction path for continuity. The avatar has no memory tools enabled, so it cannot record a correction, and no other program may open the machine's store while it runs.
- Staged memoryfield writes have no approve step in the interface. They sit as JSON files under `.hai-shared/memoryfield/staged/`.
- Your vault has never been indexed into the knowledge store; the first run is yours, by hand.
- Research pages are not indexed into the knowledge store, so the avatar cannot recall them.

## Technical details

**Introduction.** The memory code lives in `context/src/context/memory/` (the stores the engine uses), `memory/memory_policy.py` in this repository (what may become an instruction) and `memoryfield/` (the shared pages). The decisions behind it are D.9, D.25, D.35, D.52, D.58, D.215 and D.225 in `DECISIONS.md`.

**Facts.** The agent saves a fact you ask it to remember with its `remember` tool. Which facts were reviewed is kept in `memory_facts.reviewed.json`, as hashes of their text. The jobs that carry facts between computers are `stores` and `stores-import`, through `.hai-shared/stores/`; a review crosses when `stores-import` runs on the other computer.

**Lessons from talks.** One prompt reads one message beside the answer before it (`openjarvis/memory/lessons.py` in the engine, behind `POST /v1/memory/lessons`), and code drops a lesson whose quote is not in the message. A waiting lesson is a fact with `"trust": "pending"` and the person's words in `quote`; at most `PRONIS_LESSONS_WAITING` (40) wait in one store. `machine/evals/lessons_eval.py` scores the reading on made-up cases. On 2027-01-02, with Qwen4-35B-A3B on a Tiiny, the engine's older fact extractor got 12 of 19 right; this prompt got all 19, in one run. Three short examples in the prompt did most of that. The reasons for the design are in D.225.

**Continuity.** The hourly background job is `dream-wrap`, from the Dreaming addon's `background/dreaming/jobs.toml`, off by default. `context`'s `memory/plugin.py` starts anneal only while the addon is on (`pronis.addon_on`). A wrap rewrites the continuity file one calendar day of episodes at a time: each step sends anneal's fixed prompt to the model in a fresh context and saves the whole reply (a reply over anneal's character limit is asked once more, with the shorter target anneal names), and one run lands up to seven steps. Every version is kept in the store, and `anneal-memory revert-wrap` undoes the newest wrap.

**Shared memory.** The addon is `memory/addon.toml`. The switch is read on every use by `pronis.addon_off` in `context` and `switched_off` in `machine/addons/addons.py`, from `~/.config/pronis/addons` and `~/.local/state/pronis/addons-seen`.

**Memoryfield.** `PRONIS_PRIVATE_WORDS` points the private-words check at another file. Every page an agent writes goes through `memory_write` and shows in the evening review. `memory_write` refuses a page without a `why`. A page filed under `code/` waits for approval and rejecting it drops it (D.83).

**Knowledge store.** The avatar searches it with its `knowledge_search` tool. Reading the documentation in again on each machine from its own copy, so it needs no copying between machines, is decision D.97.

**Correcting it.** An automatic extraction that reads the agent's own replies is D.69. Marking a document deleted so the deletion reaches your other machine is D.96. A row of the document store is forgotten with `background/stores.py forget-document <id>`, and `PRONIS_SQLITE_MIN_WORDS` sets the number of real words a question must share with a row for the model to be shown it.

**Not covered yet.** Indexing your vault into the knowledge store is described in `research/README.md`, "vault wiring".
