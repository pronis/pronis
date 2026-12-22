# Sharing your model with friends

A computer with a good graphics card can answer questions for more than one person. Pronis lets you lend its loaded local model to friends on your Tailscale network, and lets you use the models they lend you. This page explains what a friend can and cannot do on your box, who goes first when you both want the model, and how to add someone. The play button left of the Sharing panel's **?** plays a short narrated tour of it ([The tour](surface.md#the-tour)).

## What sharing is

A second, narrow door on `context`, on port 18710 of your tailnet name. It answers two requests only: "which model do you have?" and "answer this conversation". Nothing else on your box can be reached through it: no files (except the guest-app updates you publish, below), no memory, no terminal, no other service.

A friend's request is rebuilt from a short list of ordinary chat fields before it reaches the model, so settings specific to the model server cannot be slipped in. When the request offers the `web_search` tool, the door adds a short system note saying the model reaches the internet through it, so a model told it runs locally does not deny having internet access. When an answer drew on web search results but names none of their links, the door adds a "Sources :" list after it, with up to five of the links the search returned.

## How the pieces fit

Sharing runs directly between two boxes over Tailscale. No cloud service sits in the middle: not Ingram Cloud, not OpenRouter, nor anything else.

- **Who may connect** is decided by Tailscale. You share your machine with a friend's Tailscale account in the Tailscale admin console, and their box can then reach yours on the tailnet. A friend you share with stays on their own free Tailscale network and does not count as a user of yours; inviting them into your network instead would use one of your plan's user seats.
- **Who may use the model** is decided by your box. Tailscale tells the door which account each request comes from, and the door checks it against the list in your Sharing panel. There is no key or password to hand out, copy or leak; removing a friend from the list, or switching sharing off, takes effect on their next request.
- **What runs where.** Your box only turns a conversation into an answer. A friend's tools, connectors (MCP servers), files and memory stay on their own machine and run there. The same holds the other way: when you use a friend's model, your agent and its tools stay with you and run on your machine. What your agent puts in front of the model is sent, with secrets removed first: the conversation, and in agent mode also your persona, the memories recalled for the question and the results of the tools it ran.
- **Ingram Cloud** could later be the place where inference is sold to people outside the tailnet, with its own accounts and billing. That is not built and is not needed for sharing with friends.

## What a friend needs

A friend who runs Pronis needs three things: Tailscale installed and signed in, the machine share from you accepted, and your box added under **friends' models you use** in their own Sharing panel (see "Using a friend's model" below). Their Tailscale login goes on your list; nothing is sent to them.

A friend without Pronis has no simple way in yet; see "Not built yet".

## Turning it on

