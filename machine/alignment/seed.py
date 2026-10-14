"""Alignment seeding — the PRD's alignment-seeding candidate, the automatable
half of what AL2 did by hand (`proposals/SOUL.md`, `proposals/USER.md`).

The PRD line ("R-candidate: alignment seeding and probing — write SOUL.md
from the owner's *observed* style during onboarding") names one legitimate
source class for a draft's content: things the owner has already stated as
his working rules. RULES.md draws the line just as hard the other way — a
task never reads private-vault content for this. So this module only ever
reads two files, both already outside the vault and already his own words:
`~/.claude/CLAUDE.md` (global, checked-in, his standing partnership/voice
rules) and `~/.claude/skills/personal-writing-style/SKILL.md` (a distilled,
attributed derivative of vault notes, not the vault itself).

Every quote pulled from them keeps its `source:line`, so a seeded section is
checkable against the original without re-deriving it — quoted and
attributed, never paraphrased into invention.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

CLAUDE_MD = Path.home() / ".claude" / "CLAUDE.md"
CLAUDE_MD_DISPLAY = "~/.claude/CLAUDE.md"
VOICE_SKILL = Path.home() / ".claude" / "skills" / "personal-writing-style" / "SKILL.md"
VOICE_SKILL_DISPLAY = "~/.claude/skills/personal-writing-style/SKILL.md"
#: The skill section the agent's voice is seeded from. Only the rules for what
#: the AI writes: the owner's own devices, the skill's next section, are kept
#: when editing his notes but never produced (skill rewrite, 2026-10-02).
VOICE_SECTION = "What the AI writes"
#: The CLAUDE.md sections SOUL.md is seeded from, in order. Renamed from
#: "Partnership" and "Core Principles" when that file was restructured.
SOUL_SECTIONS = ("How you work", "Go to the bottom of things")


@dataclass(frozen=True)
class Quote:
    """One line, verbatim, with where it came from."""

    text: str
    source: str
    line: int

    def cited(self) -> str:
        return f"> {self.text}\n  — {self.source}:{self.line}"


def extract_section(path: Path, display_source: str, heading: str) -> list[Quote]:
    """Every non-blank line under one `#`-heading, verbatim, stopping at the
    next heading of the same or shallower level. Raises if the heading is not
    found, rather than silently seeding nothing — a renamed section upstream
    must break this loudly, not produce an empty addendum.
    """
    lines = path.read_text(encoding="utf-8").splitlines()
    quotes: list[Quote] = []
    in_section = False
    heading_level = 0
    found = False
    for lineno, raw in enumerate(lines, start=1):
        stripped = raw.strip()
        if stripped.startswith("#"):
            level = len(stripped) - len(stripped.lstrip("#"))
            title = stripped.lstrip("#").strip()
            if in_section and level <= heading_level:
                break
            if title == heading:
                in_section = True
                heading_level = level
                found = True
            continue
        if in_section and stripped:
            quotes.append(Quote(stripped, display_source, lineno))
    if not found:
        raise ValueError(f"heading {heading!r} not found in {display_source}")
    return quotes


def seed_addendum(title: str, quotes: list[Quote]) -> str:
    """One addendum section: a heading plus every quote, cited, in source order."""
    if not quotes:
        raise ValueError(f"no quotes to seed {title!r} from")
    body = "\n\n".join(q.cited() for q in quotes)
    return f"## Seeded from {title}\n\n{body}\n"


def seed_user_addendum(claude_md: Path = CLAUDE_MD) -> str:
    """USER.md addendum: the owner's own "Who You Work With" section, quoted."""
    quotes = extract_section(claude_md, CLAUDE_MD_DISPLAY, "Who You Work With")
    return seed_addendum(CLAUDE_MD_DISPLAY, quotes)


def seed_soul_addendum(claude_md: Path = CLAUDE_MD) -> str:
    """SOUL.md addendum: the `SOUL_SECTIONS` of CLAUDE.md, quoted in order."""
    quotes = [q for h in SOUL_SECTIONS for q in extract_section(claude_md, CLAUDE_MD_DISPLAY, h)]
    return seed_addendum(CLAUDE_MD_DISPLAY, quotes)


def seed_voice_addendum(skill_md: Path = VOICE_SKILL) -> str:
    """SOUL.md's Voice section addendum: the writing-style skill's own rules."""
    quotes = extract_section(skill_md, VOICE_SKILL_DISPLAY, VOICE_SECTION)
    return seed_addendum(VOICE_SKILL_DISPLAY, quotes)


__all__ = [
    "CLAUDE_MD",
    "CLAUDE_MD_DISPLAY",
    "VOICE_SKILL",
    "VOICE_SKILL_DISPLAY",
    "VOICE_SECTION",
    "SOUL_SECTIONS",
    "Quote",
    "extract_section",
    "seed_addendum",
    "seed_soul_addendum",
    "seed_user_addendum",
    "seed_voice_addendum",
]
