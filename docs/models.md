# Choosing the model

One picker, drawn the same everywhere, and one list behind it. The cockpit has five places where the owner chooses what answers. The play button left of the Local model panel's **?** plays a short narrated tour of it ([The tour](surface.md#the-tour)).

Every picker lists models, built from the tiers of `background/tiers.toml` (and, in the header, the GGUFs on this computer), with the same names, in groups always shown in the same order: in the header only, `best` (a model chosen per turn, below); `local` (this computer), one group per box of your own, `shared` (friends' models), `cloud` (paid per token through OpenRouter), then `subscription` (a Claude tier, flat-rate). A model a picker cannot run is left out of that picker (D.90); a model the Talk limit rules out stays in the header's list, greyed, with the reason on its row (below).

Clicking a picker opens its menu under it. Each row starts with a dot that says whether the model is ready: green when it is loaded on its machine and answers right away, blue when its box is busy answering someone's request, hollow when it is not loaded, so the first answer waits while it loads. A grey word on the right says the same in words: `loaded`, `busy`, or `loads on pick` for a model on this computer or your own box, where picking it loads it there and unloads the one loaded before. A friend's model shows whose box it is, then its state (`friend · loaded`, `friend · not loaded`, `friend · busy`); a friend whose box does not report it shows only the name. "any shared" takes the dot of the model it would use now. The model in use is teal, with a bar on its left. A box such as a Tiiny rests between requests (see its page), and while it does, its group's heading says so on the right, counting down while the menu is open (`resting 0:40`), with the number of requests waiting for it (`2 waiting`). While a benchmark runs a task on the box, the heading says `bench running`; a friend who picked another model than the one loaded there waits, without an error, for the gap between two tasks, and the heading counts them (`1 waiting for a gap`). In that gap the friend's model loads and answers, and the benchmark's own model is loaded back before its next task starts. A name too long for the menu ends in "…"; resting the pointer on it, or moving onto it with the arrow keys, shows the whole name and what picking it does. Typing filters the rows by name, grey word or group. The arrow keys move, Enter picks, and Escape closes the menu without changing anything.

## The five pickers

- **Header, left of the GPU dot.** The model that answers cockpit chat. Its button shows the name only, without a dot: the GPU dot beside it already says what this computer and its box are running. The menu holds:
  - `no model` (stops the local backend);
  - `load when needed` (idle sleep);
  - `share with friends`;
  - `transcribe on <box>` (the microphone's words are transcribed on your own keyed box; shown only when you have one, and the Talk page says more);

  These four come last, under **settings**, each with a small switch that is lit when it is on. The models come first.

  **best** heads the models. With it picked, each turn you send goes to the model that fits it, chosen when you send it ([Best: a model per turn](#best-a-model-per-turn)).

  The `local` group lists the GGUFs on this computer by name, and picking one loads it. How the chat runs on it, agent (the engine chat, with its tools and memory) or one completion, is the switch beside the compose box ([Talk](talk.md)); a cloud or subscription pick answers with no tools (below). Left out: omp agents (they cannot answer without tools), a cloud model no context route serves, and everything that leaves the box while privacy mode is on. The pick survives a gateway restart.

- **Coder, "reasoning" menu.** The tier that plans a coding run. Only tiers marked as planners are listed (an omp agent cannot promise not to write). "reasoning: auto" leaves the choice to the lane.
- **Coder, "coding" menu.** The one tier every task of the run uses. "coding: auto" leaves it to the plan.
- **Morning page, beside the write-again arrow.** The model that writes the direction and the reflection; applies on the next write. The local tier is the request the brief always sent. **any loaded, box first** and the models on your box are offered too, as in the Background panel. omp agents are left out, as in the header, and so are cloud tiers: context lets only the gateway drive a cloud model, and the brief does not run as the gateway.
- **Background panel, one per job.** The tier a job's model calls run on. Only a job that calls a model shows it (`prospect-event`, `prospect-news`, `bridges-update`, `work-summary`, `inbox-drafts`, `meeting-inbox`), once its `model` is set: by the shipped default, or by this machine's own choice, which the picker writes. Every other job shows nothing there.
  - Under **local**, beside the loaded GGUF's name, the picker offers **any loaded, box first**. Each call goes to the chat model running on your inference box (a Tiiny plugged in by USB, `~/.config/pronis/boxes.json`) when one runs there, then to one running on a box plugged into another of your computers on the tailnet. The local-model jobs (`prospect-event`, `prospect-news`, `work-summary`, `inbox-drafts`) ship on it. Which model answered is whatever runs on the box at that moment; the header's box rows choose it.
  - When no box runs a chat model, for example just after it was switched on, the call starts the model the box last ran (this computer's box first, then another computer's) and is answered once it runs, which takes up to a minute. The laptop's own model answers only when no box is reachable (unplugged, locked, no key, the other computer off, or its box answering busy) or a box has never run a chat model.
  - A job that takes one completion (all of these but `bridges-update`) can also name a model on the box itself. Opening its menu lists the box's models in a group named after the box, the loaded one with a green dot, and picking one that is installed but not loaded loads it there, as the header does. A job named onto one model fails while the box runs another, so **any loaded, box first** suits a job that does not care which.
  - An agent job (omp) cannot run on a box model yet: omp's `door` profile names its models in advance.
  - `meeting-inbox` takes only a box model (**any loaded, box first** or one named), reached through the owner door (`~/.config/pronis/door`) from whichever machine runs it. When no model runs on the box it fails the run rather than fall back to the machine's own model.

OpenJarvis's own model picker (the model name near the top of its left menu, in the browser and in the desktop app) has a **Download** tab listing models to pull from the Ollama registry. It shows only the models whose download fits the memory this computer can give one: the graphics card's memory when there is one, otherwise about four fifths of the RAM left after 4 GB for the system. The line under the list says how many larger ones are hidden. **Or enter any Ollama model name** still pulls any model you type.

## The Talk limit

At the foot of the header's menu, always in view while the list above it scrolls, **Talk may use** holds four choices for which models Talk may use at all, for every conversation, the phone's and voice included. Only one holds at a time, and it applies to the next message, with no restart:

- **No limit**: any model. A computer where nobody chose has this, so an update changes nothing.
- **No cloud**: models on your own computers, this one and your other boxes, and on friends' computers. A model paid per token and the subscription are both out.
- **Paid cloud**: your own computers, friends' models and models paid per token through OpenRouter. Never the subscription.
- **Subscription**: your own computers, friends' models and the flat-rate subscription. Never a model paid per token.

Whether a friend's computer may answer is decided by your privacy settings, not by this limit, so it is the same at all four choices, and the line under them says which holds now. Privacy mode set to keep everything on your own machines keeps friends' computers out ([Trust, approvals and spending](trust.md)), and a conversation that holds your private material asks before it goes to one unless the Sharing panel says **friends too** ([Sharing](sharing.md)).

A model the limit rules out stays in the list, greyed, with `outside the limit` on the right and the reason when you rest the pointer on it; the arrow keys skip it. It cannot be picked. If your saved pick is one of them, the header shows the local model answering meanwhile and the saved pick answers again when the limit allows it. `best` never chooses a model the limit rules out: at **No cloud** and **Subscription** it chooses among your own computers only. The `code` tool, which Talk uses to start coding work, refuses a runner when a model it would use is outside the limit. The `learn` tool is refused at **No cloud** and **Subscription**, because a learning run drafts its skill on a model paid per token. A research run Talk starts at those two limits skips the step that ranks the search results, so it reads the first results instead. Research uses the model picked in the header, for the ranking too, only when the limit allows that model, wherever you start it; otherwise the local model does the run. The learning that runs in the background is separate: it ranks its search results on DeepSeek V4.1 Flash. A background job or coding run that Talk did not start is never touched.

The limit is about models. It does not stop web search: a search still runs at **No cloud**, and the menu says so beside the four choices. A settings file that cannot be read counts as **No cloud**, so a damaged file never opens more than you chose; the menu marks it `file damaged`, the log says why, and choosing a value writes the file again. Each part of Pronis updates on its own, so a computer whose context is still older than the limit does not offer the four choices until it has updated; a limit already chosen stays shown there, so you can lift it.

## The GPU dot

The dot just left of the header's model picker is the NVIDIA card. Faint grey means the card is asleep and draws nothing. Green means it is awake for the local model, and a steady glow around it means the model is generating. The dot never moves. Blue means some other program holds the card, which keeps it awake (about 6 W) for no model work; hovering the dot names each program holding it.

Hovering the dot says how long the card has been on, which programs hold it, and who asked the local model. The asker is the task a caller named (`morning`, `research`, a background job's id), the caller's own name when it named none (`surface`, `gateway`), or `context` for context's own work, such as counting a request's words before forwarding it. The model unloads 90 seconds after its last request, so the last asker stays named until the card is released. The desktop bar's GPU label shows the same names; how a caller names its task is in [Small questions, then one answer](local-model.md#seeing-who-is-using-the-model).

With a box configured (see below), a second ring round the dot means a model is loaded on the box: grey while it waits, teal while it answers a request, and the hover adds a line such as `tiiny: Qwen4-35B-A3B-Uncensored running`, `tiiny: no model running` or `tiiny: is starting up or locked; …`. The box state is refreshed every 30 seconds by asking the boxes plugged into this computer alone, never a friend's, so a box just plugged in can take that long to show. With no box configured there is no ring and no line.

## Chatting on another tier

Picking a Claude tier in the header sends the chat as one read-only call with no tools and no memory. The turn never passes through the engine, so nothing of it reaches long-term memory. It runs only with privacy mode confirmed off: an unreadable ledger refuses the turn, since the turn leaves the box. Every turn is recorded as a run of its own kind, which is how the Trust panel counts them apart from coding runs.

Picking a cloud tier sends the turn up context's escalation lane as the gateway, on the purpose whose route is that tier's model. A cloud tier whose model no route serves is left out of the menu; to chat on it, point a route at its model or add a tier for a routed one.

## Best: a model per turn

With **best** picked in the header, each turn asks context once which model should take it. context reads your words and sorts the turn by the kind of work it is (code, research, reasoning, a chat with you, or memory) and by whether it is light or heavy. It then takes, among the models that answer now and are cleared for that kind, the first in your ranking for that kind and weight, or by default the biggest: for a light turn the biggest one already loaded, so it does not wait for a model to load, and only when none is loaded the biggest one that must load first. The turn, with its tools if any, stays on that model to its end. A spoken turn and a turn from the phone go the same way.

A talk keeps the model it is on while the kind of work stays the same, the turns do not get heavier, and the model still answers; otherwise the next turn is chosen again. An answer from a cloud model is never kept: the next turn is chosen afresh.

Under each answer, at the end of its row of buttons, grey text names the model that answered (`via qwen3.6-35b`); resting the pointer on it, or moving onto it with Tab, shows why it was chosen (`human · light: qwen3.6-35b on tiiny, kept from the last turn`).

- A talk that read your private data (notes, calendar, past talks, mail, chats, contacts, Google Drive) asks for a model on your own computers only, so its turns never leave them.
- When context cannot answer (it is restarting, too old to know best, or slower than 8 seconds), the turn goes to the model loaded on this computer, and the line under the answer says why.
- A cloud model is chosen only through a route context serves, under its caps and ledger; with privacy mode on, never. When no route takes the model context named, the loaded model answers.
- An `@jarvis` talk answers from its own agent whatever the pick, as before.

## The Trust panel's subscription lines

- **`subscription chat N turns today · 5h x% · 7d y%`.** Turns answered on the subscription today, and how much of Claude's five-hour and seven-day windows is used. Hovering shows the list-price equivalent of the day and month. It is not money: the subscription is flat and no cap refuses it. The two shares come from Claude's own report after each call. They are the account's (your interactive Claude Code counts), unknown until the first call since the box started, and a window that has reset is dropped, never shown stale. `usage unknown` says so.
- **`subscription limit [  ] %`.** Optional, off when empty. Once a window is at or over this percent the chat refuses a subscription turn and says which window, its percent and when it resets. Only the cockpit may change it. The share is known only after a call, so the first turn past the limit is the last one allowed, not a prediction.

## The Local model tile

The **Local model** tile on the system page answers the first question about the local brain: is there a model on disk to answer with. It reads the llama-server unit to learn which GGUF file the unit is set to serve, and looks for that file.

- **No model on disk.** The tile says so and names the model the unit is set to serve, with the command that fetches it (`machine/install/model-backend.sh --dry-run`). Under "Already in that directory" it lists any other model files found beside the missing one, which is what a swap would have to choose from.
- **A model on disk.** One line, such as `This computer: Nemotron-….gguf — 2.92 GB, 32768 token window`: the model this computer serves, its size in gigabytes and its token window (raised in `pronis-llama-server.service`; hovering the line says so). When the llama-server program is missing, a hint under it says to run `machine/install/model-backend.sh`. The other model files on this computer are not listed here: each has its own row under **What each model may do**.
- **Each model box.** Under that, one line per model box whose models are listed below, such as `tiiny: Qwen4-35B-A3B-Uncensored`, names the models it is running now, or says `no model running`.

The header's model menu (above) is the way to switch between GGUF files already on disk without editing the unit.

## Your own box on the USB link

A small inference box, a Tiiny Pocket Lab for example, joins your laptop over a USB-C cable and shows up as a network link of its own. Each time you open the model menu (and when the cockpit's setup card is read), Pronis looks for such a box on that link and writes the one it finds into `~/.config/pronis/boxes.json` under the name `tiiny` (a second box becomes `tiiny-2`). If the box gets another address the next time it is plugged in, the same entry is updated.

The one thing the box cannot tell the laptop is its API key. Until you give it, the setup card says "A Tiiny is plugged in by USB" and offers a field. The key is stored in `~/.config/pronis/credentials/box-<name>`, readable by you alone, and is never shown again by the card. To get it:

- On Linux the key comes from Tiiny's own command-line tool. Install it once with `curl -fsSL https://tiiny-cli.tiiny.cloud/install-linux.sh | bash` (it lands in `~/.local/tiiny/bin`, which the installer adds to the PATH of bash but not zsh), run `tiiny auth key`, paste what it prints into the field and press Save key.
- A box that is new first needs `tiiny connect <its address>`, `tiiny init` and `tiiny login`. `tiiny init` creates its account and asks how a forgotten password is recovered: by email, which needs the box on Wi-Fi through `tiiny wifi connect`, or on the box only, where a forgotten password cannot be recovered.
- On Windows and macOS the TiinyOS app does the same, and shows the key under Settings, API Key.

With the key saved, the menu shows a group named after the box, directly below **local**: every chat model installed on the box, the one loaded there with a green dot and the word `loaded`. Picking one that is not loaded loads it on the box, in place of the chat model it ran, which can take a minute or two; chat then answers there. The laptop's own model stays loaded meanwhile, so picking it again in **local** points chat back at once, without reloading it. A model on your box chats the way a friend's does: as the agent, with your tools and memory on this laptop and only the model calls going to the box, or as one completion. It counts as local: nothing is redacted or written to the egress ledger, and privacy mode allows it, because the link is a cable between your own two machines. The phone's Talk answers on this same pick.

When one of the box's models is your pick, the menu asks for that list as soon as the cockpit loads rather than when you first open it, so after a refresh the header shows the model under the box's name and keeps it. If that first ask fails, as it does while context is restarting, the cockpit asks again every 3 seconds, up to 10 times, so the pick briefly shows as a lone row named `box: model` and then moves back under the box's name.

A box that is unplugged, locked or has no key is left out of the menu; the Sharing panel's tick for it says why. When the box you picked a model on starts running another one (a job, a friend's pick or the box's own app swapped it), your pick moves to the model it now runs within about 30 seconds, so the header names the model that answers and chat goes on there. While that box is not answering, chat moves to the local model, whichever is loaded with the box first (the header shows it and says why on hover), never to a cloud one. Your pick is kept, and the box's model answers again once it is back. Picking another model meanwhile replaces the pick.

Once a box answers after being switched on, it runs no chat model. A request that names one of its models (your header pick, or a job named onto it) starts that model first and is answered once it runs, which takes up to a minute (the 35B took 42 seconds after a power-on and 15.6 seconds after a stop). A request never stops a model running there to start its own; it is refused instead.

A laptop with a box can go without a local model of its own. Anything that names no model (the Morning text, reply drafts, the engine's default, the coding lane's bottom rung) asks context for "whichever local model", which answers on the box first and only falls back to the laptop's own model when no box is plugged in. To stop the laptop's model from ever loading, add a drop-in `~/.config/systemd/user/pronis-llama-server.service.d/off.conf` holding `[Unit]` and `ConditionPathExists=/nonexistent/hai-local-model-off`, then run `systemctl --user daemon-reload` and `systemctl --user stop pronis-llama-proxy.service pronis-llama-server.service`. From then on systemd skips the server ("unmet condition"), and a request that would have needed it gets an error instead of the small model. The engine still starts, because context's model list then names "any-local". The doctor reads the same file: it reports the model endpoint as turned off, without asking it (which would start the model), and the cockpit shows no impaired chip for it; the setup card counts the model step as done. The **local** group in the menu still lists its files, but picking one fails while the drop-in is there. Delete the file and reload to bring the laptop's model back.

If the card never offers the key field, the box did not answer on its discovery port. For its first few minutes after being switched on, the box refuses everything, exactly as it does while locked, so the two read the same: "starting up or locked". If that lasts past a few minutes, the box keeps its data encrypted and has not been unlocked since it was switched on. Pronis unlocks it by itself: each minute it asks Tiiny's command-line tool whether the box is locked and, if so, runs `tiiny login`, which needs no password once you have logged in there once. If it still reads locked, run `tiiny login` in a terminal yourself.

## Your other boxes on the tailnet

Every computer of yours that runs Pronis can use the models of every other one: its own model, and the models of a box such as a Tiiny plugged into it. Nothing needs setting up. Each time you open the model menu, Pronis asks Tailscale which other computers on your tailnet belong to you (the same login as this one, switched on, and not a tagged server) and asks each of them, through its sharing door, what it runs. A computer that does not answer, like your phone, is left out.

Each such computer is a group of its own in the menu, named after it, directly below **local**: first the computer itself, such as `hai · now Qwen4-35B-A3B-Uncensored`, then the models of any box plugged into it, the one loaded there with a green dot. Picking a box model that is not loaded loads it there first, which can take a minute or two. Chat then answers there; this laptop's own model stays loaded, and picking it again in **local** points chat back. Picking the computer itself instead answers on whichever model it answers with at the time, so the pick holds when that computer's model changes; `now` names that model, the one a box plugged into it runs, or the one it would start, else the computer's own.

The other computer knows it is you from the login Tailscale puts on the request, so it serves you whether its sharing is on or off, with no daily limit, and your requests go before any friend's there, as they do on this computer. It counts as local: nothing is redacted or written to the egress ledger, and privacy mode allows it, because the link is Tailscale's encrypted tunnel between two of your own machines. If an entry in your list of friends' boxes has the same name as one of your computers, your computer is used.

The computer's own row also says what it is doing: `· hai in use` while a request answers on it or on a box plugged into it. A box such as a Tiiny answers one request at a time for all its models, so while the computer is in use or busy, each of its models' rows adds `· busy`, so no model on it reads as free, and its hover sentence says how many requests are ahead of yours, the one answering now included, or that nothing is. When a long job such as a coding benchmark has declared when it will be done, the computer's row says `· busy until 14:40` instead, in this computer's time. The hover sentence adds that you can still pick it: your request is queued with the job's calls, so expect it to take longer than usual. A computer only says busy-until when a job declared an end: no time is guessed, and a row without one does not mean the computer is free. A computer still running an older Pronis sends none of this, and its rows look as before. Your friends see the same figures for your models, on their own line in their Sharing panel.

When two of your other computers could both answer a job sent to **any loaded, box first**, Pronis sends it to the less busy one. Each computer's door reports two counts: whether its model is answering right now (0 or 1) and how many friends are waiting; it never names who. If either computer does not answer within a second, the choice falls back to the usual order, so a slow link never hides a computer, and equal counts keep the usual order too. Boxes plugged into this computer are still taken in the usual order.

Pictures follow the same path. With the Image chip on in the web chat or the desktop app, the assistant's `image_generate` tool asks context on this computer for a picture. A box that draws pictures (the Tiiny, with Z-Image-Turbo) plugged in here makes it; otherwise the computer of yours that has one plugged in makes it through its door, as you, ahead of any friend. When no such box is reachable, the tool reports that no AI box that draws pictures is reachable. When the tool itself is missing from this computer's tool list, the chat answers in one line that it is not available, without sending the message to the model. A phone or a friend's app with a door address set still asks that door directly.

A picture can also be drawn from pictures. When the message that asks for an image carries one or more (at most 10), they go to a second model that reads them, Qwen-Image-2.1 (`PRONIS_IMAGE_EDIT_MODEL`), and every other request goes to Z-Image-Turbo (`PRONIS_IMAGE_MODEL`). The web chat, the desktop app and the phone app all do this, because the choice is made behind the door: a request to `/v1/images/generations` with `images`, a list of `data:image/...;base64,` pictures, is drawn from them. The assistant can also name a picture from an earlier message. Three things differ from a picture drawn from words: it takes minutes instead of seconds, its width and height are multiples of 32, and on a Tiiny the model does not fit beside a large chat model, so the chat model is stopped and the next message waits while it starts again. Install Qwen-Image-2.1 from the TiinyOS model store first; until then the assistant describes your pictures in words to Z-Image-Turbo, as before. Qwen licenses Qwen-Image-2.1 for non-commercial use only. Name another model that takes `images` in `PRONIS_IMAGE_EDIT_MODEL` for commercial work, or leave it empty to switch this off.

Videos work the same way. With the Video chip on, beside the Image chip, the assistant's `video_generate` tool asks the door for a short video (5 seconds at 1280x704, or the closest size the model makes, unless the request says otherwise; at most 10 seconds). The Tiiny makes it with whichever video model is installed on it (the running one first; `PRONIS_VIDEO_MODEL` names one instead), never a cloud model; with none installed, the door answers that no video model is on the box. A picture attached to the chat can be the video's first frame (at most 10 MiB, `PRONIS_VIDEO_IMAGE_MAX_BYTES`), and its last frame too when the model takes one. Pictures can also be an inspiration, for a style or a character: a first frame is then drawn from them by the model that draws from pictures (Qwen-Image-2.1, above), and the video starts from that frame. This is what happens with several pictures in one message, or when the assistant judges that the picture is not the scene itself; one picture alone is filmed as it is. It takes two jobs instead of one, so it is longer, and a friend's daily count goes up by two. The door starts the model when it is not running, holds the box for the whole video (minutes; chats on that box wait) and gives up 15 minutes after the box was free to start it (`PRONIS_VIDEO_TIMEOUT_S`); a second video asked for meanwhile waits for the first, at most 7 and a half minutes of those 15, and is then refused as busy. A video made without sound then gets instrumental music: the video model is stopped, the box's music model (ACE-Step, `PRONIS_VIDEO_MUSIC_MODEL`, empty for none) composes it in one to four minutes, and the models that ran before the video come back, unless you picked another chat model meanwhile, which then stays. A chat model that was already stopped to draw a first frame starts again at the next message. The default is a slow cinematic cello and choir that swells through the video; ask for another mood, or for no music. If the music fails or is not there within 5 minutes of the video (`PRONIS_VIDEO_MUSIC_TIMEOUT_S`), the video arrives silent and the assistant says so. It needs the music model on the box and `ffmpeg` on the computer the box is plugged into. The assistant is told what that model can make (its sizes, its longest length, whether it has sound and which pictures it takes), so it can say when a request is past it; the box says this only while the model has run since the last restart, and until then a request past a limit is refused in words. The chat plays the video when it is done. The chip shows only when the door says videos are available to you: for you whenever the box has a video model, here or on another of your computers; for a friend only with the tick in the Sharing panel. The model menu names the model that draws pictures and the one that makes videos, and whether each is running on the box.

A web app you run can use the same door from a browser, with no key: a page served by one of your own computers over the tailnet (`https://<computer>.<tailnet>.ts.net`), by the computer the browser runs on (`http://localhost`), or bundled inside an Android app. It sends its chat to `https://<computer>.<tailnet>.ts.net:18710/v1/chat/completions` with the model named as the door lists it (`box/tiiny/...`), and a recording to `/v1/audio/transcriptions`, which the box's speech model hears. Any other website gets no answer it can read, because opened on one of your devices it would otherwise reach your models as you. The model `local` on that door (the one the phone app asks for) answers like a job on **any loaded, box first**: a box model running on that computer or another of yours, else the model a box last ran, started first, and only then that computer's own model.

The engine's own speech-to-text (the microphone on the OpenJarvis page) takes the same route on a computer with an NVIDIA card: its recordings go to the door, which hands them to the GPU transcription worker. That worker loads Whisper on the card for the first clip and exits after six minutes without one, so the card is free again. The engine does not keep its own copy of Whisper there. A fresh install writes this as `[speech] backend = "openai"` in the engine config, and a computer installed earlier is offered it on the setup card, as "speech". A computer with no NVIDIA card keeps the engine's own Whisper, running on the processor, because its door may have nothing to transcribe with.

## A model server on your tailnet

Besides the Tiiny on its USB link, a box can be any of your own computers on your tailnet (one your Tailscale account owns, not a friend's shared in) that runs only an OpenAI-compatible server, for example llama-server published with `tailscale serve`. Mark it `"kind": "openai"` in `~/.config/pronis/boxes.json`, with the HTTPS address `tailscale serve` gives it:

```json
{
  "boxes": {
    "studio": { "kind": "openai", "url": "https://studio.your-tailnet.ts.net" }
  }
}
```

Its models then appear as `box/studio/<model>` beside the Tiiny's and count as local: nothing is redacted or logged as leaving, so list only a computer you control. Your requests go first there and guests wait, as on the Tiiny. If the server wants a key, save it as `~/.config/pronis/credentials/box-studio`; with no file, none is sent.

An `openai` box only lists its models and answers chats. It cannot load or switch models, speak, transcribe or draw, and what it lists is what it is running. Pronis does not turn its thinking off, so start its llama-server with `--reasoning off` (or `LLAMA_ARG_REASONING=off`) if you want short answers. A Tiiny entry (no `kind`, or `"kind": "tiiny"`) still takes only the USB range. Only you edit this file; no chat, tool or guest can.

Its address must be an `https://` name ending in `.ts.net`: a LAN address, a plain `http://` URL, an IP address or a public site is ignored. The name must also be one of your own Tailscale machines. On a machine a friend shared into your tailnet, a chat to the box is refused (`box_not_owned`) and nothing is sent; add a friend's computer under remotes instead, where its use is recorded.

## Which model may take which work

A request can say what kind of work it carries with the header `x-pronis-kind`: `code`, `research`, `reasoning`, `human` (a chat with you) or `memory`. context then serves it only with a model cleared for that kind. `any-local` passes over a model that is not cleared and takes the next one in its usual order; a model named outright that is not cleared is refused. A request with no `x-pronis-kind`, or a kind outside that list, is not checked. The clearances come from testing, not from a guess about each task:

| Model | Cleared for |
| --- | --- |
| Nemotron 3 Nano 4B, plain or omni (the laptop's default model) | `human`, `memory` |
| Qwen3 0.6B (the test model) | nothing |
| Lucy 1.7B (a web-search model) | `research` |
| an embedding model (its name says `embed`) | nothing: it returns vectors, not answers |
| Qwen3 27B, Qwen3.6 35B-A3B (the Tiiny) | everything |
| a model not listed whose name gives a size | each kind whose smallest size it reaches: `research`, `human` and `memory` from 3B, `reasoning` from 14B, `code` from 24B; under 3B, nothing |
| a model not listed whose name gives no size | every kind but code |

While the laptop's model server sleeps, its alias `own-local` counts as the default Nemotron 4B. If your card runs a bigger model, clear `own-local` yourself.

To change what a model is cleared for, use `machine/install/capabilities.py` (`list`, `set`, `reset`), the only writer of `~/.config/pronis/capabilities.json`. The file is read on every request; a file or entry that cannot be read is ignored and the table stands:

```json
{ "models": { "nemotron-3-nano-4b": ["human", "memory", "research"] } }
```

`machine/bench/clearance.py` folds the measured coding results per model and per bench setup, judges them on the setup the lane runs, and prints the kinds to set; nothing applies them for you. See [Clear a new model for coding](how-to/clear-a-new-model.md). The cockpit's Local model panel does the same from switches (below).

When nothing cleared is left, the answer is HTTP 422 with the code `model_not_cleared`, naming the model and the kind and saying that a cloud tier or a bigger box can take it. Every completion carries the header `x-pronis-answered-by` with the id of the model that served it; a request to the laptop's model with no kind reports the name the caller sent. The door your phone and other boxes reach does not pass a kind on yet.

### The switches in the Local model panel

Under the file facts, the **Local model** panel lists every model on this computer and on each model box plugged in here, without your opening a model menu first. Each row names where the model is, whether it is running, and the size the rules judge it by. A chat model has a switch for each kind of work: `code`, `research`, `reasoning`, `human` and `memory`. A ticked kind means context may give that model that kind of work. A model on a box that does not chat (speech, transcription, images, music) shows only its status and its **remove** button.

Under the switches a line says who decided:

- **set by you.** You flipped a switch, and the choice is stored in `~/.config/pronis/capabilities.json`. A "reset to default" button appears only on these models and removes your choice.
- **built-in table.** The model is in the table above.
- **by its size.** The model is not in the table, so the size its name gives decides, kind by kind, as the table above says.
- **default: everything but code.** The name gives no size, so every kind is allowed except code.

A model cleared for nothing says it has no job here. A model whose every kind is also given to a bigger model you have says it is only a fallback: that is advice to remove it, and routing never reads it. A mixture-of-experts model (its name gives an active size, as in `35B-A3B`) counts against an ordinary model as the square root of its total size times its active size, a rule of thumb that puts a 35B-A3B near an ordinary 10B. An ordinary model never makes a mixture-of-experts one a fallback, because the latter answers several times faster.

**Remove** deletes the model: a GGUF from this computer's disk, or an installed model from the box's storage. The first press only arms it, and the button then says what the second press will do, for example "press again to delete Qwen3.8-27B (17.0 GB) from the tiiny"; it falls back after five seconds. A refused remove says why in red under that model's name, and the model stays listed. A model is refused when:

- it is running (load another first);
- something still needs it: a tier of `background/tiers.toml` that names it, an enabled job that runs on it (its model, or a setting such as `LLM_MODEL` that names it), a benchmark queued or running that will run it, or a long job that declared the box busy and named it, or named no models at all.

Any other model of the box can be removed while the box is busy. The remove waits for the request the box is answering, and its rest, so it never removes a model a request is starting. The button says "removing…" meanwhile, a few minutes at worst.

Where benchmark rows exist for a model, a line per setup shows the measured rate, such as `agent/told, code: 8/11 (73%), needs 20 runs to judge`. A rate is only judged once it rests on 20 runs. The line under it is the verdict `clearance.py` gives. Rows from your own finished benchmarks are added to the published ones.

#### Benchmark coding

The size rule is a guess about a model's name. The benchmark bar, at the top of the panel under the judge's bar, tests it; hovering it explains what it does. Tick **benchmark** on the rows of models on one of your boxes (a model on this computer cannot be benchmarked), choose a start time (`02:00` means the next 02:00) and a number of tasks per model, then press **Cost**. The answer says how many tasks and repeats will run, how many runs that is, and about how many hours it takes (a 35B model takes about 5 hours). It also lists what could not be measured, for example a model whose load time has not been timed yet. **Queue** stays greyed out until a cost has been shown for exactly the models and task count ticked; changing either asks for it again.

A queued benchmark starts only at the time you chose and only while the box is idle. Its requests take the box's single cache away from everyone else's, so choose an hour when nobody is using it. The list under "Benchmark runs" shows each run's stamp, state (queued, running or finished), start time, box, models and task count; a queued or running one has a **cancel** button. When a run finishes, its rows join the rates shown above.

Nothing here changes routing by itself: the benchmark only adds measurements. You flip the switch yourself after reading the rate.

#### Ask a model what fits

Rates cover coding only. The estimator asks a model to judge the whole fleet: which of your models suit which kinds of work, and which ones add nothing because a bigger model you already have does the same work better. The panel shows its result.

[Get to know this computer](how-to/get-to-know-this-computer.md) offers this as part of its first look. The **Judge my models** button sits at the top of the panel, with the model that judges picked beside it: DeepSeek V4.1 Flash (`cheap`) unless you choose otherwise. `reason` and `cheap` are cloud models, reached through context under its spending caps. They receive the facts listed under step 1 below and public web pages, never your files. `local`, or a model on one of your boxes, keeps those facts on your machines but is much slower; only the names of models it does not know yet go out, as web searches. Only a box model already running is offered, because judging with another would load it and push out the one in use.

The first press asks what it would cost and shows it on the button: how many model calls it makes (for each model you ask about that is neither in the catalogue nor searched before, five with a cloud judge and four with one on your machines, plus one for the verdict; the fifth ranks the search results; the judge you pick makes them all), the most context would reserve for them on a cloud model, and a rough number of minutes. The money figure is an estimate on the high side: a verdict that has to be asked for twice is not in it. Context's caps are the real limit, and its ledger records what was really spent. The second press of the same button starts it; left alone, the button falls back after eight seconds. A judge on a box refuses to start while a job (a benchmark, for instance) has declared that box busy, and says until when: every search and the verdict run on the judge, and would take the box from under the job. The models being judged are only read about, never run, so a cloud judge starts whatever your boxes are doing.

It then runs in the background, as a transient user unit, so the panel never waits and you can close it. The run goes in three steps.

1. The estimator gathers facts with plain code: this computer's memory, processor count, graphics and free disk, each box's device and storage, every listed model's size and kinds, the measured coding rates, and the cloud tiers. A fact it cannot read is recorded as unknown with the reason, and the run goes on.
2. A model the catalogue below ([Which models to get](#which-models-to-get)) describes is not searched: the judge gets its entry instead, with the rates the battery measured and the computer they were measured on. For any other model it searches the web once for what the model is built for, how it scores and where it is weak, and keeps what it found on this computer, so the next run reads it instead of searching again. A search that found nothing at all is tried once more a minute later, because the search engines sometimes come back empty for a few minutes together.
3. It asks the judge once for a verdict and each model's proposed kinds as strict JSON.

The judge is told four things it got wrong before:

- A model with no measured runs is untested, not worse, and is better benchmarked than removed.
- A model you cleared yourself stays unless another does the same work better on evidence.
- A laptop model keeps working when a box is away or busy.
- A variant of a base model (an uncensored or faster build) shares the base's skill, so the base never wins for the variant's lack of measurements.

Code checks that answer: only your listed models, only the five known kinds, a verdict of at most 500 characters (the judge is asked for three short sentences about the fleet as a whole, and keeps each model's reasons for that model). A bad answer is asked for once more; if it is bad again the run is marked failed and keeps the research it gathered.

The result is stored in a file, written atomically, with the verdict, each model's proposal (kinds, keep or not, and a sentence or two why) and what each web search found. Nothing is applied on its own. Under the judge's bar you see the verdict's first sentence; click it to read the rest. Under each model's row, one line says what the judge suggests, such as `suggested: research · keep`; click it to open the judge's reason, what the web search found about that model, and links to the pages it read. A fold you opened stays open while the panel updates. A **use this** button on a suggestion that differs from the model's current switches writes `capabilities.json` as the switches do.

## Which models to get

Each model below was researched once and written down here, so you can choose what to download without searching yourself, and so the judge above reads the same facts. "Measured good at" lists the kinds of work where the model passed at least 70% of the routing battery's tasks (a kind with no weight named passed both light and heavy turns), the web searches it carried through to the right answer, and how often it sorted a turn right. These rates were measured on 2026-12-12 on a Galaxy Book laptop with an RTX 4050 Laptop GPU (6 GB), each model as a Q4_K_M file; the full tables are in [the battery's results](research/2026-12-12-routing-battery-results.md). A model marked "not measured" was researched but has not run the battery yet. The size after each file is what it needs on disk and, roughly, in graphics memory to run fully on the card.

<!-- catalogue:start -->

| Model | Parameters | Built for | Measured good at | Get it | Licence |
| --- | --- | --- | --- | --- | --- |
| [Qwen3.5-0.8B](https://huggingface.co/Qwen/Qwen3.5-0.8B) | 0.87B | A general chat model at the smallest size, with image input. | human light, memory light | [`Qwen3.5-0.8B-Q4_K_M.gguf`](https://huggingface.co/unsloth/Qwen3.5-0.8B-GGUF) (0.53 GB) | Apache-2.0 |
| [Lucy](https://huggingface.co/Menlo/Lucy) | 1.72B | Agentic web search: it calls search and fetch tools and answers from the pages. | research heavy, reasoning light, human light, memory, search | [`Lucy-Q4_K_M.gguf`](https://huggingface.co/Menlo/Lucy-gguf) (1.11 GB) | Apache-2.0 |
| [Qwen3.5-2B](https://huggingface.co/Qwen/Qwen3.5-2B) | 2.27B | A small general chat model with image input. | research light, reasoning light, human light, search light | [`Qwen3.5-2B-Q4_K_M.gguf`](https://huggingface.co/unsloth/Qwen3.5-2B-GGUF) (1.28 GB) | Apache-2.0 |
| [Ministral-3-3B](https://huggingface.co/mistralai/Ministral-3-3B-Instruct-2512) | 3.85B | A small instruct model with function calling and image input. | research, human light, memory light, search | [`Ministral-3-3B-Instruct-2512-Q4_K_M.gguf`](https://huggingface.co/mistralai/Ministral-3-3B-Instruct-2512-GGUF) (2.15 GB) | Apache-2.0 |
| [granite-4.1-3b](https://huggingface.co/ibm-granite/granite-4.1-3b) | 3.4B | A small dense model with tool calling. | research, reasoning light, human light, memory, search light | [`granite-4.1-3b-Q4_K_M.gguf`](https://huggingface.co/ibm-granite/granite-4.1-3b-GGUF) (2.1 GB) | Apache-2.0 |
| [Qwen3.5-4B](https://huggingface.co/Qwen/Qwen3.5-4B) | 4.66B | A general chat model with hybrid thinking and image input. | code, research, reasoning, human heavy, memory, search | [`Qwen3.5-4B-Q4_K_M.gguf`](https://huggingface.co/unsloth/Qwen3.5-4B-GGUF) (2.74 GB) | Apache-2.0 |
| [Ministral-3-8B](https://huggingface.co/mistralai/Ministral-3-8B-Instruct-2512) | 8.92B | An instruct model with native function calling, JSON output and image input. | research, reasoning, human, memory, search | [`Ministral-3-8B-Instruct-2512-Q4_K_M.gguf`](https://huggingface.co/mistralai/Ministral-3-8B-Instruct-2512-GGUF) (5.2 GB) | Apache-2.0 |
| [granite-4.1-8b](https://huggingface.co/ibm-granite/granite-4.1-8b) | 8.79B | A dense model with tool calling in the OpenAI function schema; card: IFEval 87.06, BFCL v3 68.27. | code heavy, research, reasoning, human, memory, search | [`granite-4.1-8b-Q4_K_M.gguf`](https://huggingface.co/ibm-granite/granite-4.1-8b-GGUF) (5.35 GB) | Apache-2.0 |
| [Qwen3.5-9B](https://huggingface.co/Qwen/Qwen3.5-9B) | 9.65B | A general model with hybrid thinking (on by default) and image input; card: BFCL-V4 66.1, IFEval 91.5, TAU2-Bench 79.1. | code heavy, research, reasoning light, human, memory, search heavy | [`Qwen3.5-9B-Q4_K_M.gguf`](https://huggingface.co/unsloth/Qwen3.5-9B-GGUF) (5.68 GB) | Apache-2.0 |
| [d3.1-nano](https://huggingface.co/vllm-sr/d3.1-nano) | 2.21B | A decision model (vLLM Semantic Router): answers choice and yes-or-no questions with a probability per option, never text. Sorts a turn into a kind and a weight. | sorting (0.82) | Not a GGUF: needs torch and transformers with trust_remote_code in its own environment (about 5.4 GB), run sandboxed with no network. | Apache-2.0 |
| [nomic-embed-text-v1.5](https://huggingface.co/nomic-ai/nomic-embed-text-v1.5) | 0.14B | Text embeddings for search over notes; no answers. | nothing at the bar (sorting 0.50) | [`nomic-embed-text-v1.5.Q8_0.gguf`](https://huggingface.co/nomic-ai/nomic-embed-text-v1.5-GGUF) (0.15 GB) | Apache-2.0 |
| [Qwen3-VL-4B-Instruct](https://huggingface.co/Qwen/Qwen3-VL-4B-Instruct) | 4.44B | Vision and language: reads images and documents; 256K context. | not measured | [`Qwen3VL-4B-Instruct-Q4_K_M.gguf`](https://huggingface.co/Qwen/Qwen3-VL-4B-Instruct-GGUF) (2.5 GB) | Apache-2.0 |
| [gemma-4-E4B-it](https://huggingface.co/google/gemma-4-E4B-it) | 8B | Text, image and audio in, native function calling; 4.5B effective parameters. Card: MMMU Pro 52.6, Tau2 42.2. | not measured | [`gemma-4-E4B_q4_0-it.gguf`](https://huggingface.co/google/gemma-4-E4B-it-qat-q4_0-gguf) (5.15 GB) | Apache-2.0 |
| [Arch-Router-1.5B](https://huggingface.co/katanemo/Arch-Router-1.5B) | 1.54B | A router: given route names with descriptions and a conversation, answers the route that fits. | not measured | [`Arch-Router-1.5B-Q4_K_M.gguf`](https://huggingface.co/katanemo/Arch-Router-1.5B.gguf) (0.99 GB) | Katanemo Community Licence: commercial use needs a separate licence from DigitalOcean |

<!-- catalogue:end -->

## A model bigger than your graphics card

Some models are a "mixture of experts": of all their parameters, only a few work on each word. llama.cpp can keep such a model in ordinary memory and hold on the graphics card only the parts in use, so a 35B model can run on a computer with an 8 GB card. This is off unless you set it up, and Pronis has not tried it yet: every speed below is somebody else's.

### What it takes

- An NVIDIA card with 8 GB of its own memory, NVIDIA's driver 580 or later, and Ubuntu 24.04, Debian 13 or a system as recent. llama.cpp does not finish this for other cards yet.
- 32 GB of RAM should be enough: about 14 GB goes to the model, and it cannot be swapped out while it runs. The published test had 64 GB. Swap helps by giving the other programs somewhere to go. If the computer swaps all the time, the model is too big for it, everything slows down, and the constant writing wears the SSD.
- 40 GB of free disk, on an SSD. Besides the model (15.5 GB), Qwen4-35B-A3B has a table of 21.8 GB that stays on the disk and is read for every token. Reading does not wear an SSD, but a slow disk slows the answers.

[LowVRAMLab](https://lowvramlab.com/notes/llama-cpp-moe-cache-fit-8gb-vram) measured 65 tokens per second on prose and 93 on code, on an RTX 3070 with 8 GB and 64 GB of RAM.

### Setting it up

1. Take the CUDA build of llama.cpp, a 640 MB download that replaces the default one. On a laptop with a second graphics chip, memory search then runs on the processor:

   ```sh
   machine/install/model-backend.sh --cuda --update
   ```

2. Download the model and the smaller of its two tables, 37.3 GB together:

   ```sh
   mkdir -p ~/Documents/models && cd ~/Documents/models
   repo=https://huggingface.co/ISTA-DASLab/Qwen4-35B-A3B-GSQ-RCO-GGUF/resolve/5b8788d17dd22efd7ba0b78c05ac2d02ce35a121
   curl -fL -C - --create-dirs -o Qwen4-35B-A3B-GSQ-RCO-IQ3_XXS-00001-of-00002.gguf $repo/Qwen4-35B-A3B-GSQ-RCO-IQ3_XXS-00001-of-00002.gguf
   curl -fL -C - --create-dirs -o ngram/Qwen4-35B-A3B-ngram-Q8_0.gguf $repo/ngram/Qwen4-35B-A3B-ngram-Q8_0.gguf
   sha256sum -c <<'END'
   6c9edd5ee7913f23bb57160408b0f9c7acf9d92354b84dcaba7bdbc0a0e5b033  Qwen4-35B-A3B-GSQ-RCO-IQ3_XXS-00001-of-00002.gguf
   537fac733dd303202d4d13e517fd27eb0726b4e6452a45ae6540fa5db067ba0e  ngram/Qwen4-35B-A3B-ngram-Q8_0.gguf
   END
   ```

   Both lines at the end must say `OK`; if one does not, delete that file and download it again.

   The table goes in a folder of its own because every GGUF directly in `~/Documents/models` is offered as a model. Its authors recommend the full table (`Qwen4-35B-A3B-ngram-BF16.gguf`, 41 GB) and have not measured the small one.

3. Run `mkdir -p ~/.config/systemd/user/pronis-llama-server.service.d`, then write `zz-big-model.conf` in that folder. If the folder holds an `off.conf`, this computer's own model is switched off: remove that file first.

   ```ini
   [Service]
   Environment=LLAMA_MODEL=%h/Documents/models/Qwen4-35B-A3B-GSQ-RCO-IQ3_XXS-00001-of-00002.gguf
   Environment=LLAMA_ARG_SHARD=%h/Documents/models/ngram/Qwen4-35B-A3B-ngram-Q8_0.gguf
   Environment=LLAMA_ARG_CPU_MOE=1
   Environment=LLAMA_ARG_MOE_CACHE_FIT=1
   Environment=LLAMA_ARG_SPEC_TYPE=draft-mtp
   ```

4. Stop the model that is loaded, then ask something in Talk with this computer's model picked. The question loads the big one, and the first answer waits for 15 GB to be read; if that takes more than three minutes, the disk is too slow and the server starts over:

   ```sh
   systemctl --user daemon-reload
   systemctl --user stop pronis-llama-proxy.service pronis-llama-server.service
   journalctl --user -u pronis-llama-server -f
   ```

The journal prints the reading and writing speed after each answer (`eval time`, tokens per second). While the file from step 3 exists, this model is the one the computer serves, whatever the header's menu picks.

### Going back

Delete `zz-big-model.conf`, then run the first two commands of step 4 again. The CUDA build can stay: it runs the other models too. To return to the default build, run this in the Pronis folder. It keeps the CUDA build as `bin.cuda`, which you can delete once the other one runs:

```sh
ls machine/install/model-backend.sh &&
  mv ~/Documents/GitHub/llama.cpp/build-vulkan/bin ~/Documents/GitHub/llama.cpp/build-vulkan/bin.cuda &&
  machine/install/model-backend.sh --update
```

## Technical details

**Opening.** They are built from `surface/src/surface/choices.py` (the lists) and `surface/cockpit/model-select.js` (the drawing), and the gateway sends every picker its own list with the `models.list` event. The choice to add the subscription is D.90, which supersedes D.80's "no subscription model". Listing the same tiers everywhere is D.90's 2026-10-21 addendum. An option's id is `tier:<name>`; the header adds two power choices, `none` and `on-demand`.

**The Talk limit.** It is kept in `~/.config/pronis/talk-ceiling.json` (`{"ceiling": "none|local|cloud|subscription"}`, path overridable with `PRONIS_TALK_CEILING_FILE`), written only by the cockpit (`ceiling.set`, atomically) and read on every request, never at import: context (`context/src/context/ceiling.py`) refuses a chat-lane request for a model outside it with a 403 `talk_ceiling` before any upstream call, reading the file once per request, so a caller that sends no `x-pronis-escalate` header still never reaches the cloud; scout, dream, estimate, research and the coder's judge are not the chat lane and escalate at every value. Context's `/v1/cloud/ledger` answers `talk_limit` with the value it reads; surface offers the control only when that key is there or a limit is already set. A subscription pick never crosses context, so surface refuses it in `chat_frames` (`surface/src/surface/ceiling.py`); a `shared/` pick is never the limit's to refuse, since context keeps strict privacy mode on it (`remotes.RemoteLane._barred`) at every value, and the menu's line about friends follows the ledger's `strict`. `Gateway._place_pick` places a saved `tier:` pick before a turn reads it, since the kinds otherwise fill only when a menu is built. `best.resolve` sends `local_only` to `/v1/route` at `local` and `subscription`. A research run the engine starts (any principal but the cockpit) gets `--no-critic` and an empty `PRONIS_RESEARCH_ESCALATE` at those two values (`surface/handlers/agents.py`); every research run takes the header pick through `_effective_pick`. The `code` and `learn` tools check it in `background/plugin.py` (`talk_limit.refusal`, `talk_limit.learn_refusal`). D.207.

**The five pickers.** The header pick is kept in `~/.local/state/pronis/surface/model.json`, so a gateway restart keeps it. The Morning page's pick is kept in `~/.local/state/pronis/brief/settings.json`. A Background panel job's `model` is set by the shipped default in `background/jobs.toml`, or by this machine's own choice in `~/.config/pronis/jobs.local.toml`, which the picker writes. A job's script reads the tier from `PRONIS_JOB_MODEL` (`surface/llm.py`); with none set, `brief.py` and `inbox.py` call context's `own-local` as before. The **any loaded, box first** option is the tiers `ctx-any-local` and `any-local`.

**Best.** The `best` row is `choices.BEST`; `gateway.run_chat` calls `best.resolve`, which posts the turn's text, whether it carries an image, `local_only` for a talk that read notes, and the talk's last local answer as `last` to context's `POST /v1/route` (`sources.route_turn`, as `surface`). A cloud answer is sent as `cloud:<purpose>` of the route serving that model; a card alias (`own-local`) as the loaded model. The talk's last answer is held in memory per talk (`Gateway._best_last`), so a gateway restart starts each talk fresh. The reason is sent as the `talk.routed` event after the answer closes and kept as `routed` on the answer in the talk's file. Talk sends no `x-pronis-kind`: context's gate counts a `code` request as background work, which would queue your own turn behind jobs.

**Chatting on another tier.** A Claude tier goes through `coder.py --ask <tier>`. Every turn adds a row to `~/.local/state/pronis/coder/runs.jsonl` tagged `surface-chat`. A cloud tier's example route is `ctx-reasoner` on `reason`. The coding lane cannot carry a cloud turn: it calls context as `scheduler`, which may not drive a cloud model.

**The Trust panel's subscription lines.** The subscription limit is stored as `operator.subscription.limit_percent` in `dream.local.toml`, the owner's overlay, never in the tracked `dream.toml`.

**Your other boxes on the tailnet.** The one-second wait is `PRONIS_OWN_LOAD_S` on `pronis-context.service`. The tool is in every computer's tool list from 2026-11-14 (an install rerun or the cockpit's setup card adds it to an older one).

**Which model may take which work.** The clearances are D.150. The code threshold of 24B is `PRONIS_CODE_MIN_PARAMS_B`.

**Ask a model what fits.** The work itself is done by `machine/bench/estimate.py`, which the panel starts. The search is `pronis-research ask --where web`. On 2026-11-23 a run over seven models cost $0.09 with Flash and $0.73 with DeepSeek V4 Pro (`reason`), most of it the web research, which runs on the judge too. The result file is `~/.local/state/pronis/model-estimate.json` (`PRONIS_ESTIMATE_FILE` moves it). A model's web research is kept in `~/.local/state/pronis/model-research/<name>.json` and reused on every later run; delete the file to search again.

**A model bigger than your graphics card.** The choice of llama.cpp over a second engine, and of CUDA on request, is D.221. `LLAMA_ARG_MOE_CACHE_FIT` sizes the cache of experts on the card from the free memory. It locks the experts in RAM only when they and 4 GiB more fit in what is free; `LLAMA_ARG_MOE_CACHE_MIB` sets the cache by hand. `LLAMA_ARG_SPEC_TYPE=draft-mtp` drafts tokens with a layer inside the model, and a model without that layer does not start with it.

**Which models to get.** The catalogue is `machine/bench/catalogue.json`, the one copy: the judge looks a model up by its readable name (the file name without its quantization) in `name` or `names`. To add a model, add an entry with its card, licence, GGUF repository and file, what it is built for and its weaknesses, and its `measured` rates once the battery has run it, under a `runs` key that says where. Then run `machine/bench/catalogue.py write`, which redraws the table above, and `npx prettier --write docs/models.md`, which aligns its columns; `test_catalogue.py` fails while the table and the file differ.
