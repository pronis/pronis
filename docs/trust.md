# Trust, approvals and spending

Pronis runs agents that can execute commands, and it can pay for a cloud model when the local one is not enough. How far it may go without asking you is set in one place, the trust dial. This page explains what the dial controls, what reaches you as a question, and what the machine may spend. The play button left of the Trust panel's **?** plays a short narrated tour of the dial ([The tour](surface.md#the-tour)).

## The idea in one paragraph

Separate sliders for spending, daily usage, which commands run unasked and how often the machine may interrupt you would make you reason about four numbers to answer one question: how much do I trust this to act without me? The dial is that question. Each of its four positions sets all of those limits at once, and nothing else in the system invents a limit of its own. You can adjust the money per position and make exceptions for single tools, but the dial is where you start.

## The four positions

|  | observer | assistant | partner | experimental |
| --- | --- | --- | --- | --- |
| Cloud spend: per task / day / month | $0.05 / $0.25 / $2 | $0.25 / $2 / $20 | $1 / $10 / $100 | $2.50 / $25 / $250 |
| Local tokens per day for background work | 20,000 | 150,000 | 750,000 | no limit |
| What agents run without asking | nothing | reading only | reading and writing files | reading and writing files |
| Dreaming may surface an item unprompted | never | one per run | one per run | one per run |
| Dreaming's own changes approved for it | none | informational ones | informational and reviewed ones | same as partner |
| Your Claude Code terminal can be switched to bypass mode, which asks nothing | no | no | no | yes, with Shift+Tab |
| Claude Code run from Talk or `@claude` | reads only | reads only | reads only | reads only, unless you turned on `claude-acts` |

In the Trust panel's heading the dial shows these four as **watch**, **assist**, **partner** and **unsafe**; hovering a position shows its full name and what it allows. A fresh machine starts on **assistant**. The unsafe position starts locked on every box: the dial refuses it, in the cockpit and on the server, and its position is struck through, until someone runs `pronis trust unlock-unsafe` in a terminal on that computer (it writes `~/.config/pronis/unsafe-unlocked`; `pronis trust lock-unsafe` removes it again). A click on it while locked shows that command instead. A box whose dial is already set to experimental without the unlock runs as partner everywhere, and says so on the panel. Experimental is partner plus two things: the Claude Code terminal in the cockpit can be switched into bypass mode, where it runs without permission prompts (the dial does not start it in bypass: it opens in the mode its settings give, and Shift+Tab cycles to bypass), and the cockpit's terminal offers the **shell** and **nvim** launchers (`terminal.md`), which run commands with nobody asking first. It never opens the cloud any further: only the main conversation lane may ask for a cloud model, whatever the dial says.

## Letting Claude Code change things

Claude Code run from Talk, or from a chat with `@claude`, only reads files. To let it run commands, edit files and reach the web, run this in a terminal on that computer:

```sh
pronis trust claude-acts
```

It takes effect only while the dial is on unsafe, and turning the dial down or locking unsafe makes it read-only again at once. Each run still waits for your approval, on a card that names the runner `act` and shows the whole task, quoted messages included; once approved, nothing asks again and no sandbox holds it, so read the task. A request from someone else you allowed to use `@claude` always stays read-only. `pronis trust claude-reads` turns it off. The setting is a file on that computer, `~/.config/pronis/claude-acts`, so it never travels to another one.

## Turning the dial

Open the **Trust** panel in the cockpit and click a position in its heading, between the panel's name and its **?**. The click takes effect at once, with no restart.

- the money caps for that position are published to `context`, which checks them before the next cloud call;
- the engine's approval bars (below) are set to that position's values;
- dreaming reads the new position on its next run.

Under the heading are two bars, the first under a line that says what it draws. **TODAY** shows the day's money against the daily cap, such as `$0.40/$2.00`, with today's tokens on the right. The second bar is this month's money against the monthly cap, with no line of its own; hover it for the figures. Below them is a row of four boxes: the position's three money caps (per task, per day, per month) and the subscription limit. Type over a cap to hold your own number for that position only; empty the box to go back to the preset. The privacy switch sits right under the boxes, and the lines below it show the cloud ledger.

The panel's lines, top to bottom:

