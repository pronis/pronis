# Contributing to Pronis

This page is for anyone who wants to change Pronis: fix something, add a feature, or argue that something should work differently. It says how the project thinks about change, so that a proposal fits on the first try. The rules it gathers live elsewhere (each section links where); this page explains why they exist and shows them on real cases.

The idea under all of it: Pronis is meant to work for as many people as possible, each on their own machine and in their own way, and not for one person's box.

## Read before you propose

Before proposing a change, read the handbook in full: the page that opens when you click **Pronis** at the top left of the cockpit (the same page is [`docs/pronis.html`](docs/pronis.html)). It says what Pronis is for, what is core and what is an addon, and how the parts fit. Then read how the part you want to change works today: its subject's hub in `docs/` (`messaging.md`, `talk-and-models.md`, `memory-and-learning.md`, `agents-and-coding.md`, `your-day.md`, `the-box.md`), the `?` page of the panel it concerns, and that part's slot in the blueprint (the Marketplace's Blueprint tab), which lists the alternatives already weighed for it.

Finally, search [`DECISIONS.md`](DECISIONS.md) for the subject. Many questions were settled already, with the options that were turned down and why, so you know whether your change settles an open question or overrules an answer. For example, someone who wants every box to run its own chat server would find D.76: that was the first plan, and it was turned down because a person who never wanted to chat would run and expose a server anyway.

## Look before you build

The code is meant to stay clean and general: one copy of each mechanism, extended for a new case rather than copied beside the old one. So before writing anything that is not small, look for what already does part of the job, in this order: the memoryfield (the `hai-memory` search holds a page per skill, repository, tool and script), this codebase (the code graph, `codegraph_explore`, finds a symbol with its callers in one query), then other git repositories and existing projects on the web. What exists is used or forked, never rebuilt. The rules are in the Build section of [`machine/alignment/ENGINEERING.md`](machine/alignment/ENGINEERING.md), and the claude-shared setup below runs these lookups for you.

A choice or a number someone could reasonably set differently is a setting with a safe default, never a constant in the code: a size limit, a timeout, how many times a step is retried, a threshold, an hour of the day. It goes where its part's other settings already live (the coding lane's are in `background/tiers.toml`, for example), and a person's own value goes in their box's config, never in the default that reaches every box. Only mechanism stays in code, such as a value a protocol fixes. A number in code that someone questions is usually a setting that was missed.

Two places in particular are where their kind of work goes:

- **Every model call goes through context**, the local proxy (`:18701`), never around it. That is where the spending caps, the ledger of every call and the redaction of what leaves the box are enforced; a call that skips it skips all three.
- **Local models get their work shaped for them.** A small model does well on small, checked steps and badly on one big prompt. [Small questions, then one answer](docs/local-model.md) explains the approach: code cuts the work into steps, each step gets its instructions and only the context it needs, the model picks from a fixed list where it can, and code checks the answer and computes every number. A behaviour that must hold is enforced by code on the model's answer, never by a line in the prompt alone. [Talk and models](docs/talk-and-models.md) shows how a request is routed to a local model, a friend's or the cloud.

## Start from a problem you have

We build something because we have the problem it solves, which means we will actually use the solution and notice when it falls short. A feature nobody runs is never tested by real use, and it rots without anyone seeing it.

- **A real case:** removing a model from a model box was refused whenever any job had declared the box busy. The owner hit that refusal while a long benchmark held the box on another model, so the rule was narrowed to refuse only when something uses or needs that model (D.154).
- **The other side:** a native Windows port was costed at two to four months and not started, because no one had asked for it and there was no Windows machine to check it on (D.137). WSL2 covers that need today.

Building for someone else is fine when that person exists and asked. Pooling several laptops' memory into one model is ready but off on every box: the owner will not use it, but someone with the hardware may (D.149).

## Built for many people

Pronis should fit as many people as possible. Three habits follow from that.