1. Open the **Sharing** panel at the bottom of the **Setup** page (scroll down), or use the **share with friends** switch in the model menu in the header. Both change the same setting. The switch on the menu row is lit when it is on.
2. Tick the model you want to lend. Only the model loaded right now can be ticked; a friend gets an answer only while that model is the loaded one. Switching sharing on with no model and no box ticked lends the loaded one, so the menu switch alone is enough; while a box is ticked, an unticked laptop model stays off.
   - A box of your own plugged in by USB (a Tiiny, see the model menu's page) has a tick of its own below: "share the model running on your tiiny". It lends whichever chat model is running on that box, as one more local model, beside the laptop's. Switching sharing on with no box ticked ticks every box you have. If the box offers nothing right now (unplugged, locked, no key yet), the reason is shown after the tick.
   - While the box runs no chat model, it still lends the one it ran last, so a friend's list keeps it. Their next request starts that model on the box first (a friend's first message to the Tiiny's idle 35B was answered after 15 seconds, measured once), then answers. A model you started there meanwhile is never stopped for a friend; they are told the box now runs another model and to ask for the list again.
   - A friend sees that model under its own name in their menu, listed before the laptop's, so the staff app (which takes the first listed model) uses the box by default.
   - When a friend's app sends a name that is not one on your list (most apps send a placeholder), the answer comes from the lent box's running chat model. The laptop's model answers only when no lent box runs one, or when the friend names the laptop's model. Every answer carries the name of the model that gave it.
3. Add a friend: type their Tailscale login (the address they sign in to Tailscale with) and the most tokens they may use per day, then press Add.
   - To change a friend's daily limit later, type a new number in the box on their row; it saves as soon as you leave the box or press Enter.
   - Tick **no cap** on their row to let them use as many tokens as they like, and untick it to set a number again.
   - Remove them with the button on their row.
   - Tick **May pick any model on a box** on their row to let that friend choose, in their app, any chat model installed on a box you lend (such as the Tiiny), not just the one loaded now. It is off by default and writes `"pick_models": true` on their entry in `sharing.json`. Their pick swaps the box's model only when you have not used that box yourself for 10 minutes; a benchmark or another background job does not count as you. While a benchmark runs a task on the box, the friend's request waits, with no error and no queue time limit, for the gap before its next task; the swap happens there, and the benchmark's model is loaded back before that next task starts. Your models are put back once the friend has been quiet for 5 minutes, or as soon as you send a request to that box yourself.
   - A friend who may not pick gets whatever model the box has loaded, which changes when you switch it. To give every such friend one model whatever you run, add `"guest_model": "<model id>"` to `sharing.json` (the id as the box lists it, such as `Qwen4-35B-A3B`). Their app then lists only that model, and no request of theirs ever reaches another one: they no longer get the model you have loaded. A request for it starts it the way a pick does: at once when the box has no model loaded, and when it runs another model, only once you have left the box alone for 10 minutes, with your models put back after. Until then, and for as long as you use the box, they get a "the owner is using" answer (`owner_busy`). If the box cannot serve that model (not installed, withheld, or unplugged), their list is empty (or an `upstream` 502 when this machine's own model server is also down) and they get "the model for guests is not available now" (`model_not_shared`). This machine's own model answers them only when it is the guest model: a friend whose app names one of its other listed models gets a refusal, never another model (`model_not_shared`: 503 when the machine runs another model, 403 when it has nothing loaded; 404 `model_not_found` when it runs the guest model). Left out, nothing changes. This is one line in `sharing.json`, not a row tick; your own login and the friends who may pick are not affected.
4. In the Tailscale admin console, share this machine with that friend: on the **Machines** page, open this machine's menu, choose **Share**, and send them the invitation by email or as a link. Once they accept, the same dialog shows the login they accepted with. That is the login to type in step 3, so sending the link first and adding them after saves asking.

Sharing in Pronis decides who may use the model; Tailscale decides who can reach the machine in the first place, and both are needed. Your access policy must open the door's port to people you share with, and only that port; the policy block and the full steps are in `docs/how-to/share-over-tailscale.md` ("Adding a guest"). The panel prints the address a friend's box connects to. A friend who is a member of your tailnet instead also needs a rule opening port 18710 to them; the policy block in `docs/how-to/share-over-tailscale.md` has it.

Beside each friend the panel shows whether your Tailscale network lets their devices reach the door:

- "Admitted": a rule in your tailnet's access policy lets one of their devices connect to this box on the door's port.
- "Not admitted": their devices are on your tailnet but no rule opens that port to them, so they cannot connect even though they are on the list. Add a grant for them on that port in the Tailscale admin console.
- "No device of this login seen": none of their devices is on your tailnet right now, usually because the machine is not shared with them yet.

If the panel says the tailnet could not be read, Tailscale was not answering on this box; the list and the limits still work, and only this line is missing.

Switch sharing off and every request from a friend is refused at once; the list of friends is kept for the next time.

Friends are served only while your box is awake. Pronis starts at boot, so the box serves from the login screen with nobody signed in. But a laptop whose lid is closed goes to sleep about 25 seconds after booting, even when it is plugged in, and a sleeping box is off the tailnet. To keep serving with the lid closed, tell the system to ignore the lid while on mains power (on battery it still sleeps, so a closed laptop in a bag does not run hot). The installer prints this command when the setting is missing; it needs an administrator:

    { echo '[Login]'; echo HandleLidSwitchExternalPower=ignore; } | sudo install -D -m644 /dev/stdin /etc/systemd/logind.conf.d/90-hai-lid.conf && sudo systemctl reload systemd-logind

## What a friend can and cannot do

- Someone who is not on your list is refused, whatever their Tailscale access.
- They can send a conversation to the one model you chose to share and read the answer, search the web through your box's search service (SearXNG), read the pages you lend them (next point), and run your research method on a question (the point after). That is all.
- Their app can search and read some of your memoryfield pages, read-only. By default these are your writing, thinking and research skills (the categories `skills/hai-write`, `skills/hai-think` and `skills/hai-research`), so their model writes minutes or a report the way your skills describe. A skill page answers with the skill's whole `SKILL.md`; any other page with its title and text, never the box or the person that wrote it. They cannot write a page, or read one outside the categories you list: such a page answers as if it did not exist. Searching does not use the shared model, only your embedding model.
- Their app can also run your research method (research) on a question, as a third tool at the same address. Your box searches the web, reads a few pages and asks the model to keep only what a page says, then hands back a short summary and each finding with its link and, when it found one, the quote it rests on. A small model can still misread a page, so a finding without a quote is worth checking at its link. Asked for depth `extended` (the app's Deep Research switch), it first splits the question into a few angles and researches each one, so it reads more pages and takes longer.
- A lent research run reads the web only, never your code, documents or vault, and saves nothing on your box. It never asks the cloud model your own research uses to rank results, so their question does not leave your box or spend your budget. Its model calls go back through the door as that person, so they count against their daily limit and wait or are refused like their chats (below), except for the one-request-at-a-time rule: a chat they send while their research runs is answered, and does not cost the research a step. One run at a time for everyone: a second person asking meanwhile is told to try again in a few minutes. Set `"research": false` in `sharing.json` to stop lending it.
- A guest app you built with your updater key fetches its updates from the door: only the files in your updates folder, only for people on your list. Each check is logged in the door's journal with the version their app runs.
- To send someone the installer, link a name that stays valid across releases: `Pronis_latest_amd64.AppImage` (Linux), `Pronis_latest_amd64.deb` (Debian and Ubuntu), `Pronis_latest_x64-setup.exe` (Windows) or `Pronis_latest.apk` (Android), each served as the file the current `latest.json` or `android.json` names. A link with a version number in it stops working once that release leaves the folder. The older names (`OpenJarvis_latest_*` and `HAI-OS_latest.apk`) still work, for links already sent. Your own phone build (`android-owner.json` and any file with `-owner` in its name) is served only to your login; a guest asking for it gets the same 404 as a missing file.
- The door adds one line to the end of the system prompt of each friend's chat: which model answers (the name of the file you loaded), whether it runs on your computer or on a box you lend, that nothing goes to a cloud service, and to read the app's guide before answering a question about the app, OpenJarvis or Pronis. Those two guides are served to the friend's model as English text, even when you lend no pages. Both reach every guest app at once, desktop and phone, with no new build.
- Apart from that research, nothing runs on your box for them. If their software uses tools, those tools run on their own computer; your box only produces text.
- The desktop guest app (from 1.0.18) remembers what a friend asks it to remember ("remember that I…"). The assistant saves it into a file on their own computer and recalls it in later chats. It is on by default; the friend turns it off, sees each fact and deletes one or all of them under Settings → Memory. The app does not pick out facts from conversations by itself: that would cost one more model call on your box after every answer, and with one request at a time per friend it could refuse their next message, so the app turns this off. The phone app has no memory yet, since its assistant runs on your box.
- Your box keeps no copy of what they asked or what the model answered. The only thing it records is a count per person and per day: tokens in, tokens out, number of requests and number of web searches. That count is what the Sharing panel shows.
- Each friend has a daily limit of tokens, counted by UTC day. When it is spent, their requests are refused until the next day. An answer that stops early (cut short, or the friend left) still counts its question, estimated from its length, since your box did that work.
- A friend sends one request at a time by default; a second one while the first is still running or waiting is refused, so a burst of requests cannot slip past the daily limit.
- One answer is at most 4,096 tokens long by default, whatever the friend asks for, so a single request cannot hold the model for long. It is also never longer than what is left of the friend's daily limit. The question itself is not counted until it has been answered, so the last request of a day can still go a little past the limit.
- A request larger than 4 MB is refused outright by default.
- These three limits (one request at a time, answer length, request size) are set under **limits for each friend** in the panel (see "Settings").
- Each friend may run 200 web searches a UTC day by default. A search counts when it is asked, even if the search service then fails, so a broken service cannot be retried into a flood. Only the words searched, and the language and page when the friend's app sends them, reach the search service; which engines it asks and everything else about it stay yours. A search does not use the model, so it never waits behind you.

## Who goes first

You do. The panel's policy chooses what happens when you ask the model for something while a friend's answer is still being written:

- **Finish** (the default): the friend's answer is allowed to end first, then yours is served.
- **Stop**: your request cuts the friend's answer short, so you never wait. Their software is told the owner needed the model and can retry.

The door sees single model requests, not a friend's whole task, so "finish" means the answer in flight at that moment.

Friends wait in a queue, one answer at a time. They take turns: when two friends both wait, each gets one answer before either gets a second, whoever asked more. Your own requests, from this computer, your other boxes or your phone, never wait in this queue; the model server takes them in the order they arrive.

A friend's app that is waiting hears its place in the queue every few seconds, which also keeps its connection open. From 1.0.19 it also hears why (how many of your requests are running, whether another friend is being answered, how many friends are ahead), never who, and shows it as a card in the chat: "In line — 2 ahead of you", "{you} is using the model". Before a friend sends anything, the app asks the door every 10 seconds whether the model is busy (counts only) and says so above the message box. A friend still waiting after ten minutes is told the shared model stayed busy and to try again later.

When the door restarts (an update, a stop), it takes no new request but lets the answers already being written finish, for up to a minute. An automatic update waits until no friend is in the queue and none was answered in the last five minutes.

Under "who is using each model now" the panel shows one line per model, this computer first and then each box of yours. It says how many of your requests are running, which friend is being answered and which friends wait, by login and never by what they asked. It refreshes with the rest of the panel, and says the queue is unavailable when the model door cannot be reached.

The priority setting says how long a friend waits behind you:

- **Strict** (the default): no friend's request is sent while one of yours is running.
- **Turns**: after a number of your requests in a row while a friend waits (3 by default), the friend's next request goes, even if you are still working, and your next requests queue behind it. Turns keep a long agent task of yours from holding a friend back for many minutes. An answer let through on its turn is not cut by the **Stop** policy.

On a box that answers one request at a time and rests between them (the Tiiny), the friend's turn request also goes first in the box's own line, ahead of your requests already waiting there.

Your own scheduled background jobs (the dream tick, mail rating, prospect jobs) can also give way. Left alone, a job's request waits in the model's queue beside your own turns and ahead of every friend, which on a box of yours shared with a friend can hold the friend back for as long as the job runs. The setting "background jobs give way to" decides whom they wait for:

- **Everyone** (the default): a job's request is sent only when none of your own requests is running and no friend is being answered or waiting.
- **Only you**: it waits for your own requests, but a friend waits behind it as behind any request of yours.
- **Nobody**: a job is served like any request of yours.

Jobs go one at a time per model. On a model box such as the Tiiny, a job already running when a request of yours arrives is cut only while the switch "your requests stop a running background job on a model box" is on, which it is not by default: your request goes next, and the job's call waits until you are answered and is then sent again, as often as you come back. Only a call that had already started streaming its answer cannot be sent again: it ends with an `owner_first` error, which a coding agent such as omp retries only while it has shown nothing of that answer. With the switch off, and always on this box's own model, a running job finishes first, so your request waits behind one job at most. Under **Nobody** a job is never cut. Only a request sent on purpose counts as yours: the cockpit, your phone, Jarvis, your other computers through your door, a Red Team scan you started, and your own omp terminal, whose profile says so. Anything else, a coding-lane run or a program whose mark got lost on the way, waits as a background job, so it can never skip the box's rest as if it were you. The box that serves the model reads its own setting.

When your own work is a job of many requests (a meeting transcribed and drafted piece by piece), background calls would otherwise slip into the gaps between its requests. The setting "when you use the model, background jobs" (`background_wait`) chooses: **take turns with you** (the default) lets them in whenever none of your requests is running, and **wait until you are done** also holds them until you have sent nothing for two minutes (`OWNER_HOLD_S`), so your whole job finishes first. A background call already running is still cut by the switch above, and under **Nobody** nothing is held.

That switch only helps when the box runs the model you asked for. When it runs another model, whether a job's (a bench) or one picked earlier, your request stops that model and loads yours, which takes a minute or two; a job's calls fail meanwhile. Once you have not used that box for the friends' restore time (`swap_restore_s`, 5 minutes by default), what ran there before is loaded again. This is the switch "your requests swap out whatever model a model box runs", on by default: nothing outranks your own request. Turned off, your request is refused with "is not loaded" instead. A background request never swaps.

After a long request the Tiiny rests as long as it worked, up to five minutes, so after a 26-minute job the next request would wait 5 minutes. A person (you, or a friend you lend the box to) can be set to wait only part of that rest: `person_rest_ratio` of it, at most `person_rest_max_s` seconds, in the box's entry in `~/.config/pronis/boxes.json`. The part they skip is added to the rest after their answer, so the box still rests the whole time in total and background jobs wait it out. The next person does not wait for that skipped part again, only for a share of the rest the last answer itself earned. A person's calls in a row, such as the dozen model calls one answer from an agent can take, wait no rest between them; the rest comes after the last one, for up to `person_run_s` seconds of work (three minutes by default). Without the two keys everyone waits the whole rest. A scheduled job's call waits up to 30 minutes for its turn behind the box's other work, such as a coding run's long calls and their rests, before it counts as not answered. `rest_max_s` in the box's entry sets another limit than five minutes. The Tiiny page (`machine/TIINY.md`, section 5) has the details.

The same holds on a box of your own: it answers one request at a time, and your request to it goes before a friend's, by the same policy. A game on the laptop's graphics card does not hold back a friend using the box, since the box has its own chip.

The Tiiny's chat model fell over on a conversation holding two images, so a request for a box with more than one image is read one image at a time. Each image goes alone, with the text it came with, and the box describes it; the descriptions then take the images' place in the conversation the model answers. This holds for your requests and a friend's, under the same turn on the box. A description already made for the same image and text is reused, so a conversation that resends its images each turn does not read them again. Those description calls do not count toward a friend's daily limit.

A friend's app (from 1.0.15) attaches pictures itself: each one reduced to about 1280 pixels on its longest side, up to four a message, resent with each later turn of the conversation, newest first up to about 3 MB of the door's 4 MB body limit, so a follow-up about a photo still sees it. From 1.0.16 the app also keeps them on the friend's device so a reopened conversation still shows and resends them.

Reading a picture needs a model that sees images on a lent box. Uncensored and abliterated builds are never lent to friends (`withheld_models` in `sharing.json` sets the words; `[]` lends them too), so a box running only such a model lends nothing, and pictures need another vision model loaded there. The door sends a message carrying a picture to the box lent to that friend whatever model the app named. With no box lent it refuses the message, and the app (from 1.0.19) says this model cannot see pictures, instead of the card's text model answering that it sees no image. If your laptop's model does read images, turn on `card_reads_images` in `sharing.json`.

A friend's voice note is transcribed by your laptop's graphics card, with a Whisper model that stays loaded beside the chat model, so it comes back in a couple of seconds and the chat model keeps its place. Only when the card lacks room for the speech model (a larger one chosen, or a larger chat model loaded) does it wait for the answers in flight, hold new ones in the queue, unload the chat model, transcribe, and let the queue go; the chat model loads again on the next request. If the card cannot do it (no graphics card, out of memory, the worker not running) and you lend a box of your own, the voice note goes to that box instead; otherwise your friend is told it failed. Lending transcription is its own setting, `speech` in `sharing.json`, on by default whenever you share, and it does not depend on lending the box.

Your other use of the graphics card comes first too, for example a game. While a program other than Pronis's own model server is drawing or computing on the NVIDIA card, no new answer starts for a friend: their software is told you are using the graphics card and can retry later. The program is not named to them. A friend's answer already running is cut within a few seconds under **Stop**, and allowed to end under **Finish**. Programs that only check whether the card is there when they start do not count (Obsidian, an Electron app, does this). This works on NVIDIA cards only; on any other graphics card nothing holds friends back.

When such a program starts, Pronis also unloads its own model, so the game gets the video memory back. This happens whether sharing is on or off. If an answer is being written at that moment, the model is unloaded right after it ends. It happens once per game: if you ask Pronis something while you play, the model loads again and stays loaded until you stop. A program you know is fine on the card can be listed under `gpu_ignore` (see "Settings") so that it never counts.

## What you can see of a friend's work

Sharing is built so that nothing on your box records what a friend asks or what the model answers, but it cannot make that impossible. This section says which is which.

**Nothing records it.**

- Between the two boxes, everything is encrypted: Tailscale's tunnel end to end, then TLS from Tailscale's own front door to the guest door, which listens only inside your machine.
- The door keeps no copy of a friend's conversation unless the friend chose to share it (see "Chats a friend chooses to send as feedback" below), and it writes no log line per request (not even the time or the friend's address). The token counts in the panel are all it stores, and for searches only how many each friend ran each day, never the words searched.
- The search service runs with its own logging off, so it keeps no record of the searches either. It does pass the words searched on to the public search engines it asks (Google, DuckDuckGo and others), as it does yours; those engines see your box's address, not your friend's. When the search service is down or finds nothing, the box asks DuckDuckGo directly instead (through research's search), so a friend still gets results; that query also leaves from your box's address and is not kept.
- The model server's log holds only timings and token counts at the level Pronis runs it. Its monitoring page gives counts, not the text, and it saves no conversation to disk. A check in Pronis fails if a launcher turns on any of the settings that would change this (a more detailed log level, a log file, saved slots, or the slots debug switch).

**What remains.** While a friend's answer is being written, and for a while after, their conversation is in your computer's memory: the model needs it to work, and it keeps the last ones in a memory cache (2 GB here) so a follow-up starts faster, until newer conversations replace it. Someone with full control of the machine could read that memory with debugging tools. So this is "nothing on the box records it", not a guarantee. A real guarantee that the person lending the hardware cannot look needs confidential computing (an encrypted, attested enclave), which this kind of laptop or desktop graphics card does not offer.

**Chats a friend chooses to send as feedback.** The point is that a friend can show you a chat that did not go well, so you can follow what happened and fix it. That is also why each one lasts only a day.

- From version 1.0.19 a thumbs-down under each answer, beside Copy and Regenerate, reports a problem (1.0.18 had a share button above the chat instead). It opens a box to say what went wrong, optional, and below it what is sent and what happens to it.
- Only on "Send report" does the app send that whole chat, with the note and which answer was marked: every question as they typed it (never the documents they attached) and every answer, in order, with the model's name, the app version and the hour. Nothing is sent otherwise. The earlier app-wide option (asked once from 1.0.11, then a switch in Settings that sent every answer, and a button that sent the whole history) is gone.
- Apps 1.0.11 to 1.0.17 still send single questions and answers if the friend turned the old option on, and the door still accepts them.
- The door takes up to 600 an hour from one friend. It checks the sender is on your guest list, then stores the chat (or the question and answer) without the login: everyone's sit in one pool, timed to the hour only, and read back in random order within each hour, so you cannot tell who asked what. Each one is erased, text included, within 24 hours of arriving.
- The confirmation tells the friend all of this, and also the honest limit: a chat that names someone, or a friend who is the only one chatting in that hour (the panel's token counts show who chatted when), can still give them away. Reviews are never used to train a model and never leave your laptop.
- You read them through `GET /v1/guests/reviews` on context with the cockpit's token. A shared chat comes back as `conversation`, its turns in order, with the friend's `note` and `flagged`, the index of the answer they marked, or null; a single question and answer has an empty `conversation`. The Sharing panel does not show them yet.

## Using a friend's model

A new install already lists the home box, `hai`, so on the owner's tailnet its model is in the Shared group with nothing typed; removing it in the panel keeps it removed. First tell your box where the friend's box is. Your friend's Sharing panel shows its address (for example `https://their-box.example.ts.net:18710`). In your own Sharing panel, under **friends' models you use**, type a short name for that box and the address, then press **Add**. Only an `https` address on a Tailscale network is accepted; without a port, 18710 is used.

The model menu in the header then has a **Shared** group directly below your local models. It is filled in when you open the menu, by asking each friend's box what it lends, and is not refreshed in the background, because asking can wake the friend's model. Each model a friend lends is a row of its own: the model's name, with the friend's box in grey on the right.

The group's first row, **any shared**, does not name one model: each request goes to one of your own other computers while nothing is answering there and no long job has declared it busy, else to the first friend's model free in the same sense, else to whoever lends anything, your own computers first. The grey word on the row's right says where a request would go now, such as `now hai`; resting the pointer on it names the model too. When neither your computers nor any friend lends a model, the chat says that no shared model is free and nothing is answered; it never falls back to this laptop's own model. A request that lands on a friend's box counts as a friend's model in every way below: their daily limit, the secrets removed and the egress record. One on your own computer stays local. A talk that read your notes or calendar goes only as far as the panel's **a talk that read your notes or calendar may use a model on** setting allows, as for any shared pick (see below). The row appears only while something is lent.

- A model that is available can be picked. Your next messages go to your friend's box instead of your own. The mode switch under the conversation works as it does for your own model:
  - In **agent** mode, your own agent runs on your machine as usual, with your tools, connectors and memory; only its calls to the model go to your friend's box. Each call carries what the agent puts in front of the model: your persona, the memories recalled for the question, the conversation and the results of the tools it ran, with secrets removed first. A turn that uses tools makes several calls, and each counts against the daily limit your friend set for you.
  - In **one completion** mode, only the conversation is sent, with secrets removed first, and the answer is a single reply with no tools.
- A friend's box that lends nothing right now is left out of the menu. The Sharing panel's list of friends' boxes says why, as of the last time the menu was opened; its **check** button asks again.
- Under each friend's name in the Sharing panel, once the menu has asked, a line says what that friend's box is doing. It lists the models the friend lends and marks the one loaded on their box right now with the words "(loaded now)"; the others are installed but not the one running. It says how many requests are already ahead of yours on that box ("2 waiting", or "nobody waiting"), which counts the friend's own use and other friends' requests but never says whose.
- When the friend's box has declared that a long job keeps it busy, the line ends with "busy until 22:40 (about 3 h)", the time on your own clock. A box declares this only while it knows: a line with no "busy" part means nothing was declared, not that the box is free. A friend whose box runs an older version of Pronis sends none of this, so its row shows only the address and whether it lends. The line is refreshed when the menu is opened or **check** is pressed, never in the background.
- If your friend has since changed the model they share, the next message fails with a message naming the model they share now. Open the menu and pick again.
- If they have switched sharing off, the message says so.

Every call you make to a friend's box is written to the egress record, like any other call that leaves your machine.

**Your private material asks first.** Once a conversation holds something of yours, it does not go to a friend's box until you say yes on a card, unless the setting below says **friends too**. That covers what the assistant read from your notes, messages, mail, calendar, contacts or Drive, and anything that looks like personal data or a secret. The card names the model; a yes covers that model for the rest of the answer, and a no stops it there. **any shared** never picks a friend's box for such a conversation on its own: it uses one of your own computers, and asks only when none of them lends a model (under **friends too** it picks as for any other conversation). The same card guards a cloud model. A conversation that holds none of these goes to the friend's box as before, with no card.

**How far a talk that read your notes or calendar may go.** Once a talk has read your notes or your calendar, it is marked as holding them for good (see the Talk page). Under **a talk that read your notes or calendar may use a model on**, the Sharing panel decides whether a friend's model may still answer it. Your own other computers always may (the boxes your box knows as yours, such as `hai` with its Tiiny): they are you, as this computer is. **your boxes**, the default, sets a friend's model aside: the turn runs on this computer's model and a line in the talk says so. **friends too** lets a friend's model answer it with no card, so their box receives your notes when you pick its model. A cloud model is set aside under every choice. If the list of shared models cannot be read when you send, the pick is set aside too. A research run that searches your private notes follows the same rule: with a friend's model picked it runs on this computer's model, and one of its steps says so, unless this says **friends too**.

If the box you ask has unloaded its model to save power ("load when needed" in its model menu), asking what it lends does not wake it. The box answers from its owner's list, with the context window its model had the last time it ran, kept in a file on that box; a model that has never run since sharing began is listed without one. Your first message loads the model, so that answer starts a few seconds later than the next ones.

## Web search

A friend's laptop searches the web with the keyless engines the app ships with, which rate-limit quickly. This box runs one SearXNG instead: the official Docker image as a container, started and kept current by the installer and brought up at each boot, listening on this machine only. It is the search backend of your own agent and of research, and the guest door passes a friend's queries to the same instance. Friends reach it through the door, under their own daily cap (see "What a friend can and cannot do").

A search query is as private as a prompt, so nothing records it: the container runs with Docker's `none` log driver, so `docker logs` and the journal never see a line; the settings file turns off statistics and autocomplete; and a contract test sends a unique query and looks for it in the container log, the journal and every file the service could write. Every search still leaves from your internet address, to the public search engines SearXNG asks.

The version is pinned in one place in the installer. Re-running the installer changes nothing when the tag and the settings are the same, and replaces the container when either changed. Without Docker the installer says which package to install and carries on. The secret key SearXNG needs is made on the box the first time, in `~/.config/pronis/searxng/env` (mode 600), and is never tracked.

Wikipedia, Wikidata and the map engine stay off until the box has a contact address, because Wikimedia's User-Agent policy asks every client for one and SearXNG sends it with each of their requests. Each box sets its own once, with `PRONIS_SEARXNG_CONTACT_URL=https://… ./machine/install/install.sh` (a web page or a `mailto:` address). The installer stores it in that same env file and recreates the container, and later runs keep it.

## The phone app

The phone app does not run its own assistant. When someone on the guest list opens it, the assistant starts on your computer, one per person, and the app talks to it through the same Tailscale door as everything else. Everything the assistant asks of the shared model, of web search and of pages goes back through the door as that person, so their daily token cap, the queue and the guest list apply exactly as on a laptop. Each person's assistant keeps its conversations and settings in a folder of its own on your computer, apart from everyone else's and from yours.

A friend on the phone can chat, answer the assistant's approval requests, use speech, attach a document or a picture, run a deep research and, when you have lent images, ask the assistant for a picture.

Pictures: from 1.0.16 the Image chip above the message box makes every message of that mode a picture request. The app shows the picture in the conversation. The assistant keeps the file in its own folder; from 1.0.17 the app also keeps a copy on the device the first time it shows the picture, so a reopened conversation shows it even when your computer is out of reach. A Save picture button under it puts it in the phone's gallery, in Pictures/Pronis, on Android 10 and later.

Documents: from 1.0.18 the friend can also ask for a document (a letter, a report, a CV). The assistant keeps the Markdown it wrote in its own folder, which for a phone is that login's engine folder on your box. The conversation shows it with Save as Word, Save as PDF and Save as Markdown buttons; the engine makes the Word or PDF file from that Markdown when the button is pressed, and the phone puts it in Download/Pronis (Android 10 and later). On a friend's laptop the same tool runs in their own app's engine, so the document stays on their computer, and each button opens a save dialog.

What stays yours: everything else that would change the assistant (its background agents, connectors, MCP servers, models and channels). The door refuses it for a guest, because the assistant runs with your computer's permissions, so a guest's phone app does not show the Data Sources page at all (your own phone app does). Only the app itself may call the assistant; a web page your friend opens cannot, even though their browser carries their Tailscale identity. For the same reason the app's Settings page on the phone leaves out the sections that belong to your assistant (model source, models, API keys, connected services, the interface layout and the server address) and keeps the friend's own: appearance, memory and answer settings, speech, their conversations and updates (reporting a chat is the thumbs-down under an answer, from 1.0.19).

A deep research shows each step under the question while it runs (the search, each page being read, the claims it gave or why it was dropped), once the phone app is a build that lists them (an older build shows only the search line until the answer). An ordinary chat that calls `research` shows the same steps on the tool's card: the card's line reads the current step while it runs, and opening the card lists them all. The door streams these steps to any caller that asks for MCP progress; the desktop app, which runs its own engine, shows them from the build that carries this engine.

When a chat calls tools, the answer shows only what the assistant wrote after its last tool call: the lines it writes while working ("Let me search…") are dropped from the answer, and its steps stay on the tool cards. An app older than build 1.0.18 still shows those lines. If the phone loses the research partway (the app put in the background, a network change), the app sends the question again when it reconnects and gets the same run back, steps and answer, instead of starting a new one; the answer stays available for 30 minutes.

When your computer cannot be reached (it is off, asleep or the door is stopped), the app says it is waiting for your computer, asks the friend to check that Tailscale is on on their device (a phone with Tailscale off cannot be told apart from your computer being off), and still lets the friend send. Each message is kept on the phone marked "Waiting to send", survives the app being closed, and goes out as one message once the door answers again, while the app is open. A refusal from the door (you are using the model, their daily limit, the box is locked) is not "offline": the app says why instead.

From 1.0.20 the desktop app behaves the same way. It opens even while your computer is off. Its own engine starts without the door, and a friend sees "Waiting for <your name>'s computer" above the message box (your first name as the door last gave it), with their messages marked "Waiting to send" until the door answers.

Updating the phone app: when Settings or the banner shows a new version, one tap downloads it inside the app, checks its size and its SHA-256 against what the door's `android.json` lists, and hands it to Android, which asks to confirm the install. The first time, Android asks whether the app may install apps; the app opens that setting and says so, and the next tap installs. A file that does not match is refused and nothing is installed. An APK published before this change has no checksum in its manifest, and an app from before it opens the download in the browser as before.

While the app runs, a finished answer raises an Android notification if the friend has switched to another app. Inside the app, a friend gets one kind of notice only: that the app cannot reach its engine. Agent runs, approvals and the other sources stay quiet unless they turn on Settings → "Show advanced pages". Every notice, the pop-up and its row in the list, has a × that closes it, and a closed notice does not come back for the same outage.

Each friend's assistant, and the research a friend's question starts, run inside the same sandbox as the benchmarks and the coding lane: the friend's own folder is the only place they can write, they cannot see your home folder, your vault or other friends' folders, and they reach only the internet and the door. A box without the sandbox tools (bwrap, and a pasta recent enough to keep your local services out) starts no assistant for friends, rather than running one unsandboxed; while that lasts, the Sharing panel says so under its switch, with the reason.

An assistant unused for 30 minutes stops, and the next request starts it again, which takes some seconds. At most 4 run at once; when a fifth person arrives, the one idle longest is stopped, and if all 4 are mid-answer the newcomer is told to try again shortly. Your own phone gets an assistant too, even with sharing off. These are settings of the door: `PRONIS_GUEST_ENGINE_IDLE_S`, `PRONIS_GUEST_ENGINES`, `PRONIS_GUEST_ENGINE_START_S`, `PRONIS_GUEST_ENGINE_ROOT` and `PRONIS_GUEST_ENGINE_COMMAND`.

The app installed by default is the simplified staff app, without upstream's "Share your savings" prompt. `scripts/android/build-apk.sh` in EvolveJarvis builds it for your door (`OPENJARVIS_GUEST_DOOR`); `OPENJARVIS_FULL_APP=1` builds the full app for your own phone. The door must be served on your tailnet at its port (`tailscale serve --bg --https=18710 http://127.0.0.1:18710`) for a phone to reach it.

## Who may call @jarvis in your chats

With the Messages addon on, the bottom of the panel lists the people besides you who may start `@jarvis`, `@claude` or `@axela` in a chat you share with them ("People you trust" on the Messages addon's "@jarvis in your chats" page). Each line shows the name you gave them, their chat network and Matrix id, a tick for each word they may call, and their tools, folded under "tools", where "(the default)" means you never narrowed them.

To let someone in, type a name for them and their Matrix id (in Messages, click their name or picture on one of their messages, not the chat's name at the top, and choose Copy User ID; it looks like `@whatsapp_lid-…:your-server`) and press Add. A new person may call `@jarvis` only; tick more words on their line. A tick takes effect on their next message, with no restart. Remove asks for a second press before it takes the person out.

The list is the `[people]` part of `~/.config/pronis/jarvis.toml`, which you can still edit by hand: the panel changes only the lines a change names and leaves your comments where they are, and your own edits show in the panel within a minute. A change the file would not accept, or a file the panel cannot safely edit (a person written on one line, a tools list spread over several), is refused with a note under the list, and the file is left as it was. People in the older `trusted` list are shown but can only be changed in the file.

## In a browser

A friend who does not want to install Tailscale or an app can open your assistant in a browser instead. They go to an address you give them, such as `https://ai.example.org`, sign in with their Google account, and land in the same assistant the phone app shows. Their chats and files stay in their own space on your box, one per person, and the model, daily limit and tools are the ones their entry in your friends list allows.

Two lists decide who gets in, and a person needs both. The first is the list of test users of your Google Cloud project: the app stays in Google's Testing mode, so only addresses you add there can sign in, up to 100 of them. The second is the friends list of this panel, which holds the same Google address and the daily limit. Your own address is refused on the web on purpose, because the web door would otherwise give your full access to anyone who learned your Google password; you use the cockpit.

Voice and Talk are not offered in the browser yet. The page loads nothing from other hosts: no trackers, no analytics, no fonts or scripts from elsewhere, and the browser is told to refuse them. Only the sign-in goes to Google, which sees that each person signed in. The site rebuilds itself on the daily sync when the app changes, and it is down whenever the box is asleep, off or away from your router. It is off until you switch it on in the panel's **open in a browser** row, which also says whether the site is off, saved but not applied yet (press **Run setup**), on, or stopped. While the site is on, a line under that status says how many requests it turned away today, split into another country, a known-bad network and too many requests; it shows only counts, never an address or a page, and reads "not available" when the log cannot be read. The client secret you type there is kept readable only by you and is never shown again. A friend who uses only the browser shows "no device of this login seen" beside their name, since they have no Tailscale device. To set it up, follow [How to open your assistant to friends in a browser](how-to/web-access.md).

## Not built yet

- **A chat for people who do not run Pronis.** For friends who are not technical, the plan is the OpenJarvis desktop app on their own computer: a chat window much like Claude Desktop, made for local models, pointed at your box.
- **Other programs as clients.** The door speaks the OpenAI chat format only. Claude Desktop and Claude Code cannot be pointed at it.

## What the Trust panel shows

One line says what you are lending, for example "Sharing with 2 people; finish policy; NVIDIA-Nemotron-3-Nano-4B", or "Not sharing". The column is narrow, so the line ends in "..." when it does not fit and the model name comes last; hover it for the whole line. The hover also reminds you that calls to a friend's box are in the egress record.

## Settings

| What | Where | Default |
| --- | --- | --- |
| On or off, policy, shared models, friends and their daily limits | `~/.config/pronis/sharing.json` (`PRONIS_SHARING_FILE`), written by the Sharing panel | off, finish, nobody |
| The longest answer a friend gets, in tokens | **longest answer** in the panel (`max_tokens` in `sharing.json`) | 4096 |
| The largest request a friend may send | **largest request**, in MB, in the panel (`max_body_bytes`, in bytes) | 4 MB |
| How many requests one friend may have running or waiting | **requests at once** in the panel (`requests_per_login`) | 1 |
| How long a friend waits behind you: strict, or turns, and after how many of your requests a friend's turn comes | **strict** or **turns** under "when you and a friend both want the model" in the panel (`priority`), and **a friend goes after this many of your requests** (`guest_turn_after`, open only for turns) | strict, 3 |
| Whether your background jobs (dream tick, mail rating, prospect jobs) wait for your own requests and for friends on this machine's model and its box | **everyone**, **only you** or **nobody** under "background jobs give way to" in the panel (`background_yield`) | everyone |
| Whether background jobs slip between your own job's requests or wait until you have been quiet for two minutes | **take turns with you** or **wait until you are done** under "when you use the model, background jobs" in the panel (`background_wait`: `turns` or `absolute`) | turns |
| Which boxes may answer a talk that read your notes or calendar | **your boxes** or **friends too** under "a talk that read your notes or calendar may use a model on" in the panel (`private_talks`); your own boxes always may, a cloud model never | your boxes |
| How long a friend may wait in the queue | **longest wait for a friend**, in minutes, in the panel (`queue_wait_s`, in seconds) | 10 minutes |
| How many web searches one friend may run a day | `daily_searches` in `sharing.json` | 200 |
| Which memoryfield pages friends may search and read | `pages` in `sharing.json`, a list of categories; `[]` lends none | `skills/hai-write`, `skills/hai-think`, `skills/hai-research` |
| The search service friends search through, or none | `PRONIS_SEARXNG_URL` on `context` (empty turns friends' search off) | `http://127.0.0.1:18711` |
| Whether another program on the graphics card holds friends back | `gpu_yield` in `sharing.json` (`false` turns it off) | on |
| Whether another program on the graphics card unloads the model | `gpu_unload` in `sharing.json` (`false` turns it off) | on |
| Programs that never count as using the graphics card | `gpu_ignore` in `sharing.json`, a list of program names as `ps -o comm` shows them | none (Pronis's own model server never counts) |
| The port of the door | `PRONIS_GUEST_PORT` on `context` | 18710 |
| The folder the guest app's updates are served from | `PRONIS_GUEST_UPDATES` on `context` | `~/.local/share/pronis/context/guest-updates` |
| The friends' boxes you use, each a name and its address | `~/.config/pronis/remotes.json` (`PRONIS_REMOTES_FILE`), written by the Sharing panel | the home box `hai`, written once by the installer while the file is absent (never on the home box itself; `PRONIS_HOME_DOOR=` skips it, or names another door) |
| Which of your own boxes are lent | `boxes` in `sharing.json`, a list of the names in `~/.config/pronis/boxes.json`; written by the panel's tick | none until sharing is switched on |
| Whether friends may have images drawn on your box (`POST /v1/images/generations`, Z-Image-Turbo on the Tiiny only, never a cloud model) | `images` in `sharing.json` (`true` turns it on; also needs the box in `boxes`); an image holds the box for seconds, so chats wait for it. It decides only for friends: your own pictures, from any of your computers, are always drawn (`docs/models.md`) | off |

## Technical details

**Introduction.** The cockpit side is `surface/src/surface/handlers/sharing.py` and `surface/cockpit/sharing.js`. The door a friend's request arrives at lives in `context` (`guests.py`); the plan and its reasons are in `docs/plans/2026-10-30-sharing-inference.md`.

**What a friend can and cannot do.**

- The door serves the memoryfield pages at `POST /mcp`, the standard MCP protocol, with two tools, `pages_search` and `pages_read`.
- The research method is a third tool at the same address, `research`.
- The updater key of a guest app is documented in `engine/docs/desktop-auto-update.md`; the door serves its updates at `GET /updates/<file>`, and logs each check in `context`'s journal.
- The same `pages_read` tool serves the two app guides, `docs/guest-guide.html` and `docs/borrowed-ai.html`.
- The desktop guest app's assistant saves what a friend asks it to remember with its `remember` tool, into `memory_facts.jsonl` in the engine's folder. The app writes `[memory] extract = false`.

**Who goes first.**

- The app's busy check is `GET /queue?model=…` (counts only).
- The drain time when the door restarts is `PRONIS_GUEST_DRAIN_S`.
- Before 2026-11-13 a friend's turn request joined the end of the Tiiny's own line, so a friend let in on their turn still waited behind every request of yours queued at the box.
- Since 2026-11-13 the door sends a message carrying a picture to the box lent to that friend whatever model the app named. With no box lent it refuses the message with `no_vision`.
- The app keeps pictures on the friend's device in IndexedDB (from 1.0.16).

**What you can see of a friend's work.** The model server's monitoring page is `/slots`. Feedback chats are stored in one pool, `~/.local/share/pronis/context/guest-reviews.sqlite3`.

**Using a friend's model.** The context window is `context_length`, kept in `~/.local/state/pronis/door-windows.json`.

**Web search.** SearXNG is the official Docker image as the container `searxng` (D.100), started and kept current by `machine/install/install.sh` and brought up at each boot by `pronis-gateway.service` (Docker's daemon may start only on demand), listening on `127.0.0.1:18711` and nowhere else. Friends reach it through the door's `GET /v1/search`. The contract test is `machine/contracts/test_searxng_keeps_no_query_log.py`. The version is pinned as `SEARXNG_TAG` in `install.sh`.

**The phone app.** Each person's assistant keeps its files in `~/.local/state/pronis/guest-engines/`. The Image chip's turn offers the model only `image_generate` and requires it, and if the model still answers in words the engine calls the tool with the friend's own words. The document tool is `document_write`. Before 1.0.20 the desktop app stopped at "Could not reach your custom inference server" after 15 seconds when the computer was off; its own engine now starts with `jarvis serve --allow-engine-down`, whose `/health` answers 503 until the door is back.
