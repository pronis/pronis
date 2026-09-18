# machine/alignment — Blueprint slot 12 item 1

Proposals only. `proposals/SOUL.md` is the constitution (ordered priorities,
principal hierarchy owner > trusted > unknown, voice) and `proposals/USER.md`
the user model; both are drafted from the owner's global `~/.claude/CLAUDE.md`
("Partnership" + "Core Principles" → SOUL, "Who You Work With" → USER). Both were installed on 2026-09-14 on the owner's say, by pointing the live
`[memory_files]` at *these* files rather than copying them under
`~/.openjarvis/` — so a change to the constitution stays a diff on `main`
instead of an untracked edit nobody can review. From here an eval regression
(`machine/evals`) blocks a SOUL edit.

SOUL also carries "The owner's rulebook" — the nine rules he keeps in the vault
at `Work/Plans/HAI OS/Hai OS RULEBOOK.md`, verbatim, under the priorities list
because priority 2 is his direction in his own words. It is the one section
edited from outside this directory: clicking the face in the cockpit opens
SOUL.md editable (`hai-surface`'s `soul.py`), and a save mirrors that section
back over the vault note so the copy he reads on his phone cannot drift
(D.28). And SOUL carries "What you are running on", which is the one section
that is not from the owner's files at all: it names the five memory tiers and the
three tools that reach outside a reply (`research`, `notify`, `code`), because
a model that cannot see what it is attached to does not use any of it.

## Audience

Both drafts are loaded whole by `prompt/builder.py`, whose only filter is
`private_session` — it drops MEMORY for an unknown sender and nothing else. So
until `compose.py` existed, a stranger received "What you are running on" (the
box's memory tiers and its three outward-reaching tools) and the owner's whole
user model, both of which SOUL's own "Principal hierarchy" says must not happen.

Every `##` section of both files therefore carries an `**Audience:**` line, and
`compose.py` writes one persona per audience into
`~/.openjarvis/personas/<audience>/` — the engine's own `persona_name` seam, so
the fork needs no change. The vocabulary is `security.trust.TrustTier` (owner,
trusted, unknown) plus `judge` and `synth`, the two lanes that call a model with
no agent loop and so had no constitution at all; `none` means the section is
provenance for a human reader and ships to nobody.

    python compose.py            # rewrite every persona directory
    python compose.py --check    # exit 1 if a section names no audience, or a bad one

`--check` is what the cockpit's editor runs before a save reaches disk. An
untagged section must fail loudly: silently reaching everyone and silently
reaching nobody are both wrong, and the second looks exactly like a working
system from inside a turn. `test_compose.py` composes the real shipped files for
every audience, so a section added without a line fails the suite.

The lanes name their audience with the `x-hai-audience` header, which
`hai-context/identity.py` resolves and injects; `machine/contracts/test_audience_seam.py`
pins the header name and the audience names across the four repos that restate them.

`config.example.toml` raises the `[system_prompt]` budgets the drafts need
(SOUL 12000, USER 3000; upstream 4000 / 1500). `test_alignment.py` loads it
with the fork's `load_config`, builds the prompt with the real
`SystemPromptBuilder`, and asserts both drafts land untruncated — and that
they would be truncated under upstream's defaults, which is why the config
exists.

The tier names in SOUL are the fork's `security.trust.TrustTier` values; the
test pins that so the constitution and the enforcement layer cannot drift
apart unnoticed. Two things the builder does that the constitution only
describes: MEMORY is dropped for an unknown sender (`private_session`), while
USER is still loaded — whether the builder should drop USER too is a fork
decision, not made here.

`SOUL.md` is not tracked either, and is split rather than simply excluded.
Two boxes belong to two people whose preferences differ, and a constitution held
in one shared file turns every difference in taste into a merge conflict — but
some of it is not taste at all. So the file is split by who owns each section.
`proposals/SOUL.shared.md` is tracked and carries the four sections that are the
same on every box: the priority order, the principal hierarchy, what the system
is running on, and the scope of the file itself. Those stay a reviewable diff on
`main` with the evals in front of them. `proposals/SOUL.local.template.md` is
tracked too, and carries the shape of the five that belong to whoever owns the
box — the rulebook, how to work with them, the working principles, the voice —
with the bodies empty. `proposals/SOUL.md` is the two joined and filled in, is
what actually loads, and is local to the machine.

`compose.shared_sections_drifted()` reports any shared section whose text in
`SOUL.md` no longer matches the tracked one, and `test_compose.py` asserts it is
empty. That is what keeps the split honest: a shared section edited on one box
fails the suite instead of diverging quietly. `compose.soul_text()` falls back to
the shared file joined to the unfilled template, so a fresh checkout composes a
constitution rather than raising.

`USER.md` and `SEEDING.md` are not tracked. They describe one particular person
and are generated from that person's own global configuration, so every box
writes its own rather than inheriting someone else's: a checkout that is not
the owner's has `proposals/USER.template.md`, which carries every heading and
audience line with the bodies unfilled. `compose.py` falls back to the template
when `USER.md` is absent, so a fresh box composes a persona that knows nothing
about its owner instead of failing to start. Filling it in is the first thing
to do on a new box; `seed.py` can draft it from your own `~/.claude/CLAUDE.md`.

## Seeding (`seed.py`, `proposals/SEEDING.md`)

The PRD's "alignment seeding" candidate: SOUL.md/USER.md are drafted from the
owner's *already-stated* working rules, never invented from observed
behaviour, and never from the private vault. `seed.py` reads exactly two
files RULES.md allows for this — `~/.claude/CLAUDE.md` and
`~/.claude/skills/personal-writing-style/SKILL.md` — and extracts named
sections as verbatim quotes, each carrying its `source:line`. Its output is
`proposals/SEEDING.md`, the evidence behind the short "## Seeding" pointer
each draft carries; it stays a separate file so its full quotes never count
against the system-prompt budgets above. `test_seed.py` checks the citation
contract, not byte-equality against either live source file.

## Habit diary (`habit_diary.py`)

Spec 5: "repeated overrides of the same kind graduate into a principle" —
`background/dream_tick.py` (BG1) already carries the state for this
(`TickState.graduated_principles`, a suppression clock) but nothing that
decides *when*. `habit_diary.py` is that decision: an append-only JSONL log
of correction/override patterns; a pattern becomes a graduation candidate
once it clears **both** an occurrence floor and a day-span floor
(`[habit_diary]` in `config.example.toml` — never a literal in code, so one
chatty session or one repeated same-minute typo can't graduate); a candidate
is staged, never installed, through the same `MemoryPolicy` gate BG1 already
uses for every other model-authored write, so it lands on the same 30-day
suppression clock (`memory_policy.SUPPRESSION_DAYS`) as everything else the
loop stages. `habit_listing_page` is the visible listing Spec 5 requires for
habits — approaching-graduation candidates and staged proposals, both dated,
readable in a minute. `test_habit_diary.py` covers both floors independently
and the graduation-thresholds contract.
