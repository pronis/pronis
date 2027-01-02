# Learning a capability

When the machine meets something it cannot do yet ("convert HTML to Markdown", "read a PDF's tables"), it can learn it. It researches how the thing is done well, writes itself a skill, looks for an existing project that already does it, and tests that project in a sandbox. Everything it changes waits for you in the evening review on the [Morning page](morning.md).

## The idea: code runs the chain, models answer questions

A small local model cannot plan an hour of research, pick sources, clone repositories, run their tests and judge the results in one conversation. It loses track, and every wrong step costs an hour. So no step asks a model to orchestrate: ordinary code runs every step in a fixed order. A model gets only narrow questions with a short structured answer: "rank these ten search results by authority", "which of these repositories fits the need", "write a skill from these three quoted pages". Each call goes through context, which caps its cost and records it.

The whole chain is one tool, `learn`, that the avatar calls with a single argument: the need, in plain words. The model only has to notice that something is missing and name it. This is how a weak local model can start work far beyond what it could do alone.

## What a run does

First, the run looks at what this setup already has. It searches the memoryfield, which holds a page for every skill installed here (the `kit` packages among them), with the query "skill for: <the need>". If a skill comes close enough, the run stops: nothing is researched or drafted, and the notice names what already covers the need. "Close enough" is a similarity score of 0.72 by default. If the memoryfield cannot answer, the run goes on as if nothing were found. The check exists because the chain once drafted a new skill for converting HTML to Markdown although the `research` plugin already ships `web-to-markdown`.

After that look, a run is two separate processes that share only files, so each starts with an empty context and focuses on one thing.