**A disagreement about how something works usually becomes a setting.** If you would want it to work differently, someone else probably would too, so the answer is often a setting with a safe default rather than a change of the default for everyone. Messages, for instance, asks one question at setup: off, your own server, or an account on a friend's server (D.76). Talk's tools menu lets each box switch engine tools off for itself (D.155). The setting should answer a real disagreement, from a real person: an option nobody asked for is code everyone has to carry. A choice like that goes in the person's own config, never in a default that reaches every box ([`machine/alignment/ENGINEERING.md`](machine/alignment/ENGINEERING.md), Build).

**Think about other people's boxes.** Someone else runs this on hardware, accounts and habits that are not yours. Anything your change needs on their box (a config key, a migration, a system package) ships as setup in the same change, so their box picks it up on its next sync or install run and nobody has to remember a manual step. Companions used to install from a terminal tab, and one friend's box never opened that tab, so its apps stayed missing until someone noticed; now the sync installs and updates them by itself (D.158). Likewise, a feature for a device or subscription you lack is kept and documented for whoever has it, never judged by whether you can use it.

**Nothing personal in the code.** No hostname, username, home path, key or real name goes in a tracked file. A list of people or their ids belongs in the person's own config, and the code holds only the mechanism.

**Be critical of what you hand to others.** Whatever you commit, document or write to a memoryfield page is read by other people and their agents, on every box. A memoryfield page holds only a fact that is true on any box, never anything personal. And no AI slop, in the sense of the [No AI Slop manifesto](https://www.slopmanifesto.com/): slop is putting less effort into producing something than you ask the reader to spend understanding it. Using AI is fine; passing its output along without taking responsibility for its quality is not. Read, cut and check what an AI wrote, code or prose, before anyone else has to.

## Off by default for anything risky or not for everyone

A feature that touches privacy, acts on its own, or that not everyone would want is opt-in: off on a fresh install, switched on by the person who wants it. That covers anything that reads more of someone's life, and anything that powers off, sends, deletes or spends.

- **Messages** is off until you choose it, and off installs no server and joins nothing (D.76). **Answering `@jarvis`** in a bridged chat is off even with Messages on.
- **The desktop senses** (the notification monitor, the file watcher, the ActivityWatch poller) are an addon that is off on a fresh install, because otherwise they would run on a box nobody asked (D.157).
- **What went wrong once:** a 20:00 shutdown default meant for one person's box powered off another of their machines and armed a friend's box (2026-11-10). That choice now sits in each person's own config.

## Addons and the blueprint

Core is what every box runs: the engine, the context proxy, the cockpit shell, the background runner and memory. Everything else is an addon: a feature a box can do without, usually its own repository with a `addon.toml` manifest, switched on and off in the Marketplace. An addon never edits a core file and core never names an addon; the manifest declares what the addon brings (panels, jobs, engine tools, services, setup steps) and which blueprint slots it fills, and four tests fail if that separation slips. Changing core directly was turned down because such changes break on every core update and give no guarantee that they fit the blueprint (D.152).

So a new feature most likely starts as an addon. [Writing an addon](docs/addons.md) has a complete manifest you can copy (a weather panel with its job and health check) and the commands to try it on a throwaway home before it has a catalogue row. Events and news, money, voice and Messages all started inside core and moved out this way.

## Companions are part of the system, not ours to maintain

A companion is a program we did not write that Pronis installs and uses: Claude Code and oh-my-pi in the Terminal panel, ActivityWatch, Syncthing, Obsidian, Tailscale, anneal-memory, the speech engines behind Voice. We treat each one as a part of the system: the Marketplace installs it, the sync keeps it at the version Pronis pins, its card links its own documentation, and Pronis reads it through its own public interface. The cockpit's Time spent tile and the idle check for background jobs, for example, ask ActivityWatch's own server instead of reimplementing what it measures.

They also stay interchangeable, and we do not maintain them. We pin a version and use what the project ships, without forking it, so its developers carry its upkeep. Two programs can fill the same role: the Terminal panel runs Claude Code or oh-my-pi, whichever the person has, and an addon can declare a capability so that its alternatives exclude each other and swap in one switch. When a mature project already does the job, it is used rather than rebuilt: laptop pooling uses llama.cpp's own RPC server, which every box already has, and Mesh-LLM was turned down because it would mean a second router and a patched llama.cpp to keep alive (D.149). The engine itself is the one exception: OpenJarvis is forked as EvolveJarvis, because the engine is where Pronis changes the most.

## How a change lands

Every box pulls and runs what lands on `main` on its next sync, which runs once a day. A commit on `main` is therefore a release to everyone, yours included, and the gate (`./.conductor-check` in each repository) passes before every commit. GitHub runs this repository's gate on every pull request too, without the tests that need a private repository (`.github/ci/skipped-tests.txt`), so a box that has those repositories still runs the whole gate. On a box, the gate skips the full-install tests and the bench tests while `machine/install` and `machine/bench` are unchanged since they last passed there; `GATE_ALL=1 ./.conductor-check` runs them anyway, and the pull request's run always does. The gate needs `dash` on the box (`sudo pacman -S dash` or `sudo apt install dash`): some tests run scripts under it, as Debian's `/bin/sh`, and the gate stops first when it is missing.

While you work, `python3 background/run_tests.py` runs only the tests your changes can affect, committed or not, and says how many it left out. It needs a map of what each test uses; without one it runs every test. Making the map takes a computer with Pronis installed (`install.sh`), in its checkout or a worktree made by `worktree.py`; in a plain clone, name the test files instead. To get one:

1. Install `strace` (`sudo pacman -S strace` or `sudo apt install strace`).
2. Switch on `test-map` in the Background panel, which records the tests while you are away, or make the map now with `engine/.venv/bin/python background/affected.py record --workers 4` (20 to 30 minutes the first time, later only what changed).
3. Edit, then run `python3 background/run_tests.py`. Add `--all` for every test, or name test files to run exactly those.

It is a shortcut for the loop between edits, never a replacement for the gate, which still runs everything: the map cannot see what lies outside the repository ([how it works, and what it misses](docs/coding-lane.md#running-the-tests-a-change-can-affect)).

Never work around a gate: not the trust dial, not an approval card, not a failing check. If one blocks you, report that it blocked you and why; a gate that is wrong gets fixed in the open, never bypassed.

Because people run `main` every day, it takes changes in two ways only:

- **A bug fix goes straight to `main`**, as one commit whose message starts with `fix:` (or `fix(<area>):`), once the gate passes, with a test that fails without the fix. A wrong sentence in a page or a test that went stale is a bug too (`fix(docs):`, `fix(test):`). On a box set up by `install.sh`, a `pre-push` hook refuses a push to `main` that carries any other kind of commit. Only the repository's admins can push to `main` at all; everyone else opens a pull request, for a fix too.
- **Everything else comes as a pull request:** a feature, a refactor, a change to how something already works, a reorganised set of pages, anything that takes more than one commit. Work on a branch of your fork (below); on a box, `engine/.venv/bin/python machine/scripts/worktree.py add <topic>` makes the branch in a worktree beside the live checkout with the sidecars linked, so its gate runs (`--real <sidecar>` gives a sidecar its own worktree for a change across repositories, and `worktree.py remove <topic>` takes it away; a linked sidecar is the live checkout, so never run git inside one). Open the pull request as a draft with its first commit, so everyone sees what is in progress and can say early when it clashes with their own work; mark it ready for review when it is done. The owner merges it with **squash and merge**: the whole pull request becomes one commit on `main`, titled with the pull request's title and carrying its description, so `main` reads as one line per change while the branch's commits stay on the pull request.

**Work from a fork.** Anyone with a GitHub account can: `gh repo fork pronis/pronis --clone` makes yours, you push your branch there, and `gh pr create --draft` opens the pull request here. The other public repositories work the same way. Forks keep the branch list here short, so a branch in these repositories is for the maintainers and for work several people push to; it is deleted when its pull request merges. On your first pull request, the checks start only once a maintainer has approved their run.

Before you open a pull request or an issue:

- **Look at what is already open.** Run `gh pr list` and `gh issue list --search "<a few words>"` (or look at the Pull requests and Issues tabs). If someone is already on it, comment there or link to it rather than opening a second one.
- **One topic per pull request, and one pull request per topic.** Two unrelated changes are two pull requests, so each can be reviewed, merged or reverted on its own. Changes in the same scope in one repository are one pull request: a follow-up, a fix it needs, or a step that has to merge with it is pushed onto it, never opened beside it.
- **Title it as the commit it will become** (below): it is the line `main` will show.
- **Say why, what and how you checked it, briefly.** The description says what problem the change solves, what it changes, and in a line how you verified it (the tests you ran, what you looked at on a running box, what you could not check), and names any `DECISIONS.md` entry it adds or overrules. Leave out what the diff already shows; most descriptions fit in under 120 words. The template GitHub opens with has these headings.
- **The description holds the decided change.** Settle the choices that are yours to make before you open it, or soon after. A question that is truly for the reviewer goes in a comment on the pull request, where they read, since the description becomes the commit on `main`; anything you notice outside the change gets its own issue.

Before it is marked ready, and again before it is merged:

- **Check it was thought through.** Ask what else the change makes wrong or leaves behind: code, tests, settings, setup steps and pages elsewhere in the codebase (`git grep` the names it changes). Fix them in the same pull request, so it finishes what its title says.
- **Keep the title and description true.** When the pull request changes, edit its title and description so they say what it now does and why; they become the commit on `main`, never a comment below it.
- **A change across repositories uses one branch name in each.** The gate here builds each sidecar from its branch of the same name when there is one, in your fork first and then in the `pronis` repository, otherwise from the `main` here. It finds your fork by name, so keep the name GitHub gives it. A sidecar branch that is behind its `main` therefore fails this gate on things already fixed there: merge `main` into every one of them and push those first, then push here.

### The title and the squash commit

A squash merge turns the pull request into one commit: its title becomes the commit's first line, with GitHub adding the pull request's number, and its description becomes the commit's body. Write both for someone reading `git log` a year from now.

The title follows [Conventional Commits](https://www.conventionalcommits.org/): `type(scope): what is now true`, for example `feat(lane): a goal in an empty repository starts by looking for a project to build on`. A check on every pull request refuses any other shape. The type says what kind of change it is:

| Type | The change |
| --- | --- |
| `feat` | Something new people can do or see |
| `fix` | Something that behaved wrongly now behaves rightly; the only type that may go straight to `main` |
| `docs` | Pages only, no code |
| `refactor` | Code reorganised, with the same behaviour |
| `perf` | The same behaviour, faster or lighter |
| `test` | Tests only |
| `build` | Install, packaging or dependencies |
| `ci` | The GitHub workflows |
| `chore` | Housekeeping that fits none of the above |
| `revert` | Undoes an earlier commit, named in the body |

- **The scope** is optional: the part the change is about, in lowercase, as people name it (`lane`, `install`, `sync`, `surface`, `bench`).
- **The text after the colon** starts in lowercase, says what the change makes true rather than what you did, and has no full stop. The whole title stays within 100 characters.
- **A `!` before the colon** (`feat(sync)!: …`) marks a change that breaks something people rely on, or needs a step on their box; the description then has a paragraph starting `BREAKING CHANGE:` that says what to do.
- **The label follows the type.** Once the title passes, the pull request gets its type's label: `feat` gets `enhancement`, `fix` gets `bug`, `docs` gets `documentation`, `perf` gets `performance`, every other type a label of its own name, and a `!` adds `breaking`. Issues use the same labels, so `label:bug` lists the bug reports and the fixes together, and GitHub's generated release notes group a release's pull requests by them. Change the title and the label follows. A pull request from a fork cannot be labelled by the check, so the owner labels it.

The commit on `main` then reads:

```text
feat(lane): a goal in an empty repository starts by looking for a project to build on (#7)

## Why
…
## What changes
…
## How it was verified
…

Co-authored-by: Name <email>
```

When the owner merges, the message box shows this commit before it is made. It is read once there: the title in this form, no leftover template comments, and a `Co-authored-by:` line for each other person whose commits it carries. A bug fix pushed straight to `main` takes the same title form, `fix` or `fix(<scope>)`.

What goes where:

- **An idea or a problem you cannot fix yourself** goes in an issue on GitHub (`github.com/pronis/pronis/issues`). An issue is also the light way to say you have started on something before there is a branch worth showing. Open a pull request when you know how to implement the change; until then the discussion on the issue decides its shape.
- **A new feature** may land before it is fully polished, as long as someone owns it and keeps improving it. Nobody depends on it yet, so it takes nothing away from anyone. The Inbox drafts a reply to each waiting message, but its prompts and its setup on the AI side are not tuned yet, so the shipped layout leaves the panel out until you add it; money runs, but its categories still need checking by hand. Both were added features with an owner, so both could land early. Say on its `?` page what does not work yet, and make it an addon that is off by default if it acts on anything by itself.
- **A change to how something already works** needs the most care, all the more as it gets bigger: other people use the current behaviour and may rely on it. Say what problem it solves, and if it overrules an entry in `DECISIONS.md`, say which one and why. The reasoning behind a behaviour change goes into `DECISIONS.md` in the same pull request.

Getting your own box running is [Your first Pronis box](docs/tutorials/first-box.md).

## Keep the docs with the code

A change is not done until what a person sees is explained. Every panel has a `?` page in `docs/`, and a change to what a panel shows updates that page in the same change; a new system also gets its place in the handbook, and a new page is linked from its subject's hub (a test in surface fails if either half is missing). A step a person must run by hand is documented in the same change, and the reason behind a behaviour goes in the commit message or in `DECISIONS.md`, so the intent outlives the code. Where each kind of knowledge goes (docs, decisions, plans, memory pages) is in [`WHERE.md`](WHERE.md).

You do not have to remember all of this. The rules live in the project's [`CLAUDE.md`](CLAUDE.md) and in [`machine/alignment/ENGINEERING.md`](machine/alignment/ENGINEERING.md), which it imports: its "Plan and verify" sections hold the documentation rules above, and the `CLAUDE.md` "Memory" section says where a fact learned during the work goes. An AI coding agent started in this repository reads both, so it updates the docs as part of the change.

## Work with the same setup: claude-shared

We advise running Claude Code through the **claude-shared** launcher in the cockpit's Terminal panel, so that you work with the same setup the owner uses. It starts your own Claude Code, on your own login, with the shared setup kept in `memoryfield/claude` (its instructions, rules, hooks and plugins) in place of your personal settings, which stay untouched for the plain **claude** launcher ([The terminal](docs/terminal.md)). The same setup also exists as a separate profile for a desktop terminal, built by `memoryfield/claude/install-profile.sh` (see the [`memoryfield` README](memoryfield/README.md)). The setup is meant to:

- **Do what you asked, test first.** The `writing-code` skill runs each change as test-driven, intentional development: the smallest change that does the job, a test written before the code, and evidence before calling it done. It does what you asked and nothing beside it.
- **Be checked by using it.** The agent's tests are half the check. The other half is you testing what it made, the way a person would use it.
- **Keep large changes small.** The ponytail plugin keeps the code lean while it is written, and `/ponytail-review` reviews a large diff for code that should not exist.
- **Spend as few tokens as possible.** Terse replies (the caveman plugin), lookups through the memory pages and, when installed, the code graph instead of rereading files, and cheaper models for bounded pieces of work.
- **Ask you only when you are needed.** The agent takes the sensible default and says so in a line; it stops to ask only for a decision that is really yours, such as scope, something hard to undo, or a trade-off.

## A robust system

Pronis is meant to survive being restarted, at any moment, without anyone tidying up after it. A service can be restarted while it works: the background runner passes over its jobs every five minutes and starts each one whose turn has come, a companion that failed to install is tried again on a later sync, and a coding run that fails a step is retried or marked for review while the run goes on. You can restart your computer and keep your terminals: each cockpit terminal tab is recorded, starts again in its folder after a reboot, and the resume button (▶) left of the tabs wakes the agents that were in it ([The terminal](docs/terminal.md)). Build your change the same way: a job that is cut off halfway retries or picks up where it stopped, and state is written so that an interrupted write never leaves a broken file behind.

## Made for different ways of working

People use Pronis differently, and it should suit each of them. You can do everything from the Terminal panel alone. It is just as easy to read and edit in your own editor: Ctrl+click a file path in a terminal tab opens it in your editor at that line (Zed by default, or any editor you name in `PRONIS_EDITOR`), and Zed can open or join a cockpit tab from inside the project ([How to read and edit code with an editor](docs/how-to/read-and-edit-code-with-an-editor.md)).

Feel free to add panels just for yourself. An addon is the way to do it: it can stay on your box only, and a manifest tried with `PRONIS_ADDONS_CATALOGUE` needs no row in the shared catalogue ([Writing an addon](docs/addons.md)). If it turns out useful to others, it can become a supported addon later.

## Tell us what you hit

Report any feedback: a bug, something confusing, a page that did not answer your question, a default that did not suit you. Open an issue on GitHub (`github.com/pronis/pronis/issues`), after a look at the open ones. The new-issue page offers four kinds, each labelled for you: a bug report (`bug`), a feature request (`enhancement`), a page that is wrong or missing (`documentation`) and a question (`question`); a bug report also gets GitHub's issue type Bug, and a feature request the type Feature. Bug reports and feature requests also ask which part of Pronis they are about, using the same parts as the documentation's hubs. Feedback from someone running a box that is not the owner's is exactly how the problems that only show on other machines get found.

## Become a collaborator, own a part

Pronis is meant to be worked on by more people than the one who started it, in the spirit of open source: anyone running a box should be able to understand the system well enough to get real use out of it, change it, and become a full collaborator. The best way there is to own a part of the project: an area you care about, where you know how things work, review what changes and decide what comes next. Today the owner holds the vision and what AI can do in the system, and one collaborator owns security. UI and UX have no owner yet, and neither do several other areas; if one of them is yours, say so.

## Current state: platforms

- **Linux is the only platform the full system runs on.** The installer, the systemd units, the cockpit window, the coding lane's sandbox and the desktop sidecars all assume it.
- **On a Mac, run the VM guide:** there is no native port (D.146). An Apple-silicon Mac runs an arm64 Linux guest; [On a Mac](docs/how-to/run-in-a-vm.md#on-a-mac) lists what differs.
- **On Windows, only the guest app runs:** it borrows the owner's model over the tailnet. **Windows users who want to run or contribute to the full system should use WSL2**, which runs the Linux stack unchanged with the cockpit in the Windows browser; the steps are in [On Windows, use WSL2](docs/windows.md#on-windows-use-wsl2). A native Windows port of the full system was inventoried on 2026-11-15 and not started: no one has asked for it, there is no Windows machine to verify on, and it was estimated at two to four months. Detail: [`docs/windows.md`](docs/windows.md); decision: D.137 in [`DECISIONS.md`](DECISIONS.md).
