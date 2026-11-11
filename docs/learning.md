# Learning a capability

When the machine meets something it cannot do yet ("convert HTML to Markdown", "read a PDF's tables"), it can learn it: research how the thing is done well, write itself a skill, look for an existing project that already does it, and test that project in a sandbox. Everything it changes along the way waits for you in the evening review on the [Morning page](morning.md). The decision behind it is D.83 in `DECISIONS.md`.

## The idea: code runs the chain, models answer questions

A small local model cannot be trusted to plan an hour of research, pick sources, clone repositories, run their tests and judge the results, all in one conversation. It loses track, and every step it gets wrong is an hour lost. So nothing in this chain asks a model to orchestrate. Ordinary code runs every step in a fixed order. A model is asked only narrow questions with a short structured answer: "rank these ten search results by authority", "which of these repositories fits the need", "write a skill from these three quoted pages". Each of those calls goes through hai-context, which caps its cost and records it.

The whole chain is one tool, `learn`, that the avatar can call with a single argument: the need, in plain words. The model's whole job is to notice that something is missing and name it. This is how a weak local model can start work far beyond what it could do alone.

## What a run does

First, the run looks at what this setup already has. It searches the memoryfield, which holds a page for every skill installed here (the `hai-kit` packages among them), with the query "skill for: <the need>". If a skill comes close enough, the run stops there: nothing is researched or drafted, and the notice names what already covers the need. "Close enough" is a similarity score of 0.72 by default, set with `HAI_LEARN_EXISTS_SCORE`. On 2026-11-11, needs a skill already covered scored 0.74 to 0.91 on this setup's memoryfield, and needs nothing covered scored 0.59 to 0.70. If the memoryfield cannot answer, the run goes on as if nothing were found. The case that led to this check: asked to convert HTML to Markdown, the chain drafted a new skill although hai-research already ships `web-to-markdown`.

After that look, a run is two separate processes that share only files, so each starts with an empty context and focuses on one thing.

1. **The skill run.** `hai-research ask --critic` searches the web. A reasoning model ranks the results by how primary they are (the project's own documentation before a blog post) and the best few are read and written up as a cited research page. `hai-research skill-draft --from-page` then drafts a skill from the sources that page quoted. The skill is staged, never installed: it waits as a pending proposal until you approve it in the evening review, which writes it to the agents' library, `~/.agents/skills/<name>`. It never goes into your own Claude Code skills. A `.hai-drafted` file in its folder makes the coding lane hold it to the drafted threshold: it needs three passing runs before it is trusted like a skill you wrote.
2. **The repository run.** `background/scout.py` asks a reasoning model to phrase up to three GitHub search queries from the need, one per facet (a prose need searched word-for-word matches almost nothing, and a compound need like "pentest and OSINT" ANDed into one query matches neither), searches GitHub for each and unions the results, drops archived, forked, unlicensed, stale and little-used repositories in plain code, and asks a reasoning model to rank what is left for fit. The best few are cloned into a sandbox, installed with the network on, and tested with their own test suite with the network cut. The details are in [The coding lane](coding-lane.md), under "The repository run".
3. **What next.** If a repository passed its tests, the result names it to adopt. If none did, the result is a goal for the coding lane to build it, with the lowest model tier that the lane's `[selection]` rules allow for new code. The lane chooses the tier from its own record of which models passed which kind of work (`background/tier_selection.py`).

## Where the changes go

Every change is a proposal in `.hai-shared/proposals/`, listed in the evening review as a diff, like a pull request:

| Change | State when you see it | What the buttons do |
| --- | --- | --- |
| A drafted skill | waiting | **Approve** installs it in the agents' library; **Approve and share** also publishes it in hai-kit's `hai-learned` package; **Reject** drops it |
| A skill another box shared | waiting | **Approve** installs it here; **Reject** drops it and it is not offered again |
| A memoryfield page an agent wrote | already written | **Keep** closes the card; **Cancel** deletes it on every machine |
| A repository that passed (a `code/github-repo` page) | waiting | **Approve** writes the page; **Reject** drops it |
| A branch from the coding lane | waiting | **Approve** fast-forwards the base branch; **Reject** leaves the branch alone |

A drafted skill is not live before you review it: a model wrote it from web pages, and its text steers the agents that read it. Nothing the learning chain produces is installed until you approve it.

## Sharing a skill with other boxes

**Approve and share** installs a drafted skill here and publishes it in the `hai-learned` package of the `hai-kit` marketplace, which lives in the memoryfield repository (`hai-memoryfield/plugins/hai-learned/`). The share is a commit there, and `git_sync` pushes it like any other. It refuses a skill whose text names this computer, its user or its home folder, because the marketplace reaches other people, and it refuses on a computer whose memoryfield checkout may not publish (`hai.push` set to false).

A shared skill then reaches other people in two ways:

- **Another HAI OS box** pulls the memoryfield through `git_sync`. Its `offer-shared-skills` background job, which runs at most once an hour and costs no tokens, turns each skill in `hai-learned` that the box has not installed in its agents' library, and has not been offered before, into a pending card in that box's evening review. The card's reason reads "shared through hai-kit" and it offers **Approve** and **Reject** only, since the skill is shared already. Nothing is installed until that box's owner approves it, and a rejected skill is not offered again. The job is on by default; turning it off in that box's Background panel stops the offers there.
- **Someone using Claude Code** without HAI OS runs `claude plugin install hai-learned@hai-kit` once the marketplace is added (`hai-memoryfield/README.md`).

The drafted mark (`.hai-drafted`) travels with the skill, so a receiving box's coding lane holds it to the same threshold as a skill drafted there.

## Running it

From the avatar: ask it to learn something. It calls `learn`, answers at once, and notifies you when the run ends, usually within the hour.

By hand, from the `hai-os` checkout:

```sh
HAI_TOKEN="$(cat ~/.config/hai/tokens/gateway)" \
  EvolveJarvis/.venv/bin/python background/learn.py --need "convert HTML to Markdown in Python"
```

It prints one JSON object and saves it as `result.json` under `~/.local/state/hai/learn/<run>/`. `--draft-anyway` skips the first look, for a need you know is not covered although something scores close to it. `--skip-skill` and `--skip-repos` run one half only; `--max-sources` (5) and `--max-repos` (3) bound the work.

To act on proposals without the cockpit:

```sh
EvolveJarvis/.venv/bin/python machine/proposals.py list
EvolveJarvis/.venv/bin/python machine/proposals.py approve|keep|cancel|reject <id>
EvolveJarvis/.venv/bin/python machine/proposals.py keep-applied   # every applied one
```

## Limits

- The repository install step has the network fully open: bwrap can cut the network or share it, not filter it. The sandbox holds no secrets and the repository's own copy is the only thing it can write.
- A drafted skill reaches the coding lane only after you approve it.
- A good tool that is young or lightly-starred is dropped by the star and age floor (`--min-stars`, default 20) before the critic can judge it, so a new project will not be found until it has a following. Lower the floor to widen the net at the cost of more low-quality candidates reaching the critic.
- A private repository is never found: the search is GitHub's public API.
- A proposal that changes files or a branch can only be acted on from the machine that made it. A page proposal works from either.
- Only Python projects have been tested end to end; the Node, Rust and Go install recipes have not run yet.