- **The TODAY line**, such as `$0.40/$2.00`, is the day's money spent against the daily cap; a dial with no cap reads `$0.40, no cap`. A mode word appears beside it only when it changes something: `terse` in amber once the soft line is crossed, `blocked` in red at the cap. It also carries `dial:` or `cap:` and a note when the dial could not be read or a cap was refused. The bar under it fills with the same ratio and takes the same colours. A thin marker on it is the soft line, the fraction of the cap where dreaming starts giving short answers; it is hidden when there is no cap.
- **The tokens** on the right of the TODAY line read `12,000/150,000 tokens`, counting local and cloud together. On Experimental they show the count alone, since the dial already says there is no limit; they end in "no allowance" when the dial is not one this build knows. It is a count, not money.
- **The month bar** fills with the cloud line's month plus the coder runs' month against the per-month cap, and turns red once the cap is reached. Its hover gives both figures.
- **The cloud line** is `cloud $0.10 billed today, $1.20 month`, then "auto allowed" or "asks first" (whether a cloud call may go without a question), or "no cloud route" when none is set up. It is what OpenRouter billed for calls through `context` on all your computers together, and the only figure the caps refuse on. Hover it to see how much of it each other computer spent.
- **`+ coder runs`** adds the coding lane's runs that paid OpenRouter without passing through `context`, with the number of runs today. Together with the cloud line it makes up the headline. It is empty when the gateway does not send it.
- **The agents line**, `agents $3.10 · $40.00 month · uncapped`, values your own Claude Code sessions at list API prices. It is subscription work the box did not decide to do, so no cap refuses it and the headline leaves it out. In place of "uncapped" it says "N unpriced" when some models have no known price.
- **The subscription line**, `subscription chat 4 turns today · 5h 12% · 7d 30%`, counts cockpit chat turns answered by a Claude tier, with the share of Claude's five-hour and seven-day usage windows as Claude last reported it ("usage unknown" until a call). It is a flat subscription, so it spends no money.
- **The subscription box**, fourth in the row of caps, takes a percent. Once a Claude usage window reaches it, further subscription chat turns are refused; empty is off, and a set limit has a green border.
- **The money-cap boxes** (per task, day, month) show the lit position's caps. A box you typed over has a green border; its hover says it is set by you and that emptying it returns the preset.

Only the cockpit can turn the dial or change a cap. An agent running in one of the cockpit's terminals holds a different key and is refused, so it cannot raise its own limits.

Your position and your caps are saved in `background/dream.local.toml`. That file is not tracked by git; Syncthing carries it to your other machine, so both share one dial, and a cap changed on one is in force on the other within about half a minute of the file arriving. If both machines change it at the same moment, Syncthing keeps one and leaves the other as a `sync-conflict` copy beside it.

## What an agent may run without asking

Every shell command an agent wants to run is sorted into a class, from least to most dangerous: **read**, **write**, **network**, **install**, **destructive**. A command the classifier does not recognise counts as write, and a chain of commands counts as its most dangerous part.

Each situation an agent can be in has a **bar**: the highest class it may run without asking. Anything above the bar becomes a question for you.

- **interactive**: you are at a terminal typing to the engine yourself. Write, on every position.
- **autonomous**: an agent working on its own while you may be around: the avatar's conversation lane, the gated coding terminals (`omp-door`, `omp-cloud`) and coding agents connected over ACP. This is the bar the dial mostly moves.
- **sandboxed**: a coding-lane run already locked inside a sandbox that can only write its own copy of the repository. Everything is allowed there, except on observer.
- **headless**: defined for runs with nobody to ask; nothing uses it yet.

**Installing software always asks**, whatever the bar and whatever you allowed before, except inside a sandboxed coding run.

**Writing a mail draft always asks.** Each draft the engine writes into a mailbox's Drafts folder puts an approval card in the cockpit showing the recipients, subject and body, and nothing is written until you approve it. Neither the dial nor an earlier "always allow" answers that card. Only the cockpit can approve it, and no answer within the wait counts as no.

**Clicking or typing on a web page always asks.** The Talk agent may open and read web pages freely, except that opening one asks first in a talk that has read your private data (notes, day, chats, past talks, mail, contacts or Google Drive), because an address can carry text out. Each `browser_click` and `browser_type` puts an approval card in the cockpit showing the element and the text, because a click can submit a form and typed text can sign in or buy something. Neither the dial nor an earlier "always allow" answers that card. Only the cockpit can approve it, and no answer within the wait counts as no.

**Starting coding work always asks.** Each time the Talk agent starts coding work with its `code` tool, whichever runner it picks (the coding lane or a terminal launcher), an approval card in the cockpit shows the runner, the folder and the whole task, and nothing starts until you approve it. Neither the dial nor an earlier "always allow" answers that card. Only the cockpit can approve it, and it offers no "always". The card does not limit what the started work may do, which is what a click on the same launcher would allow, including the dial's flags. It lets you see that the box is starting something that makes sense. The task text comes from a model that reads web pages and mail, so an injected instruction could ride in it, and reading the card is the check.

