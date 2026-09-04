# machine/alignment — Blueprint slot 12 item 1

Proposals only. `proposals/SOUL.md` is the constitution (ordered priorities,
principal hierarchy owner > trusted > unknown, voice) and `proposals/USER.md`
the user model; both are drafted from the owner's global `~/.claude/CLAUDE.md`
("Partnership" + "Core Principles" → SOUL, "Who You Work With" → USER). Neither
is installed into `~/.openjarvis/`: installing is the owner's review step, and
after that an eval regression (`machine/evals`) blocks a SOUL edit.

`config.example.toml` raises the `[system_prompt]` budgets the drafts need
(SOUL 8000, USER 3000; upstream 4000 / 1500). `test_alignment.py` loads it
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