1. **The skill run.** The run searches the web. DeepSeek V4.1 Flash ranks the results by how primary they are (the project's own documentation before a blog post) and the best few are read and written up as a cited research page. The run then drafts a skill from the sources that page quoted. The skill is staged, never installed: it waits as a pending proposal until you approve it in the evening review, which writes it to the agents' library, `~/.agents/skills/<name>`. It never goes into your own Claude Code skills. The coding lane holds it to the drafted threshold: three passing runs before it is trusted like a skill you wrote.
2. **The repository run.** The run asks a reasoning model to phrase up to three GitHub search queries from the need, one per facet. (A prose need searched word-for-word matches almost nothing, and a compound need like "pentest and OSINT" ANDed into one query matches neither.) It searches GitHub for each query, unions the results, drops archived, forked, unlicensed, stale and little-used repositories in plain code, and asks a reasoning model to rank what is left for fit. The best few are cloned into a sandbox, installed with the network on, and tested with their own test suite with the network cut. The details are in [The coding lane](coding-lane.md), under "The repository run".
3. **What next.** If a repository passed its tests, the result names it to adopt. If none did, the result is a goal for the coding lane to build it, with the lowest model tier its `[selection]` rules allow for new code. The lane chooses the tier from its own record of which models passed which kind of work.

## Running it

From the avatar: ask it to learn something. It calls `learn`, answers at once, and notifies you when the run ends, usually within the hour.

By hand, from the `pronis` checkout:

```sh
PRONIS_TOKEN="$(cat ~/.config/pronis/tokens/gateway)" \
  engine/.venv/bin/python background/learn.py --need "convert HTML to Markdown in Python"
```

It prints one JSON object and saves it as `result.json` under `~/.local/state/pronis/learn/<run>/`. `--draft-anyway` skips the first look, for a need you know is not covered although something scores close to it. `--skip-skill` and `--skip-repos` run one half only; `--max-sources` (5) and `--max-repos` (3) bound the work.

To act on proposals without the cockpit:

```sh
engine/.venv/bin/python machine/proposals.py list
engine/.venv/bin/python machine/proposals.py approve|keep|cancel|reject <id>
engine/.venv/bin/python machine/proposals.py keep-applied   # every applied one
```

## Where the changes go

Every change is a proposal, listed in the evening review as a diff, like a pull request:

| Change | State when you see it | What the buttons do |
| --- | --- | --- |
| A drafted skill | waiting | **Approve** installs it in the agents' library; **Approve and share** also publishes it in kit's `learned` package; **Reject** drops it |
| A skill another box shared | waiting | **Approve** installs it here; **Reject** drops it and it is not offered again |
| A memoryfield page an agent wrote | already written | **Keep** closes the card; **Cancel** deletes it on every machine |
| A repository that passed (a `code/github-repo` page) | waiting | **Approve** writes the page; **Reject** drops it |
| A lesson from a talk ([Memory](memory.md#lessons-from-talks)) | waiting, or already kept when someone you let decide said yes in the bot's room | **Approve** or **Keep** lets the assistant, or that bot, use it; **Reject** drops it; **Cancel** takes a kept one out again |
| A branch from the coding lane | waiting | **Approve** fast-forwards the base branch; **Reject** leaves the branch alone |

A model wrote a drafted skill from web pages, and its text steers the agents that read it, so it is not live before you review it. Nothing the learning chain produces is installed until you approve it.

## Sharing a skill with other boxes

**Approve and share** installs a drafted skill here and publishes it in the `learned` package of the `kit` marketplace, which lives in the memoryfield repository. The share is a commit there, and git sync pushes it like any other. It refuses a skill whose text names this computer, its user or its home folder, because the marketplace reaches other people. It also refuses on a computer whose memoryfield checkout may not publish.

A shared skill then reaches other people in two ways:

- **Another Pronis box** pulls the memoryfield through git sync. Its `offer-shared-skills` background job runs at most once an hour and costs no tokens. It turns each skill in `learned` that the box has not installed in its agents' library and has not offered before into a pending card in that box's evening review. The card's reason reads "shared through kit" and it offers **Approve** and **Reject** only, since the skill is shared already. Nothing is installed until that box's owner approves it, and a rejected skill is not offered again. The job is on by default; turning it off in that box's Background panel stops the offers there.
- **Someone using Claude Code** without Pronis runs `claude plugin install learned@kit` once the marketplace is added (`memoryfield/README.md`).

The drafted mark travels with the skill, so a receiving box's coding lane holds it to the same threshold as a skill drafted there.

## Limits

- The repository install step has the network fully open: bwrap can cut the network or share it, not filter it. The sandbox holds no secrets and the repository's own copy is the only thing it can write.
- A drafted skill reaches the coding lane only after you approve it.
- The star and age floor (`--min-stars`, default 20) drops a good tool that is young or lightly starred before the critic can judge it, so a new project is not found until it has a following. Lowering the floor widens the net but lets more low-quality candidates reach the critic.
- A private repository is never found: the search is GitHub's public API.
- A proposal that changes files or a branch can only be acted on from the machine that made it. A page proposal works from either.
- Only Python projects have been tested end to end; the Node, Rust and Go install recipes have not run yet.

## Technical details

**Overview.** The decision behind learning a capability is D.83 in `DECISIONS.md`.

**What a run does.** The similarity score is set with `PRONIS_LEARN_EXISTS_SCORE`. On 2026-11-11, needs a skill already covered scored 0.74 to 0.91 on this setup's memoryfield, and needs nothing covered scored 0.59 to 0.70.

**The skill run.** The search is `pronis-research ask --critic`, with `PRONIS_RESEARCH_CRITIC_ESCALATE=cheap` so that a cloud model ranks the results, and the drafting is `pronis-research skill-draft --from-page`. A `.hai-drafted` file in the skill's folder makes the coding lane hold it to the drafted threshold.

**The repository run.** It is `background/scout.py`.

**What next.** The tier is chosen by `background/tier_selection.py`.

**Where the changes go.** Proposals live in `.hai-shared/proposals/`.

**Sharing a skill with other boxes.** The `learned` package is `memoryfield/plugins/learned/`. `git_sync` pushes the share commit, and another box pulls the memoryfield through `git_sync`. The share is refused on a computer whose memoryfield checkout has `hai.push` set to false. The drafted mark is the `.hai-drafted` file.