**Touching a secret folder always asks**, in every context, sandboxed runs included. A tool call whose command or file path names something under `~/.config/pronis` asks you first. That folder holds the tokens agents use to reach the engine, and the cockpit's token can approve cards. The places every computer keeps its keys and logins ask the same way: `~/.ssh`, `~/.gnupg`, `~/.password-store`, the desktop keyring, `~/.netrc`, `~/.git-credentials`, the GitHub CLI's login (`~/.config/gh`), Docker's `config.json`, the AWS, Azure, Google Cloud and Kubernetes credentials, and the Firefox, Chrome and Chromium profiles (their saved passwords and cookies). The engine's `security.secret_paths` setting adds your own folders, such as a private notes vault; it is empty by default. Neither the dial nor an earlier "always allow" answers the card, though an "always refuse" still refuses the call. Only the cockpit can approve it, and only once: it offers no "always". The check reads the path as written, so an agent that reaches the file another way (a wildcard, a script) is not caught. It stops mistakes and injected instructions, not an agent determined to get round the dial.

### Exceptions for one tool: the Agent gate panel

The **Agent gate** panel shows the autonomous bar and the rules you have added on top of it. To always allow or always refuse something, type the tool name (`bash`, `write`, …), optionally pick a command class, and press Allow or Deny. A rule applies to the coding terminal and every autonomous agent. Changing the bar or removing a rule takes two clicks: the first arms it, the second sends it.

Clicking the dial resets the bars to that position's values, including a bar you changed here. Your rules are kept.

## Answering a question

A command above the bar parks as a card with **Approve** and **Deny**. A card the engine raises waits 10 minutes for your answer, or as long as `approval_timeout_seconds` under `[security]` in `~/.openjarvis/config.toml` says (restart the engine after changing it); left unanswered, it counts as Deny and the model is told you did not approve it. It appears as a floating card under the cockpit's header on every page that does not show the **Approvals** panel, and beside the orb. The shipped layout places that panel on no page, so the floating cards are where you answer. A question from the coding terminal also raises a desktop notification.

A refusal ends the asking. When you deny a card the engine raised for Talk or an `@jarvis` turn, or let it expire, no other card is raised for the rest of that turn: every later call that would need one is turned away at once. The model then stops calling tools and writes its answer: what it wanted to do, and a question to you about why you refused and what to change. It is told not to retry, reworded or not. Your next message starts a fresh turn, so telling it to go ahead works. A call that needs no card is not affected.

