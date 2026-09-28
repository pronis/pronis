# Trust, approvals and spending

HAI OS runs agents that can execute commands, and it can pay for a cloud model
when the local one is not enough. How far it may go without asking you is set
in one place, the trust dial. This page explains what the dial controls, what
reaches you as a question, and what the machine may spend.

The code lives in `background/trust.py` (the table every number comes from),
`hai-surface/src/hai_surface/dial.py` and `caps.py` (what a click in the
cockpit writes), the engine's approval policy
(`EvolveJarvis/src/openjarvis/security/approval_policy.py`), and
`hai-context` (where cloud spend is checked and recorded). The decisions
behind it are D.21, D.32, D.40 and D.59 in `DECISIONS.md`.

## The idea in one paragraph

Separate sliders for spending, daily usage, which commands run unasked and how
often the machine may interrupt you would make you reason about four numbers to
answer one question: how much do I trust this to act without me? The dial is
that question. Each of its four positions sets all of those limits at once, and
nothing else in the system invents a limit of its own. You can still adjust the
money per position, and you can still make exceptions for single tools, but the
dial is where you start.

## The four positions

| | observer | assistant | partner | experimental |
| --- | --- | --- | --- | --- |
| Cloud spend: per task / day / month | $0.05 / $0.25 / $2 | $0.25 / $2 / $20 | $1 / $10 / $100 | $2.50 / $25 / $250 |
| Local tokens per day for background work | 20,000 | 150,000 | 750,000 | no limit |
| What agents run without asking | nothing | reading only | reading and writing files | reading and writing files |
| Dreaming may surface an item unprompted | never | one per run | one per run | one per run |
| Dreaming's own changes approved for it | none | informational ones | informational and reviewed ones | same as partner |
| Your Claude Code terminal asks permission | yes | yes | yes | **no** |

A fresh machine starts on **assistant**. Experimental is partner plus one
thing: the Claude Code terminal in the cockpit runs without its permission
prompts. It never opens the cloud any further; only the main conversation lane
may ever ask for a cloud model, whatever the dial says.

## Turning the dial

Open the **Trust** panel in the cockpit and click a position. The click takes
effect at once, with no restart:

- the money caps for that position are published to `hai-context`, which
  checks them before the next cloud call;
- the engine's approval bars (below) are set to that position's values;
- dreaming reads the new position on its next run.

Under the dial are that position's three money caps. Type over one to hold your
own number for that position only; empty the box to go back to the preset. The
bar underneath is today's spend against the daily cap, and the lines below it
show today's local tokens and the cloud ledger.

Your position and your caps are saved in `background/dream.local.toml`. That
file is not tracked by git; Syncthing carries it to your other machine, so both
share one dial. If both machines change it at the same moment, Syncthing keeps
one and leaves the other as a `sync-conflict` copy beside it.

Only the cockpit can turn the dial or change a cap. An agent running in one of
the cockpit's terminals holds a different key and is refused, so it cannot
raise its own limits.

## What an agent may run without asking

Every shell command an agent wants to run is sorted into a class, from least to
most dangerous: **read**, **write**, **network**, **install**, **destructive**.
A command the classifier does not recognise counts as write, and a chain of
commands counts as its most dangerous part.

Each situation an agent can be in has a **bar**: the highest class it may run
without asking. Anything above the bar becomes a question for you.

- **interactive**: you are at a terminal typing to the engine yourself. Write,
  on every position.
- **autonomous**: an agent working on its own while you may be around: the
  avatar's conversation lane, the metered coding terminal (`omp-hai`) and
  coding agents connected over ACP. This is the bar the dial mostly moves.
- **sandboxed**: a coding-lane run already locked inside a sandbox that can
  only write its own copy of the repository. Everything is allowed there,
  except on observer.
- **headless**: defined for runs with nobody to ask; nothing uses it yet.

**Installing software always asks**, whatever the bar and whatever you allowed
before, except inside a sandboxed coding run.

### Exceptions for one tool: the Agent gate panel

The **Agent gate** panel shows the autonomous bar and the rules you have added
on top of it. To always allow or always refuse something, type the tool name
(`bash`, `write`, …), optionally pick a command class, and press Allow or Deny.
A rule applies to the coding terminal and every autonomous agent. Changing the
bar or removing a rule takes two clicks: the first arms it, the second sends it.

Clicking the dial resets the bars to that position's values, including a bar
you changed here. Your rules are kept.

## Answering a question

A command above the bar parks as a card with **Approve** and **Deny**. It
appears in the **Approvals** panel, as a floating card on cockpit pages that do
not show that panel, and beside the orb. A question from the coding terminal
also raises a desktop notification.

The coding terminal waits **20 seconds** for your answer. After that its
command is refused and the agent is told so, but the question stays open:
answer it anyway, and your answer applies when the agent tries again, which it
usually does. The wait is short on purpose. The coding agent's host gives the
check 30 seconds and then runs the command regardless, so waiting longer would
mean an unanswered question lets the command through.

## What costs money

Local models cost nothing per call. The daily token limit above exists so
background work cannot keep the machine busy all day; at 80% of it dreaming
switches to short answers, and at 100% it stops until the next day.

Only the cloud costs money, and a cloud call happens only when a lane
explicitly asks for one for a named purpose (reasoning, code, long context,
cheap, memory wrap). Each purpose maps to one fixed model, so where a request
goes is known before it leaves. Every attempt is written to the cloud ledger,
whether it was sent, refused or failed, with the model, the reason, the tokens
and the cost.

The caps are hard stops, checked before anything leaves the machine: a call
that would cross the task, day or month cap is refused and recorded as
blocked. Before a request leaves, your texting history and vault notes are
excluded from what is sent, and anything that looks like a secret or personal
data is redacted. The cloud key lives only inside `hai-context`; no agent ever
sees it.

The **Budget** panel shows the same day from the system snapshot: tokens spent
against the dial's daily limit, split into local calls and cloud calls with the
cloud cost, and across both machines when both report.

## Settings

| What | Where | Default |
| --- | --- | --- |
| Dial position | Trust panel, saved to `background/dream.local.toml` | assistant |
| Money caps per position | Trust panel, same file | the table above |
| Autonomous bar and per-tool rules | Agent gate panel, held by the engine | the dial's bar, no rules |
| Positions' presets themselves | `TRUST_TABLE` in `background/trust.py` | the table above |
| Which model each cloud purpose uses | `HAI_CLOUD_MODEL_<PURPOSE>` on `hai-context` | `hai-context/README.md` |

## Not covered yet

- The **headless** context has a bar on every position, but no lane runs in it.
- Two machines turning the dial at once leave a sync-conflict copy to resolve
  by hand.
- Changes the Background panel makes to a job land in the tracked
  `background/jobs.toml`, not in your untracked overlay, so they show up as
  uncommitted changes in the repository.