A card has four parts: the action in bold (for example the tool and what it does), a line `agent · risk: write` naming who asks and how dangerous the class is, a preview of the arguments, and the two buttons. When the command sends a chat message to a person (WhatsApp, Signal or Slack through the box's bridges), a framed block above the preview shows who receives it, the whole text, and any attached file with its size: the command itself only names the file the text sits in, so the block is what you are approving. A coding agent's shell command that sends nothing reads "<Category>: <the agent's one-line description>.", with "Runs outside the sandbox." added when it does; the category is the name of the add-on whose `commands` patterns the command matches, and a command no add-on claims shows the description alone. A send shows the same category, "Messages", above its block. A command that only reads or searches the send script, or quotes its name, counts as no send. In the cockpit the block shows the whole message; beside the orb it shows the first fourteen lines. Once you click one, both go grey until the answer is recorded; the number on the panel's heading counts the cards waiting, and the panel reads "Nothing waiting." when there are none. The answer then joins the question's line in Activity, which turns green.

A floating card shows at most **three** at once, the newest first, because an older one is usually a question its agent has already given up waiting on. A line beneath them, "N more waiting", counts the rest. Pressing it opens the **Approvals** panel on top of the screen with every card waiting, and the floating cards give way to it until you close it. On a page that has the Approvals panel, no floating cards are drawn.

The coding terminal waits **20 seconds** for your answer. After that its command is refused and the agent is told so, but the question stays open: answer it anyway, and your answer applies when the agent tries again, which it usually does. The wait is short on purpose. The coding agent's host gives the whole check 30 seconds and then runs the command regardless. The hook spends at most **25 seconds** on everything it does (asking, parking the question, the wait and the last look at the answer), so waiting longer would let an unanswered question through.

If you answer the question in the terminal itself before answering the card, the hook withdraws the card instead of approving it, so it disappears without an approval being recorded.

A card only appears for a call that could run. When the avatar asks for something its own arguments rule out (a folder that does not exist, a runner nobody installed), the call is refused before any card, and the model is told why; the code tool's refusal also lists the repositories on this box. If the model asks for the exact same call twice in one reply, only the first can raise a card. When you press **Deny**, the model is told not to ask for that tool again in this turn and to ask you what to change instead.

On your own phone, a card that waits while the app is in the background arrives as a notification with the same **Approve** and **Deny**, and with what the call would do written out; pressing one answers that one call only, like the card in the app (see Talk, "Being told when an approval waits").

A search of your private notes is a question only the cockpit may answer: the engine refuses that approval from any other connection, so an agent in a terminal cannot grant it to itself.

**A held message from another session.** When Claude Code in a cockpit terminal holds a message that another Claude session sent it, a card titled "Held message from another session" shows the message and the name its sender gives itself, and asks "Deliver it to that session's Claude?". The cockpit reads the text off that terminal's screen, where Claude Code cuts long lines and long messages; a last line giving the message's full length in lines and characters means part of it is missing. If the text cannot be read, the card tells you to open the terminal and read it there. Approve delivers the whole message; Deny drops it. The cockpit answers by typing the choice into that terminal, and only while the message shown there is still the one on the card. The card goes away within a few seconds of the question closing, with a line in Activity: you answered it in the terminal, or nobody answered and Claude Code dropped the message. It does that after 5 minutes unless you change "Dialog expiry" in Claude Code's `/config`; a dropped message is lost, and its sender is told. If the question closes or changes just as you answer, the cockpit opens that terminal and says so in Activity.

## Sending private data to a model

Picking a friend's model or a cloud model chooses who answers. It does not give that computer or service permission to receive private data. If a request is blocked for that reason, **Send private data?** asks whether the engine may try that request again with your permission. Choose **Deny** if you are unsure, or use a model on your own devices.

Read **Flagged this turn** for what raised the warning, then **What this request sends** for the messages about to go out. For example, a search of your notes may have raised the warning earlier. The list can tell you which message carries a search result, but it does not show the note or prove what is private. The check can miss things. It does not remove anything.

**Send private data** allows the send. Check the duration on the card:

- **This request only** means the next private send needs another answer. This applies when the destination can change (**any shared**, or a model named `auto`) or is not recognised, and whenever the input includes a picture, even in an older message. A different model may answer a request with a picture.
- **The rest of this turn** means the same agent run can send more data, including new tool results, to the same destination with the same privacy flags. A different model or tag, a different set of flags or another run needs a new answer. A shared model's name is a label, not proof of who runs it. For a cloud model, OpenRouter chooses which company runs it, and that can differ from one call to the next; a router you add to the cloud list under another name than `openrouter/…` or `auto` cannot be told from a model, so one yes covers whatever it picks.

The card itself has no “always allow”. The one standing yes is **friends too** in the Sharing panel, which lets friends' models receive private data with no card; there is no such setting for a cloud model ([Sharing](sharing.md)). Denying it or letting it expire blocks the send. **Turning off tool confirmation blocks private sends that need approval** (`security.enforce_tool_confirmation = false`). It does not give permission.

If no approver is configured, the engine blocks the send immediately. There is no card to wait for. On an older box, open Setup and review the missing `always_ask_approvers` setting. The standard setup uses `always_ask_approvers = ["cockpit"]` under `[security]`. An empty list means nobody can approve. Check an existing list before changing it: it also controls who can approve searches of your private notes. Restart the engine after a manual change.

See [the card on the orb and in the cockpit](../surface/docs/window-options.md#when-a-model-asks-for-private-data) for what the counts cover.

## What costs money

Local models cost nothing per call. The daily token limit above exists so background work cannot keep the machine busy all day: at 80% of it dreaming switches to short answers, and at 100% it stops until the next day.

Only the cloud costs money, and a cloud call happens only when a lane explicitly asks for one for a named purpose (reasoning, code, long context, cheap, memory wrap). Each purpose maps to one fixed model, so where a request goes is known before it leaves. Every attempt is written to the cloud ledger, whether it was sent, refused or failed, with the model, the reason, the tokens and the cost.

The caps are hard stops, checked before anything leaves the machine: a call that would cross the task, day or month cap is refused and recorded as blocked. The day and month caps cover all your computers together: with a cap of $2 a day, $1.50 spent on the laptop leaves $0.50 for the desktop. Each computer tells the others its totals through the folder Syncthing carries between them, so a computer that is offline is counted at what it last reported, and two computers spending in the same few seconds can pass the cap by those few calls. The task cap is counted on the computer running the task. Before a request leaves, your texting history and vault notes are excluded from what is sent, and anything that looks like a secret or personal data is redacted. The cloud key lives only inside `context`; no agent ever sees it.

The Trust panel shows three spends on three lines: context's fenced ledger, the coder lane's own runs, and the owner's interactive Claude Code priced from its transcripts.

Under the token count, a dim line splits the day's tokens by where they ran, read from the system snapshot: for example "local 900 tokens in 12 calls · cloud 1,200 tokens in 3 calls today", followed by "both machines N tokens" when both of your machines report. The line is left out until a snapshot has been written.

## Privacy mode

Privacy mode keeps your requests on machines you chose. It has three positions, switched on the Trust panel:

- **Off**: the cloud lanes above work as described.
- **Cloud only**: every model call that goes through `context` is refused a cloud model, whatever a lane asks. The coding lane's agents (`background/coder.py`) and its subscription tiers (`coder.py --ask <tier>`) do not go through it and are not covered. A friend's box still answers when you pick a model they lend you, since that is a person you chose. A new box starts here.
- **Strict**: friends' boxes are refused too.

In every position, your own computers and the box plugged into this one count as this machine and keep working. With a cloud key saved and privacy mode on, the key is kept but not used: the local model answers as usual, and a cloud request is refused with a message saying privacy mode is on. Switching restarts `pronis-context`, which takes a few seconds and ends any guest chat in flight.

A box installed before this setting existed keeps privacy mode off until you switch it. The setting lives in `~/.config/pronis/privacy.env`, one line: `PRONIS_CONTEXT_LOCAL_ONLY=cloud` (cloud only) or `PRONIS_CONTEXT_LOCAL_ONLY=1` (strict); no file means off.

## Lending your model, and calls to a friend's box

The Trust panel has one line saying how many friends you lend to, what happens when you need the model yourself, and which model, such as "Sharing with 2 people; finish policy; NVIDIA-Nemotron-3-Nano-4B", or "Not sharing". The line ends in "..." when the column is narrow; hovering it shows the whole line. Who may use it and how much each person used is on the Sharing panel (see "Sharing your model with friends"). The dial does not limit what your friends use; their daily token limit does.

When you pick a model a friend lends you, the request goes to their box through `context` and is written to the egress record like any other call that leaves your machine, so the redaction and the record apply to it as they do to a cloud call. It costs you no money.

## Settings

| What | Where | Default |
| --- | --- | --- |
| Dial position | Trust panel, saved to `background/dream.local.toml` | assistant |
| Money caps per position | Trust panel, same file | the table above |
| Autonomous bar and per-tool rules | Agent gate panel, held by the engine | the dial's bar, no rules |
| Privacy mode | Trust panel, saved to `~/.config/pronis/privacy.env` | cloud only on a new box, off on an older one |
| Which model each cloud purpose uses | `PRONIS_CLOUD_MODEL_<PURPOSE>` on `context` | `context/README.md` |

## Not covered yet

- The **headless** context has a bar on every position, but no lane runs in it.
- Two machines turning the dial at once leave a sync-conflict copy to resolve by hand.
- Changes the Background panel makes to a job land in `~/.config/pronis/jobs.local.toml`, which belongs to this machine and is not synced; the tracked `background/jobs.toml` holds only the shipped defaults.

## Technical details

**Introduction.** The code lives in `background/trust.py` (the table every number comes from), `surface/src/surface/dial.py` and `caps.py` (what a click in the cockpit writes), the engine's approval policy (`engine/src/openjarvis/security/approval_policy.py`), and `context` (where cloud spend is checked and recorded). The decisions behind it are D.21, D.32, D.40 and D.59 in `DECISIONS.md`.

**Settings.** The positions' presets themselves are `TRUST_TABLE` in `background/trust.py`, and their default is the table above.

**What an agent may run without asking.** The mail draft tool is `imap_draft`, and the engine's `always_ask_approvers` setting names who can approve its card.

**What costs money.**

- Each computer's cloud totals for the day and month are in `.pronis-shared/spend/<hostname>.json`, written by `context` alone after each paid call (`context/src/context/ledger.py`); one that cannot be read is not counted, and the cloud line's hover says so.
- The coder lane's own runs are in `~/.local/state/pronis/coder/runs.jsonl`.
- Interactive Claude Code is priced from its transcripts by `surface/src/surface/agent_spend.py`.
- The split of the day's tokens is left out until `background/observe.py` has written a snapshot.
